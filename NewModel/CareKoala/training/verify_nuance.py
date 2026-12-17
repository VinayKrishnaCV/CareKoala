"""Check exported models against both evaluation sets and tabulate contrast pairs."""
import argparse
import json
from collections import defaultdict

import torch

from build_nuance import key
from compare_v3 import OUT, digest, metrics
from retrain_v3 import CATEGORIES, MODELS, read, signature
from verify_v3 import predictions, require, verify_weights, paired

V2 = "carekoala-lora-v2"
PARENT = "carekoala-lora-v3-balanced"


def action(score):
    return (score >= 6) + (score >= 8)


def correct(row):
    return action(row["score"]) == action(row["pred_score"])


def summary(rows):
    pairs = list(zip(rows[::2], rows[1::2]))
    return metrics(rows) | dict(
        both_correct=sum(correct(a) and correct(b) for a, b in pairs),
        higher_risk_scored_higher=sum(a["pred_score"] < b["pred_score"] for a, b in pairs),
        alert_boundary_correct=sum(a["pred_score"] < 6 <= b["pred_score"] for a, b in pairs))


def check(name, split, settings):
    gold = read(split)
    prefix = OUT / (name + "-" + split + "-cpu")
    config = json.loads(prefix.with_suffix(".config.json").read_text())
    require(config.pop("adapter") == digest(MODELS / (name + ".gguf")), "Adapter mismatch")
    require(config == settings | {"dataset": signature(split)}, "Benchmark mismatch")
    rows = [json.loads(line) for line in prefix.with_suffix(".jsonl").read_text().splitlines()]
    require(len(rows) == len(gold) == {"nuance_test": 96, "nuance_blind": 32}[split], "Incomplete challenge")
    groups = defaultdict(list)
    for i, (row, label) in enumerate(zip(rows, gold)):
        require(row["index"] == i and row["score"] == label["score"] and
                row["category"] == label["category"] and row["pred_category"] in CATEGORIES
                and type(row["pred_score"]) is int and 0 <= row["pred_score"] <= 10, "Row mismatch")
        require(label["pair"] == gold[i ^ 1]["pair"] and label["source"] == gold[i ^ 1]["source"]
                and (label["score"] >= 6) == i % 2, "Unpaired challenge")
        groups[label["source"]].append(row)
    require(metrics(rows) == json.loads(prefix.with_suffix(".json").read_text()), "Summary mismatch")
    return rows, {k: summary(v) for k, v in groups.items()}


def main(candidate):
    torch.set_num_threads(1)
    seen = {key(r["text"]) for split in ("train", "val", "test") for r in read(split)}
    for split in ("nuance_train", "nuance_val", "nuance_test", "nuance_blind"):
        for row in read(split):
            k = key(row["text"])
            require(k not in seen, "Duplicate input")
            seen.add(k)
    args = json.loads((MODELS / candidate / "train_args.json").read_text())
    for split in ("nuance_train", "nuance_val"):
        require(args[split + "_sha256"] == signature(split), "Changed contrast split")
    require(args["parent_sha256"] == digest(MODELS / PARENT / "adapter_model.safetensors"),
            "Changed parent")
    gold = read("test")
    parent_rows, settings = predictions(PARENT, gold)
    parent_cases, _ = check(PARENT, "nuance_test", settings)
    report = {}
    for name in [V2, PARENT, candidate]:
        if name != V2:
            verify_weights(name)
        original, config = predictions(name, gold)
        require(config == settings, "Mixed benchmark settings")
        rows, topics = check(name, "nuance_test", settings)
        blind, extra = check(name, "nuance_blind", settings)
        topics.update(extra)
        full = summary(rows)
        report[name] = dict(original=metrics(original), challenge=full, blind=summary(blind), topics=topics,
                            original_vs_balanced=paired(parent_rows, original, correct),
                            challenge_vs_balanced=paired(parent_cases, rows, correct))
        print(name, "original", metrics(original)["correct_actions"], "nuance", full)
        print({k: (v["correct_actions"], v["both_correct"]) for k, v in topics.items()})
    (OUT / (candidate + "-comparison.json")).write_text(json.dumps(report, indent=2) + "\n")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("candidate")
    main(parser.parse_args().candidate)
