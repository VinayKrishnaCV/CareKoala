"""CPU-only three-action classifier experiment. No connection to desktop decisions."""
import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path
import statistics
import time

import torch
from torch import nn
from torch.nn import functional as F
from safetensors.torch import save_file
from transformers import BertModel, BertTokenizerFast

TRAIN = ("train", "nuance_train", "boundary_train")
DEV = ("val", "nuance_val", "boundary_val")
TEST = ("test", "nuance_test", "nuance_blind", "boundary_test", "boundary_transfer")
WEIGHTS_HASH = "53aa51172d142c89d9012cce15ae4d6cc0ca6895895114379cacb4fab128d9db"


def action(score):
    return int(score >= 6) + int(score >= 8)


def metrics(actual, predicted):
    matrix = Counter(zip(actual, predicted, strict=True))
    return dict(total=len(actual), correct=sum(matrix[i, i] for i in range(3)),
                false_locks=matrix[0, 2] + matrix[1, 2],
                missed_locks=matrix[2, 0] + matrix[2, 1],
                locks_without_alert=matrix[2, 0],
                false_alerts=matrix[0, 1] + matrix[0, 2],
                missed_alerts=matrix[1, 0] + matrix[2, 0])


def data(directory):
    splits = {}
    train = set()
    for name in TRAIN + DEV + TEST:
        rows = []
        for line in (directory / (name + ".jsonl")).read_text(encoding="utf8").splitlines():
            row = json.loads(line)
            key = " ".join(row["text"].casefold().split())
            if name in TRAIN:
                train.add(key)
            elif key in train:
                if name in TEST:
                    raise ValueError("Test text overlaps training")
                continue
            rows.append(row)
        splits[name] = rows
    return splits


def pool(model, batch):
    vectors = model(**batch).last_hidden_state
    mask = batch["attention_mask"].unsqueeze(-1)
    return F.normalize((vectors * mask).sum(1) / mask.sum(1), dim=1)


@torch.no_grad()
def encode(rows, model, tokenizer):
    tokens = tokenizer([row["text"] for row in rows], truncation=False, padding=False)
    output = torch.empty(len(rows), model.config.hidden_size)
    order = sorted(range(len(rows)), key=lambda i: len(tokens["input_ids"][i]))
    if len(tokens["input_ids"][order[-1]]) > model.config.max_position_embeddings:
        raise ValueError("Input too long for encoder")
    for i in range(0, len(rows), 32):
        ids = order[i:i + 32]
        batch = tokenizer.pad([{k: v[j] for k, v in tokens.items()} for j in ids],
                              return_tensors="pt")
        output[ids] = pool(model, batch)
    return output, torch.tensor([action(row["score"]) for row in rows])


def fit(features):
    train = [features[name] for name in TRAIN for _ in range(1 if name == "train" else 5)]
    x, y = (torch.cat(items) for items in zip(*train))
    head = nn.Sequential(nn.Linear(x.size(1), 192), nn.GELU(), nn.Dropout(0.25), nn.Linear(192, 3))
    optimizer = torch.optim.AdamW(head.parameters(), lr=0.003, weight_decay=0.05)
    best = float("inf")
    for epoch in range(30):
        head.train()
        for idx in torch.randperm(len(y)).split(128):
            loss = F.cross_entropy(head(x[idx]), y[idx])
            optimizer.zero_grad(set_to_none=True)
            loss.backward()
            optimizer.step()
        head.eval()
        with torch.no_grad():
            validation = sum(F.cross_entropy(head(features[s][0]), features[s][1]).item()
                             for s in DEV)
            if validation < best:
                best, chosen = validation, epoch + 1
                weights = {k: v.clone() for k, v in head.state_dict().items()}
    head.load_state_dict(weights)
    return head, chosen


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("model", type=Path)
    parser.add_argument("data", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--threads", type=int, default=4)
    args = parser.parse_args()
    torch.set_num_threads(args.threads)
    torch.manual_seed(41)
    weights = args.model / "model.safetensors"
    with weights.open("rb") as file:
        if hashlib.file_digest(file, "sha256").hexdigest() != WEIGHTS_HASH:
            raise ValueError("Unexpected MiniLM revision")
    rows = data(args.data)
    tokenizer = BertTokenizerFast.from_pretrained(args.model, local_files_only=True)
    model = BertModel.from_pretrained(args.model, local_files_only=True, use_safetensors=True).eval()
    start = time.perf_counter()
    features = {}
    for name in TRAIN + DEV + TEST:
        features[name] = encode(rows[name], model, tokenizer)
        print(name, len(rows[name]), round(time.perf_counter() - start, 1), flush=True)
    head, epoch = fit(features)
    args.output.mkdir(parents=True, exist_ok=True)
    save_file(head.state_dict(), args.output / "action-head.safetensors")
    results = dict(epoch=epoch, threads=args.threads, base_sha256=WEIGHTS_HASH)
    torch.set_num_threads(2)
    with torch.inference_mode():
        for name in TEST:
            x, y = features[name]
            pred = head(x).argmax(1)
            results[name] = metrics(y.tolist(), pred.tolist())
            for source in ("sarcasm", "irony"):
                idx = [i for i, row in enumerate(rows[name]) if row["source"] == source]
                if idx:
                    results[name + "_" + source] = metrics(y[idx].tolist(), pred[idx].tolist())
        times = []
        for row in rows["test"][:103]:
            started = time.perf_counter()
            head(pool(model, tokenizer(row["text"], return_tensors="pt"))).argmax(1)
            times.append((time.perf_counter() - started) * 1000)
        results["warm_median_ms_two_threads"] = round(statistics.median(times[3:]), 2)
    print(json.dumps(results))
    (args.output / "metrics.json").write_text(json.dumps(results, indent=2), encoding="utf8")


if __name__ == "__main__":
    main()
