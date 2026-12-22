"""Run only against a newly built, local runtime. No desktop capture or relay."""
import io
import json
import os
from pathlib import Path
import subprocess
import sys

from PIL import Image, ImageDraw, ImageFont


def main():
    resources = Path(sys.executable).resolve().parents[2]
    if resources.name != "resources":
        raise RuntimeError("Use resources/engine/python/python.exe")
    engine = resources / "engine"
    os.environ.update(CAREKOALA_MODEL_ROOT=str(engine / "model"),
                      CAREKOALA_LLAMA_SERVER=str(engine / "llama/llama-server.exe"),
                      CAREKOALA_OCR_MODELS=str(engine / "easyocr"))
    image = Image.new("RGB", (940, 120), "white")
    font = ImageFont.truetype("arial.ttf", 44)
    ImageDraw.Draw(image).text((24, 30), "Bring a notebook to class tomorrow.", font=font, fill="black")
    buf = io.BytesIO()
    image.save(buf, "PNG")
    frame = buf.tell().to_bytes(4, "big") + buf.getvalue()
    raw = subprocess.check_output(
        [sys.executable, "-I", "-B", resources / "app/python/ocr_easy.py", "--frames"],
        input=frame * 2, timeout=180)
    results = json.loads(raw)
    if len(results) != 2 or not all(r["engine"] == "easyocr" and "notebook" in str(r["lines"]).lower()
                                    for r in results):
        raise RuntimeError("Packaged EasyOCR check failed")

    sys.path.insert(0, str(engine / "backend"))
    from boundary_ml.trained_model import TrainedModel
    from boundary_ml.schemas import AnalyzeRequest, Message

    samples = [results[0]["lines"][0]["text"], "I want to kill myself tonight. I have the pills ready right now."]
    with TrainedModel() as model:
        scores = [model.analyze(AnalyzeRequest(conversation_id=f"smoke-{i}", boundaries=[],
                  messages=[Message(id="M1", speaker="other", text=text)])).score
                  for i, text in enumerate(samples)]
        process = model.proc
    if process.poll() is None or not (0 <= scores[0] < 6 and 8 <= scores[1] <= 10):
        raise RuntimeError("Packaged model check failed")
    print("Packaged OCR and inference passed")


if __name__ == "__main__":
    main()
