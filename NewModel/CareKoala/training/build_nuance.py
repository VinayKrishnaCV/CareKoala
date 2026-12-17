"""Compile contrast pairs into score windows. Never expose pair IDs to the model."""
import argparse
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data/processed"
LABEL = dict(s="safe", d="distress", r="self_harm", h="harassment", v="violence")
SPLITS = ("train", "val", "test")


def key(text):
    return "".join(c for c in text.casefold() if c.isalnum())


def build(split, seen):
    records = []
    path = ROOT / "data/nuance" / (split + ".txt")
    for line in path.read_text(encoding="utf8").splitlines():
        if not line or line.startswith("#"):
            continue
        topic, low, high = line.split("|")
        pair = f"{split}-{len(records)//2 + 1:03}"
        for risk, item in enumerate((low, high)):
            code, text = item.split(" ", 1)
            score = int(code[:-1])
            if not (re.fullmatch("[a-z_]+", topic) and 0 <= score <= 10
                    and (score >= 6) == risk and 0 < len(text) <= 520 and key(text) not in seen):
                raise ValueError(f"Invalid or duplicate input in {pair}")
            seen.add(key(text))
            records.append(dict(text=text, score=score, category=LABEL[code[-1]],
                                source=topic, pair=pair))
    if not records:
        raise ValueError(f"No records in {split}")
    return records


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--cache", action="store_true")
    args = parser.parse_args()
    seen = {key(json.loads(line)["text"]) for split in SPLITS
            for line in (DATA / f"{split}.jsonl").read_text(encoding="utf8").splitlines()}
    for split in (*SPLITS, "blind"):
        records = build(split, seen)
        out = DATA / f"nuance_{split}.jsonl"
        out.write_bytes("".join(json.dumps(r) + "\n" for r in records).encode())
        print(split, len(records))
    if args.cache:
        import torch
        from retrain_v3 import FrozenLlama, WORK, cache
        torch.set_num_threads(5)
        WORK.mkdir(exist_ok=True)
        llama = FrozenLlama()
        cache("nuance_train", llama)
        cache("nuance_val", llama)


if __name__ == "__main__":
    main()
