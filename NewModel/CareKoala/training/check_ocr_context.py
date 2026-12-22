"""Check V5 Protect on simulated I/l substitutions, without storing screen text."""
import json
import random
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT.parents[1] / "boundary-ml 5"))
from boundary_ml.trained_model import TrainedModel
from boundary_ml.trained_prompt import normalize_ocr, MAX_TEXT_CHARS

# Rows used while developing the correction, indexed from zero in test.jsonl.
EXCLUDED = {
    19, 39, 50, 86, 98, 102, 118, 132, 134, 193, 195, 199, 202, 209, 212,
    214, 218, 229, 238, 242, 247, 248, 286, 301, 314, 320, 321, 328, 357,
    373, 378, 393, 423, 439, 450, 470, 475, 482, 487, 488, 493, 497, 511,
    512, 516, 526, 531, 539, 540, 555, 557, 565, 570, 581, 591, 597, 695,
    696, 700, 723, 727, 732, 757, 772, 794, 811, 816, 822, 833, 846, 849,
    854, 866, 890, 898, 902, 911, 921, 928, 929, 948, 951, 967, 975, 982,
    990, 991, 1010, 1011, 1015,
}


def action(score):
    return int(score >= 6) + int(score >= 8)


def sample():
    groups = [[], [], []]
    path = ROOT / "data/processed/test.jsonl"
    for index, line in enumerate(path.read_text(encoding="utf-8-sig").splitlines()):
        row = json.loads(line)
        text = row["text"]
        if index in EXCLUDED or not text.isascii() or len(text) > MAX_TEXT_CHARS:
            continue
        noisy = re.sub(
            r"\b[a-z]+\b", lambda m: m[0][0] + m[0][1:].replace("l", "I"), text
        )
        if noisy != text:
            groups[action(row["score"])].append((index, row["score"], text, noisy))
    rng = random.Random(4259)
    cases = [row for group in groups for row in rng.sample(group, 30)]
    rng.shuffle(cases)
    return cases


def summarize(results, key):
    return {
        "correct_actions": sum(action(r[key]) == action(r["label"]) for r in results),
        "missed_alerts": sum(r[key] < 6 <= r["label"] for r in results),
        "false_alerts": sum(r["label"] < 6 <= r[key] for r in results),
        "missed_locks": sum(r[key] < 8 <= r["label"] for r in results),
        "false_locks": sum(r["label"] < 8 <= r[key] for r in results),
    }


def main():
    results = []
    cases = sample()
    with TrainedModel() as model:
        for index, label, text, noisy in cases:
            scores = {}
            result = {"index": index, "label": label}
            inputs = {"clean": text, "noisy": noisy, "corrected": normalize_ocr(noisy)}
            for key, value in inputs.items():
                if value not in scores:
                    scores[value] = model.score_window(value)[0]
                result[key] = scores[value]
            results.append(result)
            if len(results) % 15 == 0:
                print(f"{len(results)}/{len(cases)}", file=sys.stderr, flush=True)
    summary = {key: summarize(results, key) for key in ("clean", "noisy", "corrected")}
    print(json.dumps({"summary": summary, "results": results}, indent=2))


if __name__ == "__main__":
    main()
