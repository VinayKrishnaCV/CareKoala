"""Continue V4 Context with direct score-boundary losses and ordered triples."""
import argparse
import json
from types import SimpleNamespace

import torch
import torch.nn.functional as F
from safetensors.torch import load_file

from compare_v3 import digest
from fit_nuance import objective
from fit_v3 import DOWN, PEFT, action, export, metrics, project
from retrain_v3 import BASE, MODELS, V2, encode, gguf, read, signature, tensors, weight

START = MODELS / "carekoala-lora-v4-context"
SPLITS = ("train", "val", "nuance_train", "nuance_val", "boundary_train", "boundary_val")
# seed, learning rate, replay KL, triplet weight, positive lock cost, negative alert cost, negative lock cost
RUNS = {
    "margin": (43, .000075, 3., .18, 1.60, 1.6, 1.3),
    "ordinal": (17, .00009, 4., .28, 1.45, 1.8, 1.4),
    "retain": (77, .000065, 6., .13, 1.70, 1.5, 1.5),
    "recall": (81, .00008, 3., .10, 2.0, 1.7, 1.25),
    "protect": (77, .000065, 4., .12, 1.9, 1.45, 2.2),
    "guard": (27, .00006, 3., .16, 1.7, 1.4, 2.1),
    "steady": (49, .00005, 6., .1, 1.6, 1.4, 2.3),
    "joint": (9, .00008, 4., .12, 2., 1.5, 2.5),
}
PROTECTED = {"protect", "guard", "steady", "joint"}


def gaps(scores):
    # The greedy decoder chooses the highest individual token, not the sum over a band.
    return torch.stack([scores[:, t:].amax(1) - scores[:, :t].amax(1) for t in (6, 8)], 1)


def boundary_loss(scores, y, cfg):
    pos = y[:, None] >= torch.tensor([6, 8])
    delta = gaps(scores)
    cost = torch.where(pos, torch.tensor([1., cfg.lock]), torch.tensor([cfg.negative, cfg.fp_lock]))
    return (cost * F.softplus(0.6 + torch.where(pos, -delta, delta))).mean()


