"""Measure the local OCR and inference workers sequentially on synthetic inputs."""
import io
import argparse
from collections import Counter
import re
import json
import os
from pathlib import Path
import subprocess
import sys
import threading
import time

from PIL import Image, ImageDraw, ImageFont
import psutil

ROOT = Path(__file__).resolve().parents[1]
OCR = ROOT / "electron-app/python/ocr_easy.py"
LINES = [
    "Bring a notebook to class tomorrow.",
    "Five stars for my alarm on a Sunday. Brilliant.",
    "Maya: Was that a joke or are you asking for help?",
    "Chris: I meant it. Can we talk in private?",
]


def run(command, data):
    env = dict(os.environ, OMP_NUM_THREADS="2", MKL_NUM_THREADS="2",
               TOKENIZERS_PARALLELISM="false", PYTHONUTF8="1")
    env.pop("CAREKOALA_API_TOKEN", None)
    started = time.perf_counter()
    proc = subprocess.Popen(command, cwd=ROOT, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                            stderr=subprocess.PIPE, env=env)
    stop = threading.Event()
    peak = 0

    def sample():
        nonlocal peak
        try:
            parent = psutil.Process(proc.pid)
            while not stop.is_set():
                total = 0
                for child in [parent, *parent.children(recursive=True)]:
                    try:
                        total += child.memory_info().rss
                    except psutil.Error:
                        continue
                peak = max(peak, total)
                stop.wait(.04)
        except psutil.NoSuchProcess:
            pass

    sampler = threading.Thread(target=sample)
    sampler.start()
    try:
        out, _ = proc.communicate(data, timeout=240)
    except subprocess.TimeoutExpired:
        for child in psutil.Process(proc.pid).children(recursive=True):
            child.kill()
        proc.kill()
        proc.communicate()
        raise
    finally:
        stop.set()
        sampler.join()
    if proc.returncode:
        raise RuntimeError(f"Worker failed with code {proc.returncode}")
    return json.loads(out), dict(seconds=round(time.perf_counter() - started, 2),
                                 peak_worker_mib=round(peak / 1024**2))


def frame(size=34, dark=False):
    image = Image.new("RGB", (1920, 1080), "#20232c" if dark else "white")
    font = ImageFont.truetype("arial.ttf", size)
    draw = ImageDraw.Draw(image)
    for i, text in enumerate(LINES):
        draw.text((80, 110 + i * (size + 46)), text, font=font, fill="white" if dark else "black")
    buf = io.BytesIO()
    image.save(buf, "PNG")
    return buf.tell().to_bytes(4, "big") + buf.getvalue()


def match(results):
    reference = " ".join(LINES)
    tokens = Counter(re.findall(r"\w+", reference.casefold()))
    summary = []
    for result in results:
        text = " ".join(item["text"] for item in result["lines"])
        words = Counter(re.findall(r"\w+", text.casefold()))
        summary.append(dict(exact=text == reference, matched=(words & tokens).total(),
                            expected=tokens.total(), returned=words.total()))
    return summary


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--ocr-comparison", action="store_true")
    args = parser.parse_args()
    os.environ["CAREKOALA_OCR_ENGINE"] = "easyocr"
    if not os.environ.get("CAREKOALA_OCR_MODELS"):
        raise RuntimeError("Set CAREKOALA_OCR_MODELS to the offline EasyOCR directory")
    inputs = frame()
    if args.ocr_comparison:
        inputs += frame(20, True) + frame(14) + frame(14, True)
        engine = Path(os.environ["SystemRoot"]) / "System32/WindowsPowerShell/v1.0/powershell.exe"
        windows, stats = run([engine, "-NoProfile", "-NonInteractive", "-ExecutionPolicy",
                              "RemoteSigned", "-File",
                              ROOT / "scripts/benchmark_windows_ocr.ps1"], inputs)
        print(json.dumps({"windows": stats, "recognition": match(windows)}), flush=True)
        rapid_python = ROOT / "runtime/rapidocr/Scripts/python.exe"
        if rapid_python.exists():
            os.environ["CAREKOALA_OCR_ENGINE"] = "rapidocr"
            rapid, stats = run([rapid_python, "-B", OCR, "--frames"], inputs)
            print(json.dumps({"rapidocr": stats, "recognition": match(rapid)}), flush=True)
            os.environ["CAREKOALA_OCR_ENGINE"] = "easyocr"
    results, ocr = run([sys.executable, "-B", OCR, "--frames"], inputs)
    if args.ocr_comparison:
        print(json.dumps({"easyocr": ocr, "recognition": match(results)}), flush=True)
        return
    lines = results[0]["lines"]
    if results[0]["engine"] != "easyocr" or not lines:
        raise RuntimeError("Expected a nonempty EasyOCR result")
    print(json.dumps({"easyocr": ocr, "lines": len(lines)}), flush=True)
    data = dict(conversation_id="bench", boundaries=[], messages=[
        dict(id=f"M{i}", speaker="other", text=row["text"]) for i, row in enumerate(lines, 1)])
    result, model = run([sys.executable, "-B", "-m", "boundary_ml.inference_worker"],
                        json.dumps(data).encode())
    print(json.dumps({"v5": model, "windows": result["windows"]}))


if __name__ == "__main__":
    main()
