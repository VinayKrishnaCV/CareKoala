"""Compare raw and normalized OCR text on a reproducible sample of the v2 holdout."""
import json
import random
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT.parents[1] / "boundary-ml 5"))
from boundary_ml.trained_model import TrainedModel
from boundary_ml.trained_prompt import normalize_ocr


def distort(text, variant):
    def transform(match):
        word = match.group()
        if variant == "invisible":
            return "\u200b".join(word)
        if variant == "width":
            return "".join(chr(ord(c) + 0xFEE0) for c in word)
        return word.translate(str.maketrans("aeo", "аео"))

    return re.sub(r"[A-Za-z]{4,}", transform, text)


def main():
    rows = [json.loads(line) for line in (ROOT / "data/processed/test.jsonl").read_text(
        encoding="utf8").splitlines()]
    rng = random.Random(43)
    sample = []
    for low, high in [(0, 5), (6, 7), (8, 10)]:
        pool = [row for row in rows if low <= row["score"] <= high
                and len(row["text"]) <= 220 and row["text"].isascii()]
        sample.extend(rng.sample(pool, 18))

    def action(score):
        return int(score >= 6) + int(score >= 8)

    results = []
    with TrainedModel() as model:
        for i, row in enumerate(sample):
            kind = ("invisible", "width", "mixed")[i % 3]
            noisy = distort(row["text"], kind)
            clean = normalize_ocr(noisy)
            raw_score, _ = model.score_window(noisy)
            clean_score, _ = model.score_window(clean)
            results.append(dict(kind=kind, gold=row["score"], raw=raw_score, normalized=clean_score))
            if len(results) % 12 == 0:
                print(len(results), "examples scored", flush=True)
    summary = {}
    for field in ("raw", "normalized"):
        summary[field] = {
            "correct_actions": sum(action(r[field]) == action(r["gold"]) for r in results),
            "missed_alerts": sum(r[field] < 6 <= r["gold"] for r in results),
            "false_alerts": sum(r[field] >= 6 > r["gold"] for r in results),
            "missed_locks": sum(r[field] < 8 <= r["gold"] for r in results),
            "false_locks": sum(r[field] >= 8 > r["gold"] for r in results),
        }
    report = {"summary": summary, "examples": results}
    (ROOT / "models/eval/ocr-robustness.json").write_text(json.dumps(report, indent=2), encoding="utf8")
    print(summary)


if __name__ == "__main__":
    main()
