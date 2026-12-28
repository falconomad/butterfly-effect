"""Makes the model of meaning (docs/reader.md) small and ready for the engine: ONNX with 8-bit
word tables. The rest stays exact: with 8 bits there too its answers were useless.

    uv run --with torch --with transformers --with onnx --with onnxscript --with onnxruntime \
        python study/reader/export_meaning.py OUT

It loads MoritzLaurer/deberta-v3-base-zeroshot-v2.0-c (MIT licence) at one fixed version. Needed once.
"""

import shutil
import sys
import tempfile
from pathlib import Path

import torch
from huggingface_hub import snapshot_download
from onnxruntime.quantization import QuantType, quantize_dynamic
from transformers import AutoModelForSequenceClassification

NAME = "MoritzLaurer/deberta-v3-base-zeroshot-v2.0-c"
VERSION = "bddf8c5411c34ac3565e16e04384fd68b2618dda"


class Fits(torch.nn.Module):
    """Two rows of numbers in, one out: how well the statement follows from the headline."""

    def __init__(self, model: torch.nn.Module) -> None:
        super().__init__()
        self.model = model

    def forward(self, input_ids: torch.Tensor, attention_mask: torch.Tensor) -> torch.Tensor:
        out = self.model(input_ids=input_ids, attention_mask=attention_mask).logits
        return out[:, 0] - out[:, 1]


def main() -> None:
    out = Path(sys.argv[1])
    out.mkdir(parents=True, exist_ok=True)
    source = Path(snapshot_download(NAME, revision=VERSION, allow_patterns=["*.json", "*.safetensors"]))
    model = AutoModelForSequenceClassification.from_pretrained(
        source, dtype=torch.float32, attn_implementation="eager").eval()
    if model.config.id2label != {0: "entailment", 1: "not_entailment"}:
        raise SystemExit(f"unknown answers of the model: {model.config.id2label}")
    ids = torch.randint(5, 9000, (3, 17))
    with tempfile.TemporaryDirectory() as folder:
        full = Path(folder) / "full.onnx"
        axes = {0: "pairs", 1: "words"}
        torch.onnx.export(Fits(model), (ids, torch.ones_like(ids)), full, dynamo=False,
                          input_names=["input_ids", "attention_mask"], output_names=["fits"],
                          dynamic_axes={"input_ids": axes, "attention_mask": axes, "fits": {0: "pairs"}},
                          opset_version=17)
        quantize_dynamic(full, out / "model.onnx", weight_type=QuantType.QInt8,
                         op_types_to_quantize=["Gather"])
    shutil.copy(source / "tokenizer.json", out / "tokenizer.json")
    (out / "VERSION").write_text(f"{NAME} {VERSION}\n")


if __name__ == "__main__":
    main()
