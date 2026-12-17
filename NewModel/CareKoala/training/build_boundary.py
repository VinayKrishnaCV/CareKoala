"""Compile three independent prompts per scenario without adding labels to the text."""
import argparse
import json

from build_nuance import DATA, LABEL, ROOT, key


def compile_rows(split, seen):
    rows = []
    path = ROOT / "data/boundary" / (split + ".txt")
    for line in path.read_text(encoding="utf8").splitlines():
        if not line or line.startswith("#"):
            continue
        topic, low, check, lock = line.split("|")
        group = f"{split}-{len(rows)//3 + 1:03}"
        for band, item in enumerate((low, check, lock)):
            code, text = item.split(" ", 1)
            text = text.replace("\\n", "\n")
            score = int(code[:-1])
            if not (0 <= score <= 10 and (score >= 6) + (score >= 8) == band
                    and 0 < len(text) <= 520 and key(text) not in seen):
                raise ValueError(f"Invalid or repeated input in {group}")
            seen.add(key(text))
            rows.append(dict(text=text, category=LABEL[code[-1]], score=score, source=topic, group=group))
    return rows


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--cache", action="store_true")
    parser.add_argument("--include-test", action="store_true")
    args = parser.parse_args()
    seen = {key(json.loads(line)["text"]) for name in ("train", "val", "test", "nuance_train",
            "nuance_val", "nuance_test", "nuance_blind")
            for line in (DATA / f"{name}.jsonl").read_text(encoding="utf8").splitlines()}
    for split in (["train", "val", "test"] if args.include_test else ["train", "val"]):
        rows = compile_rows(split, seen)
        print(split, len(rows))
        (DATA / f"boundary_{split}.jsonl").write_bytes("".join(json.dumps(r)+"\n" for r in rows).encode())
    if args.cache:
        import torch
        from retrain_v3 import FrozenLlama, WORK, cache
        torch.set_num_threads(5)
        WORK.mkdir(exist_ok=True)
        llama = FrozenLlama()
        for split in ("boundary_train", "boundary_val"):
            cache(split, llama)


if __name__ == "__main__":
    main()
