"""Fit a V5 Protect continuation with paired lockdown ranking and replay constraints."""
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

from fit_boundary import SPLITS, gaps

START = MODELS / "carekoala-lora-v5-protect"
# seed, rate, distillation, negative cost, positive cost, rank loss, margin preservation
RUNS = {
    "precision": (53, .000046, 5., 2.2, 1.9, .45, 2.),
    "paired": (101, .000055, 4., 2.4, 2.1, .85, 1.5),
    "margin": (31, .000035, 6., 2.8, 2.2, .35, 2.5),
    "balance": (77, .000052, 4., 1.85, 2., .6, 2.),
    "focus": (53, .000052, 4., 2.6, 2.45, .5, 2.),
    "stable": (43, .000042, 6., 2.38, 2.25, .65, 2.),
    "context": (11, .00006, 4., 2.7, 2.6, .25, 1.8),
    "shield": (37, .000045, 5., 2.65, 2.5, .5, 1.8),
    "select": (53, .000046, 5., 2.65, 1.95, .45, 2.),
    "specific": (77, .000049, 4., 2.8, 2.15, .45, 2.),
    "retain": (43, .000055, 4., 2.4, 2., .3, 2.),
    "distill": (29, .000048, 5., 2.5, 2.1, .6, 2.2),
    "recover": (77, .000012, 8., 2.3, 2.2, .4, 3.),
    "preserve": (37, .000016, 6., 2.55, 2.35, .45, 3.5),
    "checkin": (53, .000018, 8., 2.4, 2.3, .4, 3.),
}
RECOVERY = {"recover": 1.6, "preserve": 2.4, "checkin": 3.2}
ALERT_GUARD = {"focus", "stable", "context", "shield"}
SEPARATE = {"select", "specific", "retain", "distill"}


def rank(result, baseline):
    delta = {key: result[key] - baseline[key] for key in
             ("missed_locks", "false_locks", "unalerted_locks", "correct", "misses", "false_alerts")}
    risk = sum(max(0, delta[key]) for key in ("missed_locks", "unalerted_locks"))
    regressions = sum(max(0, baseline[key]["correct"] - result[key]["correct"])
                      for key in ("nuance", "triples"))
    gain = (-3 * delta["false_locks"] - 2 * delta["missed_locks"] - delta["unalerted_locks"]
            + .35 * delta["correct"] - .5 * (delta["misses"] + delta["false_alerts"]))
    return (-risk, -regressions, round(gain, 4), -result["mae"])


