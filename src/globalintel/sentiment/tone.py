"""The tone of a sentence about business: negative, neutral or positive. A small open model says it.

permissive-models/multilingual-financial-sentiment-small, Apache-2.0, made from mmBERT-small. It runs
on this machine and calls no service. It hears a tone and nothing else: not what happened, not
which company is meant, and not what a share will do. mentions.py decides whose tone it is.
Made ready by study/sentiment/prepare_model.py. Folder: KAIBO_INTEL_TONE.
"""

from __future__ import annotations

import json
import os
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path

import numpy as np

FOLDER = Path(os.environ.get("KAIBO_INTEL_TONE", "/home/user/kgi-data/models/tone"))
LABELS = ("negative", "neutral", "positive")
MOST_WORDS, AT_ONCE = 96, 32


@dataclass(frozen=True)
class Tone:
    negative: float
    neutral: float
    positive: float

    @property
    def label(self) -> str:
        return max(LABELS, key=lambda name: getattr(self, name))

    @property
    def score(self) -> float:
        """From -1 to 1: the chance of positive less the chance of negative."""
        return self.positive - self.negative

    @property
    def sure(self) -> float:
        return max(self.negative, self.neutral, self.positive)


class ToneModel:
    """Loaded once and used for all headlines. Two of them would need twice the memory."""

    def __init__(self, folder: Path = FOLDER, file: str = "model.onnx", threads: int | None = None) -> None:
        import onnxruntime
        from tokenizers import Tokenizer
        about = json.loads((folder / "about.json").read_text(encoding="utf-8"))
        self.version = f"{about['name']}@{about['revision'][:8]}/{about['files'][file]}"
        self.words = Tokenizer.from_file(str(folder / "tokenizer.json"))
        self.words.no_padding()
        self.words.enable_truncation(MOST_WORDS)
        options = onnxruntime.SessionOptions()
        if threads:
            options.intra_op_num_threads = threads
        options.enable_cpu_mem_arena = False    # gives memory back between batches of unlike length
        wanted = os.environ.get("KAIBO_INTEL_TONE_PROVIDER", "CPUExecutionProvider")
        found = [p for p in (wanted, "CPUExecutionProvider") if p in onnxruntime.get_available_providers()]
        self.model = onnxruntime.InferenceSession(str(folder / file), options, providers=list(dict.fromkeys(found)))
        self.order = [about["labels"].index(name) for name in LABELS]
        self.asks = {i.name for i in self.model.get_inputs()}

    @staticmethod
    def ready(folder: Path = FOLDER) -> bool:
        return all((folder / name).exists() for name in ("model.onnx", "tokenizer.json", "about.json"))

    def read(self, texts: list[str], at_once: int = AT_ONCE) -> list[Tone]:
        out: list[Tone | None] = [None] * len(texts)
        for place, tone in self.stream(texts, at_once):
            out[place] = tone
        return out    # type: ignore[return-value]

    def stream(self, texts: list[str], at_once: int = AT_ONCE) -> Iterator[tuple[int, Tone]]:
        """(place in texts, tone), batch by batch. Texts of like length go together."""
        rows = [e.ids for e in self.words.encode_batch(texts)]
        order = sorted(range(len(rows)), key=lambda n: (len(rows[n]), n))
        for start in range(0, len(order), at_once):
            part = order[start:start + at_once]
            ids = np.zeros((len(part), len(rows[part[-1]])), np.int64)
            mask = np.zeros_like(ids)
            for line, n in enumerate(part):
                ids[line, :len(rows[n])] = rows[n]
                mask[line, :len(rows[n])] = 1
            given = {"input_ids": ids, "attention_mask": mask}
            raw = self.model.run(None, {k: v for k, v in given.items() if k in self.asks})[0]
            raw = raw.astype(np.float64)
            if not np.isfinite(raw).all():
                raise ValueError("The tone model gave a value that is no number.")
            odds = np.exp(raw - raw.max(axis=1, keepdims=True))
            odds /= odds.sum(axis=1, keepdims=True)
            for n, row in zip(part, odds[:, self.order].tolist(), strict=True):
                yield n, Tone(*(round(v, 5) for v in row))
