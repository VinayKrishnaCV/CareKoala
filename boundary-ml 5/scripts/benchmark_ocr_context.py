"""Compare synthetic OCR transcription and V5 action changes on held-out dialogue."""
import argparse
import io
import json
import os
from pathlib import Path
import re
import sys

from PIL import Image, ImageDraw, ImageFont
from benchmark_workers import ROOT, OCR, run

sys.path.insert(0, str(ROOT))
from boundary_ml.trained_model import TrainedModel
from boundary_ml.trained_prompt import normalize_ocr


def band(score):
    return int(score >= 6) + int(score >= 8)


def render(rows, dark):
    image = Image.new("RGB", (1920, 1080), "#20232c" if dark else "white")
    draw = ImageDraw.Draw(image)
    font = ImageFont.truetype("arial.ttf", 20)
    for i, row in enumerate(rows):
        if draw.textlength(row["text"], font=font) > 1820:
            raise ValueError("Test item would be clipped")
        draw.text((42, 12 + 66 * i), row["text"], font=font,
                  fill="white" if dark else "black")
    buf = io.BytesIO()
    image.save(buf, "PNG")
    return buf.tell().to_bytes(4, "big") + buf.getvalue()


def transcribe(rows):
    frames = [render(rows[i:i + 16], bool((i // 16) % 2)) for i in range(0, len(rows), 16)]
    python = ROOT / "runtime/rapidocr/Scripts/python.exe" if (
        os.environ["CAREKOALA_OCR_ENGINE"] == "rapidocr") else sys.executable
    output, stats = run([python, "-B", OCR, "--frames"], b"".join(frames))
    if len(output) != len(frames):
        raise ValueError("Incomplete frame batch")
    text = [[] for _ in rows]
    for i, result in enumerate(output):
        if result["engine"] != os.environ["CAREKOALA_OCR_ENGINE"]:
            raise RuntimeError("Wrong OCR engine")
        for line in result["lines"]:
            box = line["box"]
            index = int((box["top"] + box["bottom"]) / 132)
            if 0 <= index < 16:
                text[i * 16 + index].append((box["left"], line["text"]))
    return [" ".join(s for _, s in sorted(parts)) for parts in text], stats


def words(s):
    return re.findall(r"\w+", s.casefold())


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("data", type=Path)
    parser.add_argument("--engine", choices=("rapidocr", "easyocr"), required=True)
    args = parser.parse_args()
    os.environ["CAREKOALA_OCR_ENGINE"] = args.engine
    if args.engine == "easyocr" and not os.environ.get("CAREKOALA_OCR_MODELS"):
        raise ValueError("Set CAREKOALA_OCR_MODELS for offline use")
    rows = []
    for split in ("nuance_test", "nuance_blind"):
        rows.extend(json.loads(line) for line in (args.data / (split + ".jsonl"))
                    .read_text(encoding="utf-8").splitlines())
    if len(rows) != 128:
        raise ValueError("Expected 96 nuance and 32 dialogue examples")
    texts, stats = transcribe(rows)
    print(json.dumps(dict(engine=args.engine, **stats, empty=texts.count(""),
                          identical=sum(t == r["text"] for r, t in zip(rows, texts)),
                          same_words=sum(words(t) == words(r["text"]) for r, t in zip(rows, texts)))),
          flush=True)
    # Repeat both evaluations in the same local runtime for all changed rows.
    changed = [(r, t) for r, t in zip(rows, texts)
               if normalize_ocr(t) != normalize_ocr(r["text"])]
    lost = gained = missed_locks = false_locks = flips = 0
    if changed:
        with TrainedModel() as model:
            for row, text in changed:
                clean = band(model.score_window(normalize_ocr(row["text"]))[0])
                predicted = band(model.score_window(normalize_ocr(text))[0]) if text else None
                gold = band(row["score"])
                flips += int(predicted != clean)
                lost += int(clean == gold and predicted != gold)
                gained += int(clean != gold and predicted == gold)
                missed_locks += int(gold == clean == 2 and predicted != 2)
                false_locks += int(gold != 2 and clean != 2 and predicted == 2)
    print(json.dumps(dict(changed=len(changed), flips=flips, lost=lost, gained=gained,
                          added_missed_locks=missed_locks, added_false_locks=false_locks)))


if __name__ == "__main__":
    main()
