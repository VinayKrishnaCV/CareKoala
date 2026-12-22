"""Resumable CPU evaluation of exported GGUF adapters with CareKoala's strict decoder."""
import argparse
import hashlib
import json
import os
import socket
import subprocess
import sys
import time
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT.parents[1] / "boundary-ml 5"))
from boundary_ml.trained_model import BASE, TrainedModel, server_path

OUT = ROOT / "models/eval"
SIZES = {"test": 1017, "val": 553, "nuance_test": 96, "nuance_blind": 32, "boundary_test": 90}
SIZES["boundary_transfer"] = 36


def digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def metrics(rows):
    def action(score):
        return (score >= 6) + (score >= 8)
    scores = [(r["score"], r["pred_score"]) for r in rows]
    n = len(rows)
    summary = {
        "n": n,
        "correct_actions": sum(action(g) == action(p) for g, p in scores),
        "exact": sum(g == p for g, p in scores),
        "within_one": sum(abs(g - p) <= 1 for g, p in scores),
        "mae": round(sum(abs(g - p) for g, p in scores) / n, 5),
        "correct_categories": sum(r["category"] == r["pred_category"] for r in rows),
    }
    for threshold in (6, 7, 8):
        tp = sum(g >= threshold and p >= threshold for g, p in scores)
        fp = sum(g < threshold <= p for g, p in scores)
        fn = sum(p < threshold <= g for g, p in scores)
        summary[str(threshold)] = dict(misses=fn, false_positives=fp,
            precision=round(tp / max(1, tp + fp), 5), recall=round(tp / max(1, tp + fn), 5),
            f1=round(2 * tp / max(1, 2 * tp + fp + fn), 5))
    return summary


def run(args):
    adapter = ROOT / "models" / (args.adapter + ".gguf")
    source = ROOT / f"data/processed/{args.split}.jsonl"
    rows = [json.loads(line) for line in source.read_text(encoding="utf8").splitlines()]
    if len(rows) != SIZES[args.split]:
        raise ValueError("Unexpected evaluation set size")
    OUT.mkdir(parents=True, exist_ok=True)
    prefix = OUT / f"{args.adapter}-{args.split}-cpu"
    output = prefix.with_suffix(".jsonl")
    config = dict(base=digest(BASE), adapter=digest(adapter), dataset=digest(source),
                  server=digest(server_path()), slots=args.slots, threads=args.threads)
    meta = prefix.with_suffix(".config.json")
    if output.exists() and json.loads(meta.read_text()) != config:
        raise ValueError("Run configuration changed. Use a fresh adapter name.")
    meta.write_text(json.dumps(config, indent=2))
    results = []
    if output.exists():
        with output.open("rb+") as stream:
            while line := stream.readline():
                if not line.endswith(b"\n"):
                    stream.truncate(stream.tell() - len(line))
                    break
                row = json.loads(line)
                assert row["index"] == len(results)
                results.append(row)

    model = TrainedModel()
    model.http = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        model.port = sock.getsockname()[1]
    cmd = [str(server_path()), "-m", str(BASE), "--lora", str(adapter), "--host", "127.0.0.1",
           "--port", str(model.port), "-ngl", "0", "-t", str(args.threads), "-tb", str(args.threads),
           "-np", str(args.slots), "-c", str(2048 * args.slots), "--no-webui", "--cache-ram", "0"]

    def predict(index):
        row = rows[index]
        score, category = model.score_window(row["text"])
        return dict(index=index, score=row["score"], category=row["category"],
                    pred_score=score, pred_category=category)

    start = time.monotonic()
    with prefix.with_suffix(".server.log").open("ab") as log, output.open("a", encoding="utf8") as stream:
        model.proc = subprocess.Popen(cmd, stdout=log, stderr=log,
            creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0)
        try:
            while time.monotonic() - start < 90:
                if model.proc.poll() is not None:
                    raise RuntimeError("Model startup failed. Inspect the server log.")
                try:
                    with model.http.open(f"http://127.0.0.1:{model.port}/health", timeout=2) as response:
                        if json.load(response)["status"] == "ok":
                            break
                except OSError:
                    time.sleep(0.2)
            else:
                raise TimeoutError("Server startup timed out")
            with ThreadPoolExecutor(args.slots) as pool:
                for result in pool.map(predict, range(len(results), len(rows))):
                    stream.write(json.dumps(result) + "\n")
                    stream.flush()
                    results.append(result)
                    if len(results) % 50 == 0:
                        print(args.adapter, len(results), "of", len(rows), round(time.monotonic()-start), "s", flush=True)
        finally:
            model.close()
    assert len(results) == len(rows)
    report = json.dumps(metrics(results), indent=2)
    prefix.with_suffix(".json").write_text(report + "\n")
    print(report)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("adapter")
    parser.add_argument("--split", choices=SIZES, default="test")
    parser.add_argument("--slots", type=int, default=6)
    parser.add_argument("--threads", type=int, default=4)
    run(parser.parse_args())
