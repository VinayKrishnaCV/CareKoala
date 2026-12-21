"""Score one local request or a bounded set of segments from the same screen."""
import json
import sys
from .schemas import AnalyzeRequest, ScreenBatch

def main():
    from .trained_model import TrainedModel
    request = json.load(sys.stdin)
    with TrainedModel() as model:
        if "requests" in request:
            batch = ScreenBatch.model_validate(request)
            result = [r.model_dump(mode="json") for r in model.analyze_screen(batch.requests)]
        else:
            result = model.analyze(AnalyzeRequest.model_validate(request)).model_dump(mode="json")
    print(json.dumps(result))

if __name__ == "__main__":
    main()
