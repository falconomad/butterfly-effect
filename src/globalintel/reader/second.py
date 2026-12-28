"""The second opinion: how sure can we be of what the rules read?

A small linear model looks at the words and word pairs of the headline, without any grammar, and
says which kind of event they fit. A second small model joins that with signs from the reading
itself (how clearly one event stands out, how it is built into the sentence) to one number from
0 to 1.

It does not overrule the rules. We tried that: on headlines that neither had seen it changed about
as many right readings as wrong ones (docs/reader.md). All weights come from study/reader/train.py and
are in data/reader/second.npz. Reading them needs numpy only.
"""

from __future__ import annotations

import itertools
import math
from dataclasses import replace
from pathlib import Path
from typing import TYPE_CHECKING

import numpy as np

from .frame import KINDS, Frame

if TYPE_CHECKING:
    from .parse import Draft

KIND_LIST = list(KINDS)
REAL = ("happened", "ongoing", "ended", "decided")
SIGNS = (
    "always",
    "fit of the words",
    "best fit of the words",
    "weight in the sentence",
    "lead over the next kind",
    "nothing found",
    "not real",
    "countries named",
    "length",
    "opinion or question",
    "in a side clause",
    "main event is a verb",
    "politics or other",
)


def words_of(draft: Draft) -> list[str]:
    """The words of the headline. Names become their type, so no country is learned by heart."""
    s = draft.sentence
    out: list[str] = []
    for i, forms in enumerate(s.forms):
        name = s.name_at[i]
        if name is not None:
            if name.start == i:
                out.append("<" + name.type + ">")
        elif s.low[i][0] in "0123456789$€£¥₹":
            out.append("<n>")
        else:
            out.append(forms[min(1, len(forms) - 1)])
    return out


def features(draft: Draft) -> list[str]:
    words = ["^", *words_of(draft), "$"]
    pairs = [f"{a} {b}" for a, b in itertools.pairwise(words)]
    return list(dict.fromkeys(words[1:-1] + pairs))


def signs(draft: Draft, frame: Frame, fit: np.ndarray) -> np.ndarray:
    """What speaks for and against one frame, in the order of SIGNS."""
    s = draft.sentence
    m = next(
        (m for m in draft.mentions if " ".join(s.words[m.start : m.end]) == frame.trigger), None
    )
    others = [o.points for o in draft.mentions if o is not m and m and o.sense.kind != m.sense.kind]
    points = m.points if m else 0.0
    lead = points - max(others, default=0.0) if m else 0.0
    named = {c for x in s.names for c in x.codes}
    k = KIND_LIST.index(frame.kind)
    return np.array(
        [
            1.0,
            fit[k],
            float(fit.argmax() == k),
            min(1.0, max(0.0, points / 10)),
            min(1.0, max(-1.0, lead / 6)),
            float(m is None),
            float(frame.state not in REAL),
            min(3, len(named)) / 3,
            min(1.0, len(s.words) / 20),
            float(s.opinion or s.musing or s.question),
            float(bool(m) and draft.clauses[m.clause].role not in ("main", "next")),
            float(bool(m) and m.verb),
            float(frame.kind in ("politics", "other")),
        ]
    )


class Second:
    def __init__(self, data: dict[str, np.ndarray]) -> None:
        self.index = {w: i for i, w in enumerate(data["words"].tolist())}
        self.weights = data["weights"].astype(np.float32)
        self.bias, self.sure = data["bias"], data["sure"]

    @classmethod
    def load(cls, path: Path) -> Second | None:
        if not path.exists():
            return None
        with np.load(path) as data:
            return cls({k: data[k] for k in data.files})

    def fit(self, draft: Draft) -> np.ndarray:
        """How well the words fit each kind. The numbers add up to 1."""
        found = [self.index[f] for f in features(draft) if f in self.index]
        score = self.bias
        if found:  # every headline counts the same, however long it is
            score = score + self.weights[found].sum(axis=0) / math.sqrt(len(found))
        top = np.exp(score - score.max())
        return top / top.sum()

    def judge(self, draft: Draft) -> list[Frame]:
        """The same frames with their confidence."""
        if not draft.sentence.words:
            return draft.frames
        fit = self.fit(draft)
        out = []
        for frame in draft.frames:
            z = float(self.sure @ signs(draft, frame, fit))
            out.append(replace(frame, confidence=round(1 / (1 + math.exp(-z)), 3)))
        return out
