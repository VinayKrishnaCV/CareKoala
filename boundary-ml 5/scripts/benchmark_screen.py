"""Compare the desktop's grouped and separate inference paths on synthetic rows."""
import json
import subprocess
import sys
from pathlib import Path
from time import perf_counter

from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from boundary_ml.api import SESSION, app


def requests():
    js = """
    const {screenRequests} = require('./pipeline');
    const messages = Array.from({length:71}, (_, i) => ({
      id:'M'+(i+1), speaker:'other',
      text:i===70 ? "I am planning to hurt myself tonight." : 'page '+(i+1),
    }));
    const input = {conversation_id:'offline-benchmark', messages, boundaries:[]};
    console.log(JSON.stringify([...screenRequests(input,true)]));
    """
    data = subprocess.check_output(["node", "-e", js], cwd=ROOT / "electron-app", text=True)
    batch, = json.loads(data)
    assert [len(item["messages"]) for item in batch["requests"]] == [40, 35]
    return batch


def main():
    batch = requests()
    with TestClient(app, headers={"Authorization": "Bearer " + SESSION.decode()}) as client:
        def score(path, data):
            response = client.post(path, json=data)
            response.raise_for_status()
            return response.json()

        previous, grouped = [], []
        for index in range(2):
            for together in (bool(index), not index):
                start = perf_counter()
                if together:
                    result = score("/analyze/screen", batch)
                    grouped.append(perf_counter() - start)
                else:
                    result = [score("/analyze/real", item) for item in batch["requests"]]
                    previous.append(perf_counter() - start)
                if index == 0 and not together:
                    reference = result
                if result != reference:
                    raise RuntimeError("Grouped and separate results disagree")
                print("grouped" if together else "separate", [r["score"] for r in result], flush=True)
    print(json.dumps({"rows":71, "separate_seconds":previous, "grouped_seconds":grouped}))


if __name__ == "__main__":
    main()
