"""Check the optional CPU worker in isolation using a generated image."""
import io
import json
import os
from pathlib import Path
import subprocess
import sys

from PIL import Image, ImageDraw, ImageFont

WORKER = Path(__file__).resolve().parents[1] / "electron-app/python/ocr_easy.py"


def main():
    image = Image.new("RGB", (960, 160), "white")
    ImageDraw.Draw(image).text((20, 40), "Bring a notebook to class tomorrow.",
                               fill="black", font=ImageFont.truetype("arial.ttf", 36))
    output = io.BytesIO()
    image.save(output, "PNG")
    packet = output.tell().to_bytes(4, "big") + output.getvalue()
    raw = subprocess.check_output(
        [sys.executable, "-B", WORKER, "--frames"], input=packet * 2, timeout=120,
        env=dict(os.environ, CAREKOALA_OCR_ENGINE="rapidocr", PYTHONIOENCODING="utf-8"))
    items = json.loads(raw)
    if len(items) != 2:
        raise RuntimeError("Incomplete batch")
    for item in items:
        if item["engine"] != "rapidocr" or item["image"] != {"width": 960, "height": 160}:
            raise RuntimeError("Unexpected reader or size")
        if not any("notebook" in line["text"].casefold() for line in item["lines"]):
            raise RuntimeError("Missing text")
        for line in item["lines"]:
            box = line["box"]
            if not (box["left"] < box["right"] and box["top"] < box["bottom"]
                    and 0 <= line["confidence"] <= 1):
                raise RuntimeError("Invalid OCR coordinates or confidence")
    print("Lite OCR passed on two synthetic displays")


if __name__ == "__main__":
    main()
