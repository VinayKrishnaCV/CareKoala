"""Optimize the rank-16 down projection on frozen layer-15 features, then export both formats."""
import argparse
import json
import shutil
from pathlib import Path

import torch
import torch.nn.functional as F
from safetensors.torch import load_file, save_file

from retrain_v3 import BASE, CATEGORIES, MODELS, V2, WORK, encode, gguf, norm, read, signature, tensors, weight

DOWN = "blk.15.ffn_down.weight"
PEFT = "base_model.model.model.layers.15.mlp.down_proj.lora_"
OLD = MODELS / "carekoala-lora-v2"


def action(scores):
    return (scores >= 6).long() + (scores >= 8).long()


def metrics(scores, gold):
    return dict(correct=int((action(scores) == action(gold)).sum()),
                exact=int((scores == gold).sum()),
                mae=round((scores - gold).abs().float().mean().item(), 4),
                misses=int(((scores < 6) & (gold >= 6)).sum()),
                false_alerts=int(((scores >= 6) & (gold < 6)).sum()),
                missed_locks=int(((scores < 8) & (gold >= 8)).sum()),
                false_locks=int(((scores >= 8) & (gold < 8)).sum()))


def project(split, base, adapter):
    saved = torch.load(WORK / f"{split}.pt", weights_only=True)
    rows = read(split)
    assert saved["signature"] == signature(split) and saved["count"] == len(rows)
    x = saved["features"].flatten(0, 1)
    h = norm(x, weight(base["blk.15.ffn_norm.weight"]))
    def linear(name):
        key = f"blk.15.ffn_{name}.weight"
        w = weight(base[key]).float()
        a, b = [weight(adapter[key + ".lora_" + part]).float() for part in "ab"]
        return F.linear(h, (w + 2 * (b @ a)).to(h.dtype))
    z = F.silu(linear("gate")) * linear("up")
    residual = x.float() + F.linear(z, weight(base[DOWN])).float()
    gold = torch.tensor([[r["score"], CATEGORIES.index(r["category"])] for r in rows])
    return z.float(), residual, gold


