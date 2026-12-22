"""Run the fixed post-training audit on exported adapters, without fitting weights."""
import json
from types import SimpleNamespace

from build_boundary import compile_rows
from build_nuance import DATA, key
from compare_v3 import BASE, OUT, SIZES, digest, run
from retrain_v3 import MODELS, read
from verify_boundary import evaluate
from verify_v3 import require, verify_weights

SPLIT = "boundary_transfer"
NAMES = ["carekoala-lora-v5-protect", "carekoala-lora-v6-consensus", "carekoala-lora-v6-preserve"]


def main():
    seen = {key(row["text"]) for split in ("train", "val", "test", "nuance_train", "nuance_val",
            "nuance_test", "nuance_blind", "boundary_train", "boundary_val", "boundary_test")
            for row in read(split)}
    rows = compile_rows("transfer", seen)
    require(len(rows) == SIZES[SPLIT], "Unexpected audit size")
    source = DATA / (SPLIT + ".jsonl")
    encoded = "".join(json.dumps(r) + "\n" for r in rows).encode()
    if source.exists():
        require(source.read_bytes() == encoded, "Audit data changed")
    else:
        source.write_bytes(encoded)
    base = digest(BASE)
    summary = {}
    settings = None
    for name in NAMES:
        verify_weights(name)
        run(SimpleNamespace(adapter=name, split=SPLIT, slots=6, threads=4))
        _, cfg, counts = evaluate(name, SPLIT, rows, base)
        if settings is None:
            settings = cfg
        require(settings == cfg, "Different settings")
        summary[name] = dict(metrics=counts, adapter=digest(MODELS / (name + ".gguf")))
    for name, model in summary.items():
        print(name, model["metrics"]["correct_actions"], model["metrics"]["confusion"])
    (OUT / "v6-transfer.json").write_text(json.dumps(
        dict(settings=settings, results=summary), indent=2) + "\n")


if __name__ == "__main__":
    main()
