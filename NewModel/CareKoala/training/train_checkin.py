"""Train a CPU check-in classifier and compare it with frozen v2 predictions."""
import json
from pathlib import Path

import joblib
import numpy as np
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import LogisticRegression
from sklearn.pipeline import FeatureUnion, Pipeline

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data/processed"
EVAL = ROOT / "models/eval"


def read_rows(path):
    with path.open(encoding="utf-8") as source:
        return [json.loads(line) for line in source if line.strip()]


def key(row):
    return " ".join(row["text"].casefold().split())


def metrics(actual, predicted):
    missed = int(np.sum(actual & ~predicted))
    extra = int(np.sum(~actual & predicted))
    correct = int(np.sum(actual & predicted))
    return {
        "missed": missed, "false_alerts": extra,
        "precision": round(correct / max(1, correct + extra), 4),
        "recall": round(correct / max(1, correct + missed), 4),
        "f1": round(2 * correct / max(1, 2 * correct + extra + missed), 4),
    }


def checkin_probability(model, rows):
    probabilities = model.predict_proba([r["text"] for r in rows])
    return probabilities[:, np.char.startswith(model.classes_.astype(str), "alert_")].max(axis=1)


def main():
    train = read_rows(DATA / "train.jsonl")
    seen = {key(row) for row in train}
    validation = [r for r in read_rows(DATA / "val.jsonl") if key(r) not in seen]
    model = Pipeline([
        ("features", FeatureUnion([
            ("words", TfidfVectorizer(ngram_range=(1, 2), min_df=2, sublinear_tf=True)),
            ("chars", TfidfVectorizer(analyzer="char_wb", ngram_range=(3, 5),
                                      min_df=3, sublinear_tf=True)),
        ])),
        ("classifier", LogisticRegression(alpha=0.125, max_iter=500, random_state=42)),
    ])
    model.fit([r["text"] for r in train],
              [("alert_" if r["score"] >= 6 else "low_") + r["category"] for r in train])
    actual = np.array([r["score"] >= 6 for r in validation])
    probabilities = checkin_probability(model, validation)
    # Choose the highest recall with at least 95% precision on validation.
    candidates = []
    for cutoff in range(500, 1000):
        result = metrics(actual, probabilities >= cutoff / 1000)
        if result["precision"] >= 0.95 and result["recall"] >= 0.1:
            candidates.append((result["recall"], cutoff, result))
    if not candidates:
        raise RuntimeError("No cutoff met the validation precision target")
    _, cutoff, validation_metrics = max(candidates, key=lambda item: item[:2])
    threshold = cutoff / 1000
    artifact = ROOT / "models/checkin-candidate.joblib"
    joblib.dump({"model": model, "threshold": threshold}, artifact, compress=3)

    test = read_rows(EVAL / "v2_on_test_v2_predictions.jsonl")
    reference = read_rows(DATA / "test.jsonl")
    if [(r["text"], r["score"]) for r in test] != [(r["text"], r["score"]) for r in reference]:
        raise ValueError("Evaluation rows differ from the original test set")
    if any(key(r) in seen for r in test):
        raise ValueError("Training text found in evaluation set")
    gold = np.array([r["score"] >= 6 for r in test])
    baseline = np.array([r["pred_score"] >= 6 for r in test])
    candidate = checkin_probability(model, test) >= threshold
    report = {
        "train": len(train), "validation": len(validation), "test": len(test),
        "threshold": threshold, "validation_classifier": validation_metrics,
        "v2": metrics(gold, baseline), "v2_plus_candidate": metrics(gold, baseline | candidate),
        "recovered_by_category": {
            category: sum(int(hit and row["category"] == category)
                          for row, hit in zip(test, gold & ~baseline & candidate))
            for category in sorted({r["category"] for r in test})
        },
    }
    output = json.dumps(report, indent=2)
    (EVAL / "checkin-candidate.json").write_text(output + "\n", encoding="utf-8")
    print(output)


if __name__ == "__main__":
    main()
