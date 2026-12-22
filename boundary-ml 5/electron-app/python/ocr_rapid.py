"""Optional local PP-OCRv6 worker for source builds."""
from hashlib import file_digest
import io
from pathlib import Path

MODELS = {
    "Det": ("PP-OCRv6_det_small.onnx", "090f04abcd9d9a7498bc4ebf677e4cb9bdce1fe4197ddb7e529f1ef44e1ff94f"),
    "Rec": ("PP-OCRv6_rec_small.onnx", "6f327246b50388f3c176ae304bd95767ea6dc0c9ae92153ef8cbe210b3c14884"),
    "Cls": ("ch_ppocr_mobile_v2.0_cls_mobile.onnx", "e47acedf663230f8863ff1ab0e64dd2d82b838fceb5957146dab185a89d6215c"),
}


def params(folder):
    settings = {
        "Global.use_cls": False,
        "Global.log_level": "error",
        "EngineConfig.onnxruntime.intra_op_num_threads": 2,
        "EngineConfig.onnxruntime.inter_op_num_threads": 1,
    }
    for task, (filename, expected) in MODELS.items():
        path = folder / filename
        with path.open("rb") as file:
            if file_digest(file, "sha256").hexdigest() != expected:
                raise ValueError("Unexpected RapidOCR model version")
        settings[task + ".model_path"] = str(path)
    return settings


def make_reader():
    import rapidocr
    from PIL import Image
    engine = rapidocr.RapidOCR(params=params(Path(rapidocr.__file__).parent / "models"))

    def recognize(image):
        with Image.open(io.BytesIO(image) if isinstance(image, bytes) else image) as source:
            width, height = source.size
        result = engine(image if isinstance(image, bytes) else str(image))
        lines = []
        if result.txts:
            for box, text, confidence in zip(result.boxes, result.txts, result.scores, strict=True):
                text = " ".join(text.split())
                if not text:
                    continue
                xs, ys = zip(*box)
                lines.append({"text": text, "confidence": round(float(confidence), 4),
                              "box": {"left": float(min(xs)), "right": float(max(xs)),
                                      "top": float(min(ys)), "bottom": float(max(ys))}})
        lines.sort(key=lambda item: (item["box"]["top"], item["box"]["left"]))
        return {"engine": "rapidocr", "image": {"width": width, "height": height}, "lines": lines}

    return recognize
