"""The second opinion: small linear models that check what the rules read.

Two word models (one for the kind, one for the state) look at words, word pairs and at what the rules
found. A handful of further weights decides how much each side counts. All weights were fitted by
study/reader/train.py and are in data/reader/second.npz. Reading them needs numpy only.
"""

from __future__ import annotations

import math
from collections.abc import Iterable
from pathlib import Path
from typing import TYPE_CHECKING

import numpy as np

from .frame import KINDS, STATES, Frame

if TYPE_CHECKING:
    from .parse import Draft, Reader

KIND_LIST, STATE_LIST = list(KINDS), list(STATES)
REAL = ("happened", "ongoing", "ended", "decided")
TOP = 4  # so many mentions of the rules are looked at


def words_of(draft: Draft) -> list[str]:
    """The words of the headline. Names become their type, so that no country is learned by heart."""
    s = draft.sentence
    out: list[str] = []
    for i, forms in enumerate(s.forms):
        name = s.name_at[i]
        if name is not None:
            if name.start == i:
                out.append("<" + name.type + ">")
        elif s.low[i][0].isdigit() or s.low[i][0] in "$€£¥₹":
            out.append("<n>")
        else:
            out.append(shortest(forms))
    return out


def shortest(forms: tuple[str, ...]) -> str:
    return forms[0] if len(forms) == 1 else forms[1]


def kind_features(draft: Draft) -> list[str]:
    words = ["^", *words_of(draft), "$"]
    out = [f"w={w}" for w in words[1:-1]] + [f"{a}_{b}" for a, b in zip(words, words[1:], strict=False)]
    return list(dict.fromkeys(out))


def state_features(draft: Draft, kind: str) -> list[str]:
    s, first = draft.sentence, draft.frames[0]
    main = next((m for m in draft.mentions if m.sense.kind == first.kind), None)
    out = ["bias", f"rule={first.state}", f"kind={kind}", f"rule={first.state}/kind={kind}",
           f"same={first.kind == kind}/{first.state}"]
    if main is not None:
        out += [f"path={main.path}", f"role={draft.clauses[main.clause].role}",
                f"tag={s.fine[main.start]}", f"trigger={shortest(s.forms[main.end - 1])}"]
        out += [f"op={e}" for e in main.chain]
    for flag in ("opinion", "musing", "question"):
        if getattr(s, flag):
            out.append(flag)
    out += [f"w={w}" for w in words_of(draft)]
    out.append(f"verb={'V' in s.tags}")
    return list(dict.fromkeys(out))


def evidence(draft: Draft, words: np.ndarray) -> np.ndarray:
    """One row for each kind: what the rules and the word model say for it."""
    out = np.zeros((len(KIND_LIST), len(EVIDENCE)))
    out[:, 0] = words
    seen: set[str] = set()
    ranked = [f for f in draft.frames]
    best = draft.mentions[0].points if draft.mentions else 0.0
    if not draft.mentions:
        out[KIND_LIST.index("other"), 1] = 1
    for n, m in enumerate(draft.mentions[:TOP]):
        kind = ranked[0].kind if n == 0 else m.sense.kind
        if kind in seen:
            continue
        seen.add(kind)
        k = KIND_LIST.index(kind)
        if n == 0:
            out[k, 2] = 1
            out[k, 3] = min(1.0, max(0.0, m.points) / 10)
            others = [o.points for o in draft.mentions[1:] if o.sense.kind != kind]
            out[k, 4] = min(1.0, max(0.0, best - max(others, default=0.0)) / 6)
        else:
            out[k, 5] = min(1.0, max(0.0, m.points) / 10)
            out[k, 6] = max(0.0, 1 - (best - m.points) / 4)
    out[KIND_LIST.index("other"), 7] = 1
    return out


def state_evidence(draft: Draft, words: np.ndarray) -> np.ndarray:
    """One row for each state: the word model, the rules, and the rules on real or not real."""
    rule = draft.frames[0].state
    out = np.zeros((len(STATE_LIST), 3))
    out[:, 0] = words
    out[STATE_LIST.index(rule), 1] = 1
    out[:, 2] = [float((s in REAL) == (rule in REAL)) for s in STATE_LIST]
    return out


