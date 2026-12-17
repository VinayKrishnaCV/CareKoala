"""Continue the v2 final feed-forward LoRA using cached, frozen Llama activations."""
import argparse
import hashlib
import json
import sys
import time
from pathlib import Path

import torch
import torch.nn.functional as F
from tokenizers import Tokenizer

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "engine"))
sys.path.insert(0, str(ROOT / "training/third_party/llama.cpp/gguf-py"))
import gguf
from prompt import ANSWER_PREFIX, CATEGORIES, build_prompt

MODELS = ROOT / "models"
BASE = MODELS / "base/Llama-3.2-1B-Instruct-Q4_K_M.gguf"
V2 = MODELS / "carekoala-lora-v2.gguf"
WORK = MODELS / "v3-work"
DTYPE = torch.bfloat16


def read(split):
    path = ROOT / f"data/processed/{split}.jsonl"
    return [json.loads(line) for line in path.read_text(encoding="utf8").splitlines()]


def tensors(path):
    return {t.name: t for t in gguf.GGUFReader(str(path)).tensors}


def weight(tensor):
    data = gguf.dequantize(tensor.data, tensor.tensor_type)
    return torch.from_numpy(data.copy()).to(DTYPE)


def norm(x, scale):
    return F.rms_norm(x.float(), (2048,), scale.float(), eps=1e-5).to(x.dtype)


class FrozenLlama:
    def __init__(self):
        base, adapter = tensors(BASE), tensors(V2)
        self.embed = weight(base["token_embd.weight"])
        self.out = weight(base["output_norm.weight"])
        self.freq = 500000.0 ** (-torch.arange(32).float() / 32) / weight(base["rope_freqs.weight"]).float()
        self.blocks = []
        for layer in range(16):
            block = {}
            for name in ("attn_norm", "attn_q", "attn_k", "attn_v", "attn_output",
                         "ffn_norm", "ffn_gate", "ffn_up", "ffn_down"):
                key = f"blk.{layer}.{name}.weight"
                matrix = weight(base[key])
                if key + ".lora_a" in adapter:
                    a = weight(adapter[key + ".lora_a"])
                    b = weight(adapter[key + ".lora_b"])
                    matrix = (matrix.float() + 2 * (b.float() @ a.float())).to(DTYPE)
                block[name] = matrix
            self.blocks.append(block)

    def features(self, ids, positions):
        x = self.embed[ids]
        batch, length = ids.shape
        angles = torch.arange(length)[:, None] * self.freq
        cos, sin = angles.cos().to(DTYPE), angles.sin().to(DTYPE)

        def rotate(t):
            pairs = t.view(batch, length, -1, 32, 2).transpose(1, 2)
            a, b = pairs.unbind(-1)
            return torch.stack((a*cos - b*sin, a*sin + b*cos), -1).flatten(-2)

        for i, block in enumerate(self.blocks):
            h = norm(x, block["attn_norm"])
            q = rotate(F.linear(h, block["attn_q"]))
            k = rotate(F.linear(h, block["attn_k"]))
            v = F.linear(h, block["attn_v"]).view(batch, length, 8, 64).transpose(1, 2)
            attn = F.scaled_dot_product_attention(
                q, k.repeat_interleave(4, 1), v.repeat_interleave(4, 1), is_causal=True)
            x = x + F.linear(attn.transpose(1, 2).reshape(batch, length, 2048), block["attn_output"])
            if i == 15:
                return x[torch.arange(batch)[:, None], positions]
            h = norm(x, block["ffn_norm"])
            z = F.silu(F.linear(h, block["ffn_gate"])) * F.linear(h, block["ffn_up"])
            x = x + F.linear(z, block["ffn_down"])


def encode(rows):
    tokenizer = Tokenizer.from_file(str(MODELS / "base/tokenizer.json"))
    def ids(text):
        return tokenizer.encode(text, add_special_tokens=False).ids
    labels = [ids(str(i))[0] for i in range(11)] + [ids(c)[0] for c in CATEGORIES]
    assert len(set(labels)) == len(labels)
    examples = []
    for row in rows:
        prompt = ids(build_prompt(row["text"]) + ANSWER_PREFIX)
        suffix = ids(str(row["score"]) + ', "category": "')
        assert suffix[0] == labels[row["score"]]
        examples.append((prompt + suffix, len(prompt) - 1))
    return examples, labels


@torch.inference_mode()
def cache(split, llama):
    rows = read(split)
    examples, labels = encode(rows)
    order = sorted(range(len(rows)), key=lambda i: len(examples[i][0]))
    output = torch.empty(len(rows), 2, 2048, dtype=DTYPE)
    started = time.monotonic()
    path = WORK / f"{split}.pt"
    start = 0
    if path.exists():
        saved = torch.load(path, weights_only=True)
        assert saved["signature"] == signature(split)
        output, start = saved["features"], saved["count"]
    for begin in range(start, len(rows), 8):
        batch = order[begin:begin + 8]
        ids = torch.nn.utils.rnn.pad_sequence(
            [torch.tensor(examples[i][0]) for i in batch], batch_first=True)
        positions = torch.tensor([[examples[i][1], len(examples[i][0])-1] for i in batch])
        output[batch] = llama.features(ids, positions)
        count = begin + len(batch)
        if count % 256 == 0 or count == len(rows) or count == 32:
            tmp = path.with_suffix(".tmp")
            torch.save(dict(features=output, count=count, signature=signature(split)), tmp)
            tmp.replace(path)
            print(split, count, "of", len(rows), round(time.monotonic()-started, 1), "seconds", flush=True)
    block = llama.blocks[-1]
    h = norm(output[:, 0], block["ffn_norm"])
    z = F.silu(F.linear(h, block["ffn_gate"])) * F.linear(h, block["ffn_up"])
    final = norm(output[:, 0] + F.linear(z, block["ffn_down"]), llama.out)
    logits = F.linear(final.float(), llama.embed[labels[:11]].float())
    scores = torch.tensor([r["score"] for r in rows])
    print(split, "v2 score accuracy", (logits.argmax(1) == scores).float().mean().item(), flush=True)


def signature(split):
    return hashlib.sha256((ROOT / f"data/processed/{split}.jsonl").read_bytes()).hexdigest()


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--threads", type=int, default=6)
    args = parser.parse_args()
    torch.set_num_threads(args.threads)
    WORK.mkdir(exist_ok=True)
    llama = FrozenLlama()
    cache("val", llama)
    cache("train", llama)