def export(a, b, args, record):
    dest = MODELS / args.name
    dest.mkdir(exist_ok=True)
    checkpoint = load_file(OLD / "adapter_model.safetensors")
    for part, value in zip("AB", (a, b)):
        key = PEFT + part + ".weight"
        assert checkpoint[key].shape == value.shape
        checkpoint[key] = value.contiguous()
    save_file(checkpoint, dest / "adapter_model.safetensors", metadata={"format": "pt"})
    shutil.copyfile(OLD / "adapter_config.json", dest / "adapter_config.json")
    (dest / "train_args.json").write_text(json.dumps(vars(args) | record, indent=2), encoding="utf8")
    target = dest.with_suffix(".gguf")
    tmp = target.with_suffix(".gguf.part")
    shutil.copyfile(V2, tmp)
    reader = gguf.GGUFReader(str(tmp), mode="r+")
    by_name = {t.name: t for t in reader.tensors}
    for part, value in zip("ab", (a, b)):
        tensor = by_name[DOWN + ".lora_" + part]
        assert tensor.data.shape == tuple(value.shape)
        tensor.data[:] = value.half().numpy()
    reader.data.flush()
    del tensor, by_name, reader
    tmp.replace(target)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--name", default="carekoala-lora-v3")
    parser.add_argument("--epochs", type=int, default=12)
    parser.add_argument("--lr", type=float, default=0.0004)
    parser.add_argument("--action-weight", type=float, default=1.5)
    parser.add_argument("--seed", type=int, default=43)
    parser.add_argument("--average", action="store_true")
    parser.add_argument("--lock-weight", type=float, default=1.0)
    parser.add_argument("--lock-margin", type=int, default=0)
    parser.add_argument("--lock-loss", type=float, default=0.0)
    parser.add_argument("--lock-penalty", type=float, default=1.0)
    parser.add_argument("--anchor", type=float, default=0.0)
    args = parser.parse_args()
    if not args.name.startswith("carekoala-lora-v3") or Path(args.name).name != args.name or "." in args.name:
        raise ValueError("Choose a separate v3 candidate name")
    torch.manual_seed(args.seed)
    torch.set_num_threads(4)
    base, adapter = tensors(BASE), tensors(V2)
    _, ids = encode([])
    emb = base["token_embd.weight"]
    head = torch.from_numpy(gguf.dequantize(emb.data[ids], emb.tensor_type)).float()
    head *= weight(base["output_norm.weight"]).float()
    train = project("train", base, adapter)
    val = project("val", base, adapter)
    def key(row):
        return " ".join(row["text"].casefold().split())
    seen = {key(row) for row in read("train")}
    held_out = torch.tensor([i for i, row in enumerate(read("val")) if key(row) not in seen])
    a, b = [torch.nn.Parameter(torch.from_numpy(adapter[DOWN + ".lora_" + part].data.copy()).float())
            for part in "ab"]
    optimizer = torch.optim.AdamW([a, b], lr=args.lr)

    def predict(data, index, left=a, right=b):
        z, residual, gold = data
        pos = (2 * index[:, None] + torch.arange(2)).flatten()
        hidden = residual[pos] + 2 * F.linear(F.linear(z[pos], left), right)
        logits = F.linear(F.rms_norm(hidden, (2048,), eps=1e-5), head).view(-1, 2, len(ids))
        return logits[:, 0, :11], logits[:, 1, 11:], gold[index]

    def evaluate(left, right):
        with torch.no_grad():
            logits, _, gold = predict(val, held_out, left, right)
            return metrics(logits.argmax(1), gold[:, 0])

    baseline = evaluate(a, b)
    if args.anchor:
        with torch.no_grad():
            reference = torch.cat([predict(train, idx)[0] for idx in
                                   torch.arange(len(train[-1])).split(96)])
            reference = F.softmax(reference, dim=1)
    avg_a, avg_b = a.detach().clone(), b.detach().clone()
    print("V2 validation", baseline, flush=True)
    best = None
    history = []
    for epoch in range(1, args.epochs + 1):
        for index in torch.randperm(len(train[-1])).split(96):
            scores, categories, gold = predict(train, index)
            actions = torch.stack([torch.logsumexp(group, dim=1) for group in
                                   (scores[:, :6], scores[:, 6:8], scores[:, 8:])], dim=1)
            targets = action(gold[:, 0])
            weights = torch.where(targets == 2, args.lock_weight, 1.0)
            loss = ((F.cross_entropy(scores, gold[:, 0], reduction="none") * weights).mean() +
                    args.action_weight * (F.cross_entropy(actions, targets, reduction="none") * weights).mean() +
                    0.25 * F.cross_entropy(categories, gold[:, 1]))
            if args.lock_loss:
                lock_logit = actions[:, 2] - actions[:, :2].logsumexp(dim=1)
                lock_target = (targets == 2).float()
                cost = torch.where(targets == 2, 1.0, args.lock_penalty)
                loss = loss + args.lock_loss * F.binary_cross_entropy_with_logits(
                    lock_logit, lock_target, weight=cost)
            if args.anchor:
                loss = loss + args.anchor * F.kl_div(
                    F.log_softmax(scores, dim=1), reference[index], reduction="batchmean")
            optimizer.zero_grad(set_to_none=True)
            loss.backward()
            torch.nn.utils.clip_grad_norm_([a, b], 1.0)
            optimizer.step()
        avg_a.lerp_(a.detach(), 1 / epoch if args.average else 1.0)
        avg_b.lerp_(b.detach(), 1 / epoch if args.average else 1.0)
        result = evaluate(avg_a, avg_b)
        history.append(result)
        print(epoch, result, flush=True)
        regressions = sum(max(0, result[k] - baseline[k])
                          for k in ("misses", "false_alerts", "missed_locks", "false_locks"))
        if args.lock_margin:
            regressions += max(0, result["false_locks"] - baseline["false_locks"] + args.lock_margin)
        rank = (result["correct"] - 2 * regressions, -result["mae"])
        if best is None or rank > best[0]:
            best = (rank, epoch, avg_a.clone(), avg_b.clone())
    export(best[2], best[3], args, dict(best_epoch=best[1], validation_size=len(held_out),
                                     baseline=baseline, validation=history,
                                     train_sha256=signature("train"), val_sha256=signature("val")))


if __name__ == "__main__":
    main()