EVIDENCE = ("words", "nothing found", "first", "first, its points", "first, its lead",
            "later, its points", "later, how close", "other")


def soft(scores: np.ndarray) -> np.ndarray:
    top = np.exp(scores - scores.max())
    return top / top.sum()


class Second:
    def __init__(self, data: dict[str, np.ndarray]) -> None:
        self.kind_index = {w: i for i, w in enumerate(data["kind_words"].tolist())}
        self.state_index = {w: i for i, w in enumerate(data["state_words"].tolist())}
        self.kind_weights = data["kind_weights"].astype(np.float32)
        self.state_weights = data["state_weights"].astype(np.float32)
        self.kind_bias, self.state_bias = data["kind_bias"], data["state_bias"]
        self.mix = data["mix"]
        self.state_mix = data["state_mix"]
        self.sure = data["sure"]

    @classmethod
    def load(cls, path: Path) -> Second | None:
        if not path.exists():
            return None
        with np.load(path) as data:
            return cls({k: data[k] for k in data.files})

    def score(self, features: Iterable[str], index: dict[str, int], weights: np.ndarray,
              bias: np.ndarray) -> np.ndarray:
        rows = [index[f] for f in features if f in index]
        # As in training: every headline counts the same, however long it is.
        scale = 1 / math.sqrt(max(1, len(rows)))
        return bias + weights[rows].sum(axis=0) * scale if rows else bias

    def kinds(self, draft: Draft) -> np.ndarray:
        raw = self.score(kind_features(draft), self.kind_index, self.kind_weights, self.kind_bias)
        logs = np.log(soft(raw) + 1e-4)
        return soft(evidence(draft, logs) @ self.mix)

    def states(self, draft: Draft, kind: str) -> np.ndarray:
        words = soft(self.score(state_features(draft, kind), self.state_index, self.state_weights,
                                self.state_bias))
        return soft(state_evidence(draft, np.log(words + 1e-3)) @ self.state_mix)

    def settle(self, reader: Reader, drafts: list[Draft]) -> list[list[Frame]]:
        out = []
        for draft in drafts:
            if not draft.sentence.words:
                out.append(draft.frames)
                continue
            first = draft.frames[0]
            kinds = self.kinds(draft)
            kind = KIND_LIST[int(kinds.argmax())]
            states = self.states(draft, kind)
            state = pick_state(states)
            sure = self.sureness(draft, kinds, states, kind, state)
            if kind == first.kind and state == first.state:
                main = first
            else:
                main = reader.remake(draft, kind, state, 0.0)
            main = with_confidence(main, sure)
            rest = [with_confidence(f, float(kinds[KIND_LIST.index(f.kind)]) * 0.8)
                    for f in draft.frames if f.kind != kind]
            out.append([main, *rest])
        return out

    def sureness(self, draft: Draft, kinds: np.ndarray, states: np.ndarray, kind: str,
                 state: str) -> float:
        z = float(np.dot(self.sure, sure_features(draft, kinds, states, kind, state)))
        return 1 / (1 + math.exp(-z))


def pick_state(states: np.ndarray) -> str:
    """First real or not real, by all the weight on each side, then the likeliest on that side."""
    real = np.array([s in REAL for s in STATE_LIST])
    side = real if states[real].sum() >= 0.5 else ~real
    return STATE_LIST[int(np.where(side, states, -1).argmax())]


def sure_features(draft: Draft, kinds: np.ndarray, states: np.ndarray, kind: str,
                  state: str) -> np.ndarray:
    first = draft.frames[0]
    real = float(sum(states[STATE_LIST.index(s)] for s in REAL))
    named = min(3, len({c for x in draft.sentence.names for c in x.codes}))
    return np.array([1.0, float(kinds.max()), max(real, 1 - real), float(kind == first.kind),
                     float((state in REAL) == (first.state in REAL)), named / 3])


def with_confidence(frame: Frame, value: float) -> Frame:
    from dataclasses import replace
    return replace(frame, confidence=round(min(0.99, max(0.01, value)), 3))