def rank(result, baseline, protect):
    errors = ("missed_locks", "false_locks", "false_alerts", "misses")
    costs = (2., 1.6, 1.2, 1.)
    gain = sum(c * (baseline[k] - result[k]) for k, c in zip(errors, costs))
    penalty = sum(max(0, result[k] - baseline[k]) for k in errors)
    n, t = result["nuance"], result["triples"]
    guard = max(0, baseline["nuance"]["correct"]-n["correct"]) + max(0, baseline["pairs"]-result["pairs"])
    if protect:
        penalty += 2 * max(0, result["unalerted_locks"] - baseline["unalerted_locks"])
        penalty += max(0, result["false_locks"] - baseline["false_locks"])
        gain -= result["unalerted_locks"]
    return (round(gain - 2 * penalty - 5 * guard + t["correct"] + result["groups"] +
                  .25 * result["correct"] - t["missed_locks"] - t["false_locks"], 3),
            -result["mae"])


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("runs", nargs="+", choices=RUNS)
    parser.add_argument("--epochs", type=int, default=9)
    parser.add_argument("--suffix", default="")
    args = parser.parse_args()
    if args.suffix and not args.suffix.isalnum():
        raise ValueError("Use an alphanumeric suffix")
    torch.set_num_threads(4)
    base, frozen = tensors(BASE), tensors(V2)
    parent = tensors(START.with_suffix(".gguf"))
    for k, v in frozen.items():
        if k not in (DOWN + ".lora_a", DOWN + ".lora_b") and not (parent[k].data == v.data).all():
            raise ValueError("V4 requires a different frozen cache")
    original = json.loads((START / "train_args.json").read_text())
    hashes = {s + "_sha256": signature(s) for s in SPLITS}
    if any(original[k] != v for k, v in hashes.items() if k in original):
        raise ValueError("V4 training data changed")
    train, val, pairs, dev, triples, checks = [project(s, base, frozen) for s in SPLITS]
    def key(r):
        return " ".join(r["text"].casefold().split())
    seen = {key(r) for r in read("train")}
    held = torch.tensor([i for i, r in enumerate(read("val")) if key(r) not in seen])
    for dataset in (triples, checks):
        if not (action(dataset[-1][:, 0]).reshape(-1, 3) == torch.arange(3)).all():
            raise ValueError("Invalid triple order")
    src = load_file(START / "adapter_model.safetensors")
    initial = [src[PEFT + part + ".weight"].float() for part in "AB"]
    _, ids = encode([])
    emb = base["token_embd.weight"]
    head = torch.from_numpy(gguf.dequantize(emb.data[ids], emb.tensor_type)).float()
    head *= weight(base["output_norm.weight"]).float()

    def predict(data, index, a, b):
        z, residual, gold = data
        pos = (index[:, None] * 2 + torch.arange(2)).flatten()
        hidden = residual[pos] + 2 * F.linear(F.linear(z[pos], a), b)
        logits = F.linear(F.rms_norm(hidden, (2048,), eps=1e-5), head).view(-1, 2, len(ids))
        return logits[:, 0, :11], logits[:, 1, 11:], gold[index]

    @torch.no_grad()
    def evaluate(a, b):
        def inspect(data, index, width):
            logits, _, labels = predict(data, index, a, b)
            y, guess = labels[:, 0], logits.argmax(1)
            good = (action(y) == action(guess)).view(-1, width).all(1).sum()
            counts = metrics(guess, y)
            counts["unalerted_locks"] = int(((guess < 6) & (y >= 8)).sum())
            return counts, int(good)
        out, _ = inspect(val, held, 1)
        out["nuance"], out["pairs"] = inspect(dev, torch.arange(len(dev[-1])), 2)
        out["triples"], out["groups"] = inspect(checks, torch.arange(len(checks[-1])), 3)
        return out

    baseline = evaluate(*initial)
    print("V4", baseline)
    size = len(train[-1])
    ref_logits = torch.cat([predict(train, idx, *initial)[0] for idx in
                            torch.arange(size).split(96)])
    reference = ref_logits.softmax(1)
    ref_gap = gaps(ref_logits)

    def sample(data, width, n):
        order = torch.randint(len(data[-1]) // width, (n, 1))
        return (width * order + torch.arange(width)).flatten()

    for run in args.runs:
        name = "carekoala-lora-v5-" + run + args.suffix
        dest = MODELS / name
        if dest.exists() or dest.with_suffix(".gguf").exists():
            raise ValueError("Refusing to overwrite " + name)
        seed, lr, kl, mix, lock, negative, fp_lock = RUNS[run]
        protect = run in PROTECTED
        cfg = SimpleNamespace(name=name, seed=seed, lr=lr, kl=kl, mix=mix, lock=lock, protect=protect,
                              negative=negative, fp_lock=fp_lock, epochs=args.epochs)
        torch.manual_seed(seed)
        a, b = [torch.nn.Parameter(p.clone()) for p in initial]
        opt = torch.optim.AdamW([a, b], lr=lr)
        history, best = [], None
        for epoch in range(1, args.epochs+1):
            for idx in torch.randperm(size).split(96):
                scores, cats, y = predict(train, idx, a, b)
                replay = .35 * objective(scores, cats, y, 0) + boundary_loss(scores, y[:, 0], cfg)
                if protect:
                    current = gaps(scores)
                    high = y[:, 0] >= 8
                    missed = F.softplus(.7 - current[:, 0]) * high
                    # Retain a margin where V4 already alerted or correctly avoided a lockdown.
                    lower = ref_gap[idx, 0].clamp(0, 1.5)
                    upper = ref_gap[idx, 1].clamp(-1.5, 0)
                    save_alert = (y[:, 0] >= 6) & (ref_gap[idx, 0] > 0)
                    save_unlock = (~high) & (ref_gap[idx, 1] < 0)
                    replay = replay + 1.8 * missed.mean() + (
                        save_alert * F.relu(lower - current[:, 0]).square()
                        + save_unlock * F.relu(current[:, 1] - upper).square()).mean()
                anchor = F.kl_div(scores.log_softmax(1), reference[idx], reduction="batchmean")
                preserve = objective(*predict(pairs, sample(pairs, 2, 5), a, b), .4)
                s, c, label = predict(triples, sample(triples, 3, 5), a, b)
                gap = gaps(s).view(-1, 3, 2)
                order = F.softplus(3 + gap[:, 0, 0] - gap[:, 1, 0]).mean()
                order += F.softplus(3 + gap[:, 1, 1] - gap[:, 2, 1]).mean()
                target = objective(s, c, label, 0) + .25 * order + boundary_loss(s, label[:, 0], cfg)
                loss = replay + kl * anchor + .20 * preserve + mix * target
                opt.zero_grad(set_to_none=True)
                loss.backward()
                torch.nn.utils.clip_grad_norm_([a, b], 1., error_if_nonfinite=True)
                opt.step()
            result = evaluate(a, b)
            history.append(result)
            rating = rank(result, baseline, protect)
            if best is None or rating > best[0]:
                best = rating, epoch, a.detach().clone(), b.detach().clone()
        export(best[2], best[3], cfg, dict(best_epoch=best[1], baseline=baseline, validation=history,
               validation_size=len(held), parent=START.name,
               parent_sha256=digest(START / "adapter_model.safetensors"), **hashes))
        print(run, best[:2], history[best[1]-1])


if __name__ == "__main__":
    main()