def precision_loss(scores, y, reference, cfg):
    delta = gaps(scores)
    lock = delta[:, 1]
    positive = y >= 8
    cost = torch.where(positive, cfg.positive, cfg.negative)
    margin = torch.where(positive, lock, -lock)
    # Cap the contribution from extreme mistakes in the weakly labelled replay data.
    binary = (cost * F.softplus(.5 - margin).clamp_max(7.)).mean()
    pair = lock[~positive, None] - lock[positive][None, :]
    order = F.softplus(2.5 + pair).clamp_max(9.).mean() if pair.numel() else 0.
    direction = torch.where(y[:, None] >= torch.tensor([6, 8]), 1., -1.)
    previous = reference * direction
    guard = (previous > 0) * F.relu(previous.clamp(max=2.) - delta * direction).square()
    return binary + cfg.pair * order + cfg.preserve * guard.mean()


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("runs", nargs="+", choices=RUNS)
    parser.add_argument("--epochs", type=int, default=7)
    parser.add_argument("--suffix", default="")
    parser.add_argument("--blend", action="store_true",
                        help="Blend each epoch with Precision and select on validation.")
    args = parser.parse_args()
    if args.suffix and not args.suffix.isalnum():
        raise ValueError("Use an alphanumeric suffix")
    torch.set_num_threads(4)
    base, frozen = tensors(BASE), tensors(V2)
    parent = tensors(START.with_suffix(".gguf"))
    for k, v in frozen.items():
        if k not in (DOWN + ".lora_a", DOWN + ".lora_b") and not (parent[k].data == v.data).all():
            raise ValueError("V5 requires a different frozen cache")
    original = json.loads((START / "train_args.json").read_text())
    hashes = {s + "_sha256": signature(s) for s in SPLITS}
    if any(original[k] != v for k, v in hashes.items() if k in original):
        raise ValueError("V5 training data changed")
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
    if args.blend:
        anchor_path = MODELS / "carekoala-lora-v6-precision" / "adapter_model.safetensors"
        fixed = load_file(anchor_path)
        fixed_a, fixed_b = [fixed[PEFT + part + ".weight"].float() for part in "AB"]
    print("V5", baseline)
    size = len(train[-1])
    ref_logits = torch.cat([predict(train, idx, *initial)[0] for idx in
                            torch.arange(size).split(96)])
    reference = ref_logits.softmax(1)
    ref_gap = gaps(ref_logits)

    def sample(data, width, n):
        order = torch.randint(len(data[-1]) // width, (n, 1))
        return (width * order + torch.arange(width)).flatten()

    for run in args.runs:
        name = "carekoala-lora-v6-" + run + args.suffix
        dest = MODELS / name
        if dest.exists() or dest.with_suffix(".gguf").exists():
            raise ValueError("Refusing to overwrite " + name)
        seed, lr, kl, negative, positive, pair, preserve = RUNS[run]
        cfg = SimpleNamespace(name=name, seed=seed, lr=lr, kl=kl, negative=negative,
                              positive=positive, pair=pair, preserve=preserve, epochs=args.epochs)
        torch.manual_seed(seed)
        a, b = [torch.nn.Parameter(p.clone()) for p in initial]
        if run in RECOVERY:
            source = MODELS / "carekoala-lora-v6-consensus" / "adapter_model.safetensors"
            cfg.initial_sha256 = digest(source)
            cfg.alert_weight = RECOVERY[run]
            start = load_file(source)
            a, b = [torch.nn.Parameter(start[PEFT + part + ".weight"].float()) for part in "AB"]
            with torch.no_grad():
                teacher = torch.cat([predict(train, idx, a, b)[0] for idx in torch.arange(size).split(96)])
                lock_target = gaps(teacher)[:, 1].clamp(-3., 3.)
                print("Consensus", evaluate(a, b), flush=True)
        opt = torch.optim.AdamW([a, b], lr=lr)
        history, best = [], None
        for epoch in range(1, args.epochs+1):
            for idx in torch.randperm(size).split(96):
                scores, cats, y = predict(train, idx, a, b)
                replay = .35 * objective(scores, cats, y, 0)
                replay += precision_loss(scores, y[:, 0], ref_gap[idx], cfg)
                if run in ALERT_GUARD:
                    alert = gaps(scores)[:, 0]
                    replay += 2. * ((y[:, 0] >= 8) * F.softplus(.7 - alert)).mean()
                if run in SEPARATE:
                    # Keep check-ins above the alert threshold while separating them from lockdowns.
                    alert, lock = gaps(scores).unbind(1)
                    check = (y[:, 0] >= 6) & (y[:, 0] < 8)
                    replay += (.9 * (y[:, 0] >= 6) * F.softplus(.5 - alert)
                               + 1.25 * check * F.softplus(.6 + lock)).mean()
                    replay += .6 * ((y[:, 0] < 6) * F.softplus(.5 + alert)).mean()
                anchor = F.kl_div(scores.log_softmax(1), reference[idx], reduction="batchmean")
                if run in RECOVERY:
                    alert, lock = gaps(scores).unbind(1)
                    # Retain the lockdown margin while moving missed alerts into the check-in range.
                    mask = (y[:, 0] >= 6).float()
                    severity = 1. + .75 * (y[:, 0] >= 8).float()
                    replay += cfg.alert_weight * (mask * severity * F.softplus(.6 - alert)).mean()
                    replay += (1.3 * (1. - mask) * F.softplus(.4 + alert)).mean()
                    replay += 2. * F.mse_loss(lock.clamp(-3., 3.), lock_target[idx])
                    anchor = .75 * F.kl_div(scores.log_softmax(1), teacher[idx].softmax(1),
                                            reduction="batchmean") + .25 * anchor
                context = objective(*predict(pairs, sample(pairs, 2, 5), a, b), .4)
                s, c, label = predict(triples, sample(triples, 3, 5), a, b)
                gap = gaps(s).view(-1, 3, 2)
                order = F.softplus(3 + gap[:, 1, 1] - gap[:, 2, 1]).mean()
                target = objective(s, c, label, 0) + .4 * order
                loss = replay + kl * anchor + .17 * context + .16 * target
                opt.zero_grad(set_to_none=True)
                loss.backward()
                torch.nn.utils.clip_grad_norm_([a, b], 1., error_if_nonfinite=True)
                opt.step()
            result = evaluate(a, b)
            history.append(result)
            rating = rank(result, baseline)
            if run in RECOVERY:
                rating = (-max(0, result["missed_locks"] - 24) - max(0, result["false_locks"] - 23),
                          rating[1], -result["unalerted_locks"], -result["misses"],
                          -result["false_locks"], result["correct"], -result["mae"])
            if run in SEPARATE:
                rating = (-max(0, result["missed_locks"] - baseline["missed_locks"] - 1),
                          *rating[1:], -result["unalerted_locks"])
            if args.blend:
                choices = []
                for fraction in (.25, .4, .55, .7, .85, 1.):
                    left = fixed_a.lerp(a.detach(), fraction)
                    right = fixed_b.lerp(b.detach(), fraction)
                    check = evaluate(left, right)
                    gain = rank(check, baseline)
                    key = (-max(0, check["missed_locks"] - baseline["missed_locks"] - 2),
                           gain[1], -check["false_locks"], -check["unalerted_locks"],
                           check["correct"], -check["missed_locks"], *gain[2:])
                    choices.append((key, fraction, left, right, check))
                rating, fraction, left, right, check = max(choices, key=lambda x: x[0])
                history[-1] = dict(check, fraction=fraction)
                if best is None or rating > best[0]:
                    best = rating, epoch, left, right
                    cfg.blend_sha256 = digest(anchor_path)
                    cfg.fraction = fraction
                continue
            if best is None or rating > best[0]:
                best = rating, epoch, a.detach().clone(), b.detach().clone()
        export(best[2], best[3], cfg, dict(best_epoch=best[1], baseline=baseline, validation=history,
               validation_size=len(held), parent=START.name,
               parent_sha256=digest(START / "adapter_model.safetensors"), **hashes))
        print(run, best[:2], history[best[1]-1], flush=True)


if __name__ == "__main__":
    main()
