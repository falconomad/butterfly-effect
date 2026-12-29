"""Downloads the tone model once and writes it in three sizes, for the folder KAIBO_INTEL_TONE.

    uv run --with onnx python study/sentiment/prepare_model.py FOLDER [--raw DIR]

model.onnx (full, FP32), model_fp16.onnx (half) and model_int8.onnx (eight bit). docs/sentiment-model.md
says which one is used, and why.
"""

import argparse
import hashlib
import json
import shutil
from pathlib import Path

import httpx

NAME = "permissive-models/multilingual-financial-sentiment-small"
REVISION = "4a7732ae6bb427f1e08da7435c8fd78dff26567c"
FILES = {"model.onnx": "onnx/model.onnx", "tokenizer.json": "tokenizer.json", "config.json": "config.json"}


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("folder", type=Path)
    parser.add_argument("--raw", type=Path, help="a folder that already holds the downloaded files")
    args = parser.parse_args()
    args.folder.mkdir(parents=True, exist_ok=True)
    for name, path in FILES.items():
        target = args.folder / name
        if target.exists():
            continue
        if args.raw:
            shutil.copy(args.raw / path, target)
            continue
        with httpx.stream("GET", f"https://huggingface.co/{NAME}/resolve/{REVISION}/{path}",
                          follow_redirects=True, timeout=120) as answer, target.open("wb") as f:
            answer.raise_for_status()
            for piece in answer.iter_bytes():
                f.write(piece)
    import onnx
    from onnxruntime.quantization import QuantType, quantize_dynamic
    from onnxruntime.transformers.float16 import convert_float_to_float16
    full = args.folder / "model.onnx"
    half = convert_float_to_float16(onnx.load(full), keep_io_types=True)
    onnx.save(half, args.folder / "model_fp16.onnx")
    quantize_dynamic(full, args.folder / "model_int8.onnx", weight_type=QuantType.QInt8)
    labels = json.loads((args.folder / "config.json").read_text())["id2label"]
    (args.folder / "about.json").write_text(json.dumps({
        "name": NAME.split("/")[1], "source": f"https://huggingface.co/{NAME}", "revision": REVISION,
        "licence": "Apache-2.0", "labels": [labels[str(n)] for n in range(3)],
        "files": {"model.onnx": "fp32", "model_fp16.onnx": "fp16", "model_int8.onnx": "int8"},
        "sha256": {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in args.folder.glob("*.onnx")}},
        indent=1))


if __name__ == "__main__":
    main()
