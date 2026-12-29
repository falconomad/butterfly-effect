"""How well does a statement follow from a headline? A small open model answers, on this machine.

"There was an attack, fighting or violent unrest in Iran." follows from "Missiles rain on Isfahan",
though no word is the same. The model is DeBERTa v3 base, taught to compare two sentences by Moritz
Laurer (MIT licence). It writes no text and calls no service. Its answer is one more sign for the
second check (effects.py), never the decision. Without its file the engine works as before.
Made by study/reader/export_meaning.py. Folder: KAIBO_INTEL_MEANING.
"""

from __future__ import annotations

import os
from pathlib import Path

import numpy as np

FOLDER = Path(os.environ.get("KAIBO_INTEL_MEANING", "/home/user/kgi-data/models/meaning"))
SAYS = {
    "force": "There was an attack, fighting or violent unrest in {}.",
    "disaster": "A natural disaster hit {}.",
    "truce": "{} agreed to a ceasefire or a peace deal.",
    "trade_bad": "Sanctions, tariffs or trade restrictions between the United States and {} took effect.",
    "trade_good": "The United States and {} made trade easier or lifted sanctions.",
}
MOST_WORDS, AT_ONCE = 96, 16


def statement(country: str, effect: str) -> str:
    from ..events_auto import country_name
    return SAYS[effect].format(country_name(country))


class Meaning:
    def __init__(self, folder: Path = FOLDER) -> None:
        import onnxruntime
        from tokenizers import Tokenizer
        self.version = (folder / "VERSION").read_text(encoding="utf-8").strip()
        self.words = Tokenizer.from_file(str(folder / "tokenizer.json"))
        self.words.no_padding()
        self.words.enable_truncation(MOST_WORDS)
        self.model = onnxruntime.InferenceSession(str(folder / "model.onnx"),
                                                  providers=["CPUExecutionProvider"])

    @staticmethod
    def ready(folder: Path = FOLDER) -> bool:
        try:
            import onnxruntime  # noqa: F401
            import tokenizers  # noqa: F401
        except ImportError:
            return False
        return (folder / "model.onnx").exists() and (folder / "VERSION").exists()

    def fit(self, pairs: list[tuple[str, str]]) -> list[float]:
        """(headline, statement) -> above 0 it follows, below 0 it does not. About -8 to 8."""
        if not pairs:
            return []
        rows = [self.words.encode(*pair).ids for pair in pairs]
        order = sorted(range(len(rows)), key=lambda n: (len(rows[n]), n))
        out = [0.0] * len(rows)
        for start in range(0, len(order), AT_ONCE):
            part = order[start:start + AT_ONCE]
            ids = np.zeros((len(part), len(rows[part[-1]])), np.int64)
            mask = np.zeros_like(ids)
            for line, n in enumerate(part):
                ids[line, :len(rows[n])] = rows[n]
                mask[line, :len(rows[n])] = 1
            answers = self.model.run(None, {"input_ids": ids, "attention_mask": mask})[0]
            for n, answer in zip(part, answers.tolist(), strict=True):
                out[n] = answer
        return out
