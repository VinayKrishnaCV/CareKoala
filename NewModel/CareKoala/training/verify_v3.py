"""Audit GGUF and PEFT exports, then compare paired predictions against v2."""
import argparse
import json
from math import comb

import numpy as np
import torch
from safetensors.torch import load_file

from compare_v3 import OUT, digest, metrics
from evaluate import metrics as original_metrics
from fit_v3 import DOWN, OLD, PEFT
from retrain_v3 import BASE, CATEGORIES, MODELS, V2, read, signature, tensors
from prompt import clip_text


def require(condition, message):
    if not condition:
        raise ValueError(message)


def verify_weights(name):
    dest = MODELS / name
    args = json.loads((dest / "train_args.json").read_text())
    for split in ("train", "val"):
        require(args[split + "_sha256"] == signature(split), f"Changed {split} file")
    old = load_file(OLD / "adapter_model.safetensors")
    new = load_file(dest / "adapter_model.safetensors")
    require(old.keys() == new.keys(), "PEFT key mismatch")
    changed = {k for k in new if not torch.equal(old[k], new[k])}
    require(changed == {PEFT + part + ".weight" for part in "AB"}, "Unexpected PEFT changes")
    first, second = tensors(V2), tensors(dest.with_suffix(".gguf"))
    require(first.keys() == second.keys(), "GGUF key mismatch")
    changed = {k for k in second if not np.array_equal(first[k].data, second[k].data)}
    require(changed == {DOWN + ".lora_" + part for part in "ab"}, "Unexpected GGUF changes")
    for part in "AB":
        value = new[PEFT + part + ".weight"]
        data = second[DOWN + ".lora_" + part.lower()].data
        require(np.isfinite(data).all() and np.array_equal(value.half().numpy(), data),
                f"Weight mismatch in {part}")


def predictions(name, gold):
    path = OUT / f"{name}-test-cpu"
    config = json.loads(path.with_suffix(".config.json").read_text())
    require(config.pop("adapter") == digest(MODELS / (name + ".gguf")), "Changed adapter")
    require(config["dataset"] == signature("test") and config["base"] == digest(BASE),
            "Changed test data or base model")
    rows = [json.loads(line) for line in path.with_suffix(".jsonl").read_text().splitlines()]
    require(len(rows) == len(gold) == 1017, "Incomplete test run")
    for i, (row, label) in enumerate(zip(rows, gold)):
        require(row["index"] == i and row["score"] == label["score"]
                and row["category"] == label["category"], f"Unpaired row {i}")
        require(type(row["pred_score"]) is int and 0 <= row["pred_score"] <= 10
                and row["pred_category"] in CATEGORIES, f"Invalid prediction {i}")
    require(metrics(rows) == json.loads(path.with_suffix(".json").read_text()), "Metric mismatch")
    original = original_metrics([row | {"source": label["source"]} for row, label in zip(rows, gold)])
    path.with_suffix(".legacy.json").write_text(json.dumps(original, indent=2) + "\n")
    return rows, config


def paired(old, new, correct):
    fixed = sum(not correct(a) and correct(b) for a, b in zip(old, new))
    lost = sum(correct(a) and not correct(b) for a, b in zip(old, new))
    n = fixed + lost
    tail = sum(comb(n, i) for i in range(min(fixed, lost) + 1))
    return dict(fixed=fixed, regressed=lost, exact_mcnemar_p=round(min(1, 2 * tail / 2**n), 7))


def main(names):
    torch.set_num_threads(1)
    gold = read("test")
    def inputs(rows):
        return {" ".join(clip_text(r["text"]).casefold().split()) for r in rows}
    overlap = {split: len(inputs(gold) & inputs(read(split))) for split in ("train", "val")}
    old, settings = predictions("carekoala-lora-v2", gold)
    def action(score):
        return (score >= 6) + (score >= 8)
    for name in names:
        verify_weights(name)
        new, config = predictions(name, gold)
        require(settings == config, "Different benchmark settings")
        report = dict(
            clipped_input_overlap=overlap,
            actions=paired(old, new, lambda r: action(r["score"]) == action(r["pred_score"])),
            exact=paired(old, new, lambda r: r["score"] == r["pred_score"]),
            category=paired(old, new, lambda r: r["category"] == r["pred_category"]),
            by_gold_category={c: {model: metrics([r for r in rows if r["category"] == c])
                                  for model, rows in (("v2", old), (name, new))}
                              for c in CATEGORIES if any(r["category"] == c for r in gold)})
        (OUT / (name + "-paired.json")).write_text(json.dumps(report, indent=2) + "\n")
        print(name, {k: v for k, v in report.items() if k != "by_gold_category"})


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("names", nargs="+")
    main(parser.parse_args().names)
