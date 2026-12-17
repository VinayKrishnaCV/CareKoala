"""Continue Balanced using paired risk contrasts, replay and score distillation."""
import argparse

import torch
import torch.nn.functional as F
from safetensors.torch import load_file

from fit_v3 import DOWN, PEFT, action, export, metrics, project
from retrain_v3 import BASE, MODELS, V2, encode, gguf, read, signature, tensors, weight
from compare_v3 import digest

START = MODELS / "carekoala-lora-v3-balanced"


def score_groups(logits):
    return torch.stack([g.logsumexp(1) for g in
                        (logits[:, :6], logits[:, 6:8], logits[:, 8:])], 1)


def objective(logits, categories, labels, pair_weight):
    gold = labels[:, 0]
    groups = score_groups(logits)
    loss = (F.cross_entropy(logits, gold) + F.cross_entropy(groups, action(gold))
            + 0.35 * F.cross_entropy(categories, labels[:, 1]))
    if pair_weight:
        alert = groups[:, 1:].logsumexp(1) - groups[:, 0]
        loss = loss + pair_weight * F.softplus(3 + alert[::2] - alert[1::2]).mean()
    return loss


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--name", required=True)
    parser.add_argument("--epochs", type=int, default=10)
    parser.add_argument("--lr", type=float, default=0.00010)
    parser.add_argument("--contrast", type=float, default=0.5)
    parser.add_argument("--anchor", type=float, default=1.5)
    parser.add_argument("--weight", type=float, default=0.30)
    parser.add_argument("--replay", type=float, default=1.0)
    parser.add_argument("--seed", type=int, default=41)
    args = parser.parse_args()
    dest = MODELS / args.name
    if (not args.name.startswith("carekoala-lora-v4-") or dest.name != args.name
            or "." in args.name or dest.exists() or dest.with_suffix(".gguf").exists()):
        raise ValueError("Use an unused carekoala-lora-v4-... name")
    torch.manual_seed(args.seed)
    torch.set_num_threads(4)
    base, v2 = tensors(BASE), tensors(V2)
    # The only changed tensors in Balanced occur after the cached residual.
    balanced = tensors(START.with_suffix(".gguf"))
    for key in v2:
        if key not in (DOWN + ".lora_a", DOWN + ".lora_b"):
            if not (v2[key].data == balanced[key].data).all():
                raise ValueError("Cache requires the same frozen layers as v2")
    splits = ("train", "val", "nuance_train", "nuance_val")
    train, val, pairs, dev = [project(split, base, v2) for split in splits]
    for split in splits[2:]:
        rows = read(split)
        for i in range(0, len(rows), 2):
            x, y = rows[i:i + 2]
            if not (x["pair"] == y["pair"] and x["score"] < 6 <= y["score"]):
                raise ValueError("Broken contrast in " + split)
    def canonical(row):
        return " ".join(row["text"].casefold().split())
    seen = {canonical(row) for row in read("train")}
    held = torch.tensor([i for i, row in enumerate(read("val")) if canonical(row) not in seen])
    checkpoint = load_file(START / "adapter_model.safetensors")
    a, b = [torch.nn.Parameter(checkpoint[PEFT + part + ".weight"].float().clone()) for part in "AB"]
    _, ids = encode([])
    emb = base["token_embd.weight"]
    head = torch.from_numpy(gguf.dequantize(emb.data[ids], emb.tensor_type)).float()
    head *= weight(base["output_norm.weight"]).float()
    optimizer = torch.optim.AdamW([a, b], lr=args.lr)

    def predict(data, index):
        z, residual, gold = data
        pos = (index[:, None] * 2 + torch.arange(2)).flatten()
        hidden = residual[pos] + 2 * F.linear(F.linear(z[pos], a), b)
        logits = F.linear(F.rms_norm(hidden, (2048,), eps=1e-5), head).view(-1, 2, len(ids))
        return logits[:, 0, :11], logits[:, 1, 11:], gold[index]

    @torch.no_grad()
    def evaluate():
        scores, _, gold = predict(val, held)
        result = metrics(scores.argmax(1), gold[:, 0])
        scores, _, gold = predict(dev, torch.arange(len(dev[-1])))
        guess = scores.argmax(1)
        result["nuance"] = metrics(guess, gold[:, 0])
        ok = (action(guess) == action(gold[:, 0])).reshape(-1, 2)
        result["pairs"] = int(ok.all(1).sum())
        return result

    baseline = evaluate()
    print("Balanced", baseline)
    size = len(train[-1])
    with torch.no_grad():
        ref = torch.cat([predict(train, idx)[0] for idx in torch.arange(size).split(96)]).softmax(1)
    best = None
    history = []
    for epoch in range(1, args.epochs + 1):
        batches = torch.randperm(size).split(96)
        n = len(pairs[-1]) // 2
        order = torch.cat([torch.randperm(n) for _ in range(1 + 8 * len(batches) // n)])
        for i, idx in enumerate(batches):
            scores, cats, labels = predict(train, idx)
            replay = objective(scores, cats, labels, 0)
            anchor = F.kl_div(scores.log_softmax(1), ref[idx], reduction="batchmean")
            ids_pair = (2 * order[i*8:i*8+8, None] + torch.arange(2)).flatten()
            targeted = objective(*predict(pairs, ids_pair), args.contrast)
            loss = args.replay * replay + args.anchor * anchor + args.weight * targeted
            optimizer.zero_grad(set_to_none=True)
            loss.backward()
            torch.nn.utils.clip_grad_norm_([a, b], 1., error_if_nonfinite=True)
            optimizer.step()
        result = evaluate()
        history.append(result)
        extra = result["nuance"]
        regress = sum(max(0, result[k] - baseline[k]) for k in
                      ("misses", "false_alerts", "false_locks", "missed_locks"))
        rank = (result["correct"] - 2 * regress + 2 * result["pairs"] + extra["correct"]
                - extra["misses"] - extra["false_locks"], -result["mae"], -extra["mae"])
        print(epoch, rank[0], result)
        if best is None or rank > best[0]:
            best = rank, epoch, a.detach().clone(), b.detach().clone()
    export(best[2], best[3], args, dict(best_epoch=best[1], validation_size=len(held),
           baseline=baseline, validation=history, parent=START.name,
           parent_sha256=digest(START / "adapter_model.safetensors"),
           **{s + "_sha256": signature(s) for s in splits}))
    print("selected", best[1], history[best[1]-1])


if __name__ == "__main__":
    main()
