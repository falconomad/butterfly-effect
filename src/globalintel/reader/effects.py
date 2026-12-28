"""Does a headline really tell of this effect on this country? The answer is a number from 0 to 1.

The rules of parse.py find who did what to whom. Their most common fault is a word that is only
mentioned in passing: "Goldfish found in Hurricane pond" is no disaster. So for each country that a
headline names and each effect that one of its words can carry, a small linear model weighs the
signs: what the rules read, how the word sits in the sentence, and the other words. It learned them
from labelled headlines (study/reader/train_effects.py). The weights are in data/reader/effects.npz.
"""

from __future__ import annotations

import itertools
import math
from pathlib import Path
from typing import TYPE_CHECKING

import numpy as np

from .frame import Frame
from .second import words_of

if TYPE_CHECKING:
    from .parse import Draft

TABLE = Path(__file__).resolve().parents[3] / "data" / "reader" / "effects.npz"
TABLE_MEANING = TABLE.with_name("effects_meaning.npz")    # the weights where meaning.py has a say
FITS = 3.0    # about the spread of the answers of meaning.py, so that they weigh like other signs
TRADE = frozenset({"sanction", "tariff", "export_control", "trade_limit"})
CARRIES = {  # effect: the kinds of events that can have it
    "force": frozenset({"attack", "clash", "unrest", "route_closed", "cyber"}),
    "disaster": frozenset({"disaster"}),
    "truce": frozenset({"truce"}),
    "trade_bad": TRADE,
    "trade_good": TRADE | {"trade_deal"},
}
NOW = frozenset({"happened", "ongoing"})
SETTLED = NOW | {"decided"}
Effect = tuple[str, str]  # (country, one of CARRIES)


def effects(kind: str, state: str, actor, target, place) -> set[Effect]:
    """What an event means for countries. The US is left out: all our companies work there."""
    sides, where = {*actor, *target}, set(place) or set(target)
    out: set[Effect] = set()
    if state in NOW:
        out |= {(c, name) for c in where for name in ("force", "disaster") if kind in CARRIES[name]}
    if kind == "truce" and state in SETTLED:
        out |= {(c, "truce") for c in (set(place) or sides)}
    if "US" in sides:
        if kind in TRADE and state in SETTLED:
            out |= {(c, "trade_bad") for c in sides}
        if (kind in TRADE and state == "ended") or (kind == "trade_deal" and state in SETTLED):
            out |= {(c, "trade_good") for c in sides}
    return {(c, name) for c, name in out if c != "US"}


def of_frame(frame: Frame) -> set[Effect]:
    return effects(frame.kind, frame.state, frame.actor, frame.target, frame.place)


def candidates(draft: Draft, frames: list[Frame]) -> list[Effect]:
    """Every country of the headline with every effect that some word in it can carry."""
    s = draft.sentence
    named = [c for name in s.names for c in name.codes] + list(s.context)
    named += [c for f in frames for c in (*f.actor, *f.target, *f.place)]
    kinds = {m.sense.kind for m in draft.mentions} | {f.kind for f in frames}
    open_ = [name for name, carriers in CARRIES.items() if kinds & carriers]
    return [(c, name) for c in dict.fromkeys(named) if c != "US" for name in open_]


def signs(draft: Draft, frames: list[Frame], country: str, effect: str,
          fits: float | None = None) -> dict[str, float]:
    s, out = draft.sentence, {f"class={effect}": 1.0, "length": len(draft.sentence.words) / 20}
    for n, f in enumerate(frames):
        p = "first " if n == 0 else "later "
        if (country, effect) in of_frame(f):
            out[p + "says so"] = 1.0
            out[p + "sure"] = f.confidence
            out[f"{p}kind={f.kind}"] = 1.0
            out[f"{p}act={f.kind} {f.state}"] = 0.7
            out["trigger=" + f.trigger.lower()] = 0.8
        if f.kind in CARRIES[effect]:
            out[p + "same kind"] = 1.0
            out[f"{p}state={f.state}"] = 1.0
            for role in ("actor", "target", "place"):
                if country in getattr(f, role):
                    out[f"{p}role={role}"] = 1.0
                    out[f"{p}role={role} {f.kind}"] = 0.5
        else:
            out[f"{p}other kind={f.kind}"] = 1.0
    words = ["^", *words_of(draft), "$"]
    bag = dict.fromkeys(words[1:-1] + [f"{a} {b}" for a, b in itertools.pairwise(words)])
    for word in bag:  # every headline counts the same, however long it is
        out[f"w={word}"] = out[f"{effect} w={word}"] = 1.2 / math.sqrt(len(bag))
    for mark in ("opinion", "musing", "question"):
        if getattr(s, mark):
            out[mark] = 1.0
    out[f"countries={min(4, len({c for x in s.names for c in x.codes}))}"] = 1.0
    m = next((m for m in draft.mentions if m.sense.kind in CARRIES[effect]), None)
    if m:
        rest = [q.points for q in draft.mentions if q.sense.kind not in CARRIES[effect]]
        out |= {"points": min(1.5, m.points / 8), "verb": float(m.verb),
                "lead": max(-8.0, m.points - max(rest, default=0.0)) / 8,
                f"clause={draft.clauses[m.clause].role}": 1.0, f"state={m.state}": 1.0,
                f"dep={s.deps[m.start]}": 0.7, f"path={m.path}": 0.7}
        out |= {f"chain={step}": 1.0 for step in m.chain}
        if at := next((x for x in s.names if country in x.codes), None):
            out |= {"side=before" if at.start < m.start else "side=after": 1.0,
                    "near": 1 / (1 + abs(at.start - m.start)), f"name={at.type}": 1.0}
    if fits is not None:
        out |= {"fits": fits / FITS, f"{effect} fits": fits / FITS, "fits well": max(0.0, fits / FITS)}
    return out


class Effects:
    def __init__(self, names: list[str], weights: np.ndarray, bias: float) -> None:
        self.weights = dict(zip(names, weights.astype(float).tolist(), strict=True))
        self.bias = float(bias)

    @classmethod
    def load(cls, path: Path = TABLE) -> Effects:
        with np.load(path) as data:
            return cls(data["names"].tolist(), data["weights"], data["bias"])

    def judge(self, draft: Draft, frames: list[Frame],
              fits: dict[Effect, float] | None = None) -> dict[Effect, float]:
        """fits: the answers of meaning.py, only with the weights of TABLE_MEANING."""
        out = {}
        for country, effect in candidates(draft, frames):
            z = self.bias + sum(self.weights.get(name, 0.0) * value for name, value in
                                signs(draft, frames, country, effect,
                                      fits and fits[country, effect]).items())
            out[country, effect] = 1 / (1 + math.exp(-z))
        return out
