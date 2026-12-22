"""Audit a V6 export and compare ordered, matched GGUF predictions with V5 Protect."""
import argparse
import json

import torch
from safetensors.torch import load_file

from compare_v3 import OUT, digest
from fit_precision import START, SPLITS, PEFT
from retrain_v3 import BASE, MODELS, read, signature
from verify_boundary import SETS, evaluate
from verify_nuance import correct
from verify_v3 import paired, require, verify_weights
from prompt import clip_text


def verify_sources(config, after):
    if "initial_sha256" in config:
        path = MODELS / "carekoala-lora-v6-consensus" / "adapter_model.safetensors"
        require(digest(path) == config["initial_sha256"], "Changed recovery checkpoint")
    if "blend_sha256" in config:
        path = MODELS / "carekoala-lora-v6-precision" / "adapter_model.safetensors"
        require(digest(path) == config["blend_sha256"], "Changed precision checkpoint")
    if "sources" in config:
        sources = config["sources"]
        require(sum(s["percent"] for s in sources.values()) == 100, "Wrong merge fractions")
        checkpoints = []
        for name, info in sources.items():
            path = MODELS / name / "adapter_model.safetensors"
            require(digest(path) == info["sha256"], "Changed source checkpoint")
            checkpoints.append((load_file(path), info["percent"] / 100))
        for part in "AB":
            key = PEFT + part + ".weight"
            rebuilt = sum(weights[key].float() * fraction for weights, fraction in checkpoints)
            require(torch.equal(rebuilt, after[key]), "Merged tensors differ from source weights")


def normalized(split):
    return {" ".join(clip_text(row["text"]).casefold().split()) for row in read(split)}


def compare(candidate):
    torch.set_num_threads(1)
    dest = MODELS / candidate
    config = json.loads((dest / "train_args.json").read_text())
    require(config["parent"] == START.name and
            config["parent_sha256"] == digest(START / "adapter_model.safetensors"), "Wrong parent")
    for split in SPLITS:
        require(config[split + "_sha256"] == signature(split), "Changed " + split)
    for name in (START.name, candidate):
        verify_weights(name)
    before, after = [load_file(path / "adapter_model.safetensors") for path in (START, dest)]
    verify_sources(config, after)
    require({k for k in before if not torch.equal(before[k], after[k])} ==
            {PEFT + part + ".weight" for part in "AB"}, "Unexpected changes from V5")
    base = digest(BASE)
    report = {"parent": START.name, "candidate": candidate, "base": base,
              "weights": {s.name: digest(s.with_suffix(".gguf")) for s in [START, dest]}}
    test = normalized("test")
    require(len(test) == 1017, "Duplicate benchmark prompts")
    report["overlap"] = {s: len(test & normalized(s)) for s in SPLITS}
    require(not any(report["overlap"].values()), "Benchmark overlaps a development split")
    for split in SETS:
        gold = read(split)
        old, settings, baseline = evaluate(START.name, split, gold, base)
        new, cfg, result = evaluate(candidate, split, gold, base)
        require(settings == cfg, "Mismatched evaluation settings")
        group = dict(v5=baseline, candidate=result, settings=cfg, actions=paired(old, new, correct))
        for label, high in (("locks", True), ("nonlocks", False)):
            x, y = [[r for r in data if (r["score"] >= 8) == high] for data in (old, new)]
            group[label] = paired(x, y, lambda r: (r["pred_score"] >= 8) == high)
        report[split] = group
        print(split, baseline["correct_actions"], result["correct_actions"],
              baseline["confusion"], result["confusion"])
    prior = report["test"]["v5"]["8"]
    now = report["test"]["candidate"]["8"]
    report["meets_target"] = (now["misses"] <= prior["misses"] and
                              now["false_positives"] < prior["false_positives"])
    (OUT / (candidate + "-vs-v5.json")).write_text(json.dumps(report, indent=2) + "\n")
    print("Meets target:", report["meets_target"])


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("candidate")
    compare(parser.parse_args().candidate)
