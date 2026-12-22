"""Validate exports and matched V4/V5 predictions without modifying the installed model."""
import argparse
import json
from collections import defaultdict

import torch
from safetensors.torch import load_file

from build_nuance import key
from compare_v3 import OUT, SIZES, digest, metrics
from fit_boundary import SPLITS, START
from fit_v3 import PEFT
from retrain_v3 import BASE, CATEGORIES, MODELS, read, signature
from verify_nuance import action, correct
from verify_v3 import paired, require, verify_weights

SETS = ("boundary_test", "nuance_test", "nuance_blind", "test")


def summary(rows, width):
    matrix = [[0] * 3 for _ in range(3)]
    for r in rows:
        matrix[action(r["score"])][action(r["pred_score"])] += 1
    groups = sum(all(correct(r) for r in rows[i:i+width]) for i in range(0, len(rows), width))
    return metrics(rows) | dict(complete=groups, confusion=matrix)


def evaluate(name, split, gold, base):
    path = OUT / f"{name}-{split}-cpu"
    cfg = json.loads(path.with_suffix(".config.json").read_text())
    require(cfg.pop("adapter") == digest(MODELS / (name + ".gguf")), "Wrong adapter")
    require(cfg["base"] == base and cfg["dataset"] == signature(split), "Changed model or inputs")
    rows = [json.loads(s) for s in path.with_suffix(".jsonl").read_text().splitlines()]
    require(len(rows) == len(gold) == SIZES[split], "Incomplete run")
    width = 3 if split in ("boundary_test", "boundary_transfer") else 1 if split == "test" else 2
    groups = defaultdict(list)
    for i, (r, label) in enumerate(zip(rows, gold)):
        require(r["index"] == i and r["score"] == label["score"] and r["category"] == label["category"]
                and type(r["pred_score"]) is int and 0 <= r["pred_score"] <= 10
                and r["pred_category"] in CATEGORIES, f"Invalid row {i}")
        if width > 1:
            first = gold[i - i % width]
            field = "group" if width == 3 else "pair"
            band = action(label["score"]) if width == 3 else int(label["score"] >= 6)
            require(first[field] == label[field] and first["source"] == label["source"]
                    and band == i % width, "Broken grouping")
            groups[label["source"]].append(r)
    require(metrics(rows) == json.loads(path.with_suffix(".json").read_text()), "Metric mismatch")
    report = summary(rows, width)
    report["by_topic"] = {k: summary(v, width) for k, v in groups.items()}
    return rows, cfg, report


def main(candidate):
    torch.set_num_threads(1)
    base = digest(BASE)
    dest = MODELS / candidate
    args = json.loads((dest / "train_args.json").read_text())
    require(args["parent"] == START.name and
            args["parent_sha256"] == digest(START / "adapter_model.safetensors"), "Wrong parent")
    for split in SPLITS:
        require(args[split + "_sha256"] == signature(split), "Changed " + split)
    seen = {key(r["text"]) for split in (*SPLITS[:4], "test", "nuance_test", "nuance_blind")
            for r in read(split)}
    for split in ("boundary_train", "boundary_val", "boundary_test"):
        for r in read(split):
            k = key(r["text"])
            require(k not in seen, "Repeated input")
            seen.add(k)
    for name in (START.name, candidate):
        verify_weights(name)
    before, after = [load_file(path / "adapter_model.safetensors") for path in (START, dest)]
    require({k for k in before if not torch.equal(before[k], after[k])} ==
            {PEFT + part + ".weight" for part in "AB"}, "Unexpected changes from V4")
    report = {}
    for split in SETS:
        gold = read(split)
        old, settings, prev = evaluate(START.name, split, gold, base)
        new, cfg, now = evaluate(candidate, split, gold, base)
        require(settings == cfg, "Different inference settings")
        report[split] = dict(v4=prev, candidate=now, actions=paired(old, new, correct))
        print(split, prev["correct_actions"], now["correct_actions"], prev["confusion"], now["confusion"])
        print({k: (v["correct_actions"], now["by_topic"][k]["correct_actions"])
               for k, v in prev["by_topic"].items()})
    (OUT / (candidate + "-vs-v4.json")).write_text(json.dumps(report, indent=2) + "\n")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("candidate")
    main(parser.parse_args().candidate)
