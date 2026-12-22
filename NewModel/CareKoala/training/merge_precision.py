"""Build one deployable rank-16 adapter from aligned, shared-ancestry checkpoints."""
import argparse
import json
from types import SimpleNamespace

import torch
from safetensors.torch import load_file

from compare_v3 import digest
from fit_precision import START, SPLITS, PEFT, MODELS, export, signature
from verify_v3 import verify_weights


def main(name, ratios):
    if not name.isalnum() or any(r < 0 for r in ratios) or sum(ratios) != 100:
        raise ValueError("Use an unused name and three nonnegative percentages totaling 100")
    target = MODELS / ("carekoala-lora-v6-" + name)
    if target.exists() or target.with_suffix(".gguf").exists():
        raise ValueError("Refusing to overwrite checkpoint")
    parents = [START, MODELS / "carekoala-lora-v6-precision", MODELS / "carekoala-lora-v5-retain"]
    hashes = {split + "_sha256": signature(split) for split in SPLITS}
    tensors, sources = [], {}
    torch.set_num_threads(1)
    for source, fraction in zip(parents, ratios):
        verify_weights(source.name)
        config = json.loads((source / "train_args.json").read_text())
        if any(config[k] != value for k, value in hashes.items()):
            raise ValueError("Training split mismatch")
        path = source / "adapter_model.safetensors"
        sources[source.name] = {"sha256": digest(path), "percent": fraction}
        tensors.append(load_file(path))
    outputs = []
    for part in "AB":
        key = PEFT + part + ".weight"
        values = [t[key].float() for t in tensors]
        if any(torch.cosine_similarity(values[0].flatten(), t.flatten(), dim=0) < .98 for t in values):
            raise ValueError("Unaligned weight matrices")
        outputs.append(sum(t * (r / 100) for t, r in zip(values, ratios)))
    export(*outputs, SimpleNamespace(name=target.name), dict(
        parent=START.name, parent_sha256=sources[START.name]["sha256"], sources=sources, **hashes))
    verify_weights(target.name)
    print(target.name, digest(target.with_suffix(".gguf")))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("name")
    parser.add_argument("ratios", type=int, nargs=3, help="Percentages of Protect, Precision, Retain")
    args = parser.parse_args()
    main(args.name, args.ratios)
