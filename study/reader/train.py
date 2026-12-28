"""Fits the second opinion (data/reader/second.npz) and says honestly how good it is.

    uv run python study/reader/train.py --titles T.jsonl --labels L.jsonl --db DATA/live/engine.db

Two sources: the labelled headlines, and many unlabelled ones from our own collection whose kind the
rules read clearly and whose category in the event module agrees. The second source only teaches
which words go together. Scores are cross-validated: headlines on the same story are kept in the same
part, so no headline is judged by a model that saw it or its twin.
"""

from __future__ import annotations

import argparse
import json
import sqlite3
import sys
from pathlib import Path

import numpy as np
from evaluate import act_right, load, scores
from scipy.optimize import minimize
from scipy.sparse import csr_matrix
from sklearn.linear_model import LogisticRegression

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))
from globalintel.reader.parse import Reader  # noqa: E402
from globalintel.reader.second import (  # noqa: E402
    KIND_LIST,
    STATE_LIST,
    Second,
    evidence,
    kind_features,
    pick_state,
    soft,
    state_evidence,
    state_features,
    sure_features,
)
from globalintel.reader.words import base_forms  # noqa: E402

# Which kinds fit the category that the event module gave by its own rules.
FITS = {
    "conflict": {"attack", "clash", "threat", "military_move", "truce"},
    "infrastructure_attack": {"attack", "cyber"}, "shipping": {"attack", "route_closed", "accident"},
    "sanctions": {"sanction"}, "tariff": {"tariff", "trade_limit"}, "trade_agreement": {"trade_deal"},
    "export_control": {"export_control"}, "central_bank": {"central_bank"},
    "macro_data": {"other"}, "corporate": {"other"}, "resource_disruption": {"supply", "price"},
    "disaster": {"disaster", "outbreak", "accident"}, "election": {"politics"},
    "politics": {"politics", "unrest"}, "diplomacy": {"diplomacy", "truce"},
    "economic_policy": {"policy", "price", "aid"}, "regulation": {"policy", "trade_limit"},
}
FOLDS, EACH = 5, 350
STRENGTH = 0.7


def silver(reader: Reader, db: Path, skip: set[str]) -> list:
    con = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
    rows = [(t, c) for t, c in con.execute(
        "select title, json_extract(payload,'$.category') from document where source='gdelt'"
        " and json_extract(payload,'$.language')='en' order by fingerprint") if t not in skip]
    out, count = [], dict.fromkeys(KIND_LIST, 0)
    for n in range(0, min(len(rows), 14_000), 2000):
        part = rows[n:n + 2000]
        for (_, category), draft in zip(part, reader.drafts([t for t, _ in part]), strict=True):
            kind = draft.frames[0].kind
            clear = kind == "other" or (draft.mentions and draft.mentions[0].points >= 7)
            if clear and kind in FITS.get(category, ()) and count[kind] < EACH:
                count[kind] += 1
                out.append((draft, kind))
    print("unlabelled headlines used:", {k: v for k, v in count.items() if v})
    return out


def stories(titles: list[str]) -> np.ndarray:
    """A number for each story: headlines that share half of their words are one story."""
    bags = [{b for w in t.lower().split() if len(w) > 3 for b in base_forms(w.strip(".,:'\"?"))[-1:]}
            for t in titles]
    group = list(range(len(titles)))
    for i, a in enumerate(bags):
        for j in range(i):
            if len(a & bags[j]) >= 0.4 * max(1, min(len(a), len(bags[j]))):
                old, new = group[i], group[j]
                group = [new if g == old else g for g in group]
    return np.array(group)


def matrix(rows: list[list[str]], index: dict[str, int]) -> csr_matrix:
    where, column, value = [], [], []
    for r, features in enumerate(rows):
        known = [index[f] for f in features if f in index]
        for c in known:
            where.append(r)
            column.append(c)
            value.append(1 / np.sqrt(len(known)))
    return csr_matrix((value, (where, column)), shape=(len(rows), len(index)))


def vocabulary(rows: list[list[str]], least: int) -> dict[str, int]:
    count: dict[str, int] = {}
    for features in rows:
        for f in features:
            count[f] = count.get(f, 0) + 1
    return {f: i for i, f in enumerate(sorted(f for f, n in count.items() if n >= least))}


def linear(rows, labels, weights, names, least, strength) -> tuple[dict, np.ndarray, np.ndarray]:
    index = vocabulary(rows, least)
    model = LogisticRegression(C=strength, max_iter=300)
    model.fit(matrix(rows, index), labels, sample_weight=weights)
    full = np.zeros((len(index), len(names)))
    bias = np.full(len(names), -6.0)
    for n, label in enumerate(model.classes_):
        full[:, names.index(label)] = model.coef_[n]
        bias[names.index(label)] = model.intercept_[n]
    return index, full, bias


def fit(gold: list, cheap: list, inner: int = 4, seed: int = 0) -> Second:
    """gold: [(draft, label, story)], cheap: [(draft, kind)]."""
    def kind_model(train):
        rows = [kind_features(d) for d, _, _ in train] + [kind_features(d) for d, _ in cheap]
        labels = [g["kind"] for _, g, _ in train] + [k for _, k in cheap]
        weights = [3.0] * len(train) + [0.3] * len(cheap)
        return linear(rows, labels, weights, KIND_LIST, 3, 8.0)

    def second(kind_part, mix, state_part=None, sure=None, state_mix=None) -> Second:
        index, full, bias = kind_part
        s_index, s_full, s_bias = state_part or ({}, np.zeros((0, len(STATE_LIST))),
                                                 np.zeros(len(STATE_LIST)))
        return Second({"kind_words": np.array(list(index)), "kind_weights": full, "kind_bias": bias,
                       "state_words": np.array(list(s_index)) if s_index else np.array([], str),
                       "state_mix": np.array([1.0, 0, 0]) if state_mix is None else state_mix,
                       "state_weights": s_full, "state_bias": s_bias, "mix": mix,
                       "sure": np.zeros(6) if sure is None else sure})

    # The mix is fitted on headlines that the word model did not see, or it would trust it too much.
    groups = np.array([g for _, _, g in gold])
    part = groups % inner
    rows, right = [], []
    held_kind: dict[int, tuple] = {}
    for k in range(inner):
        train = [x for x, p in zip(gold, part, strict=True) if p != k]
        model = second(kind_model(train), np.zeros(8))
        held_kind[k] = model
        for (d, g, _), p in zip(gold, part, strict=True):
            if p == k:
                raw = model.score(kind_features(d), model.kind_index, model.kind_weights,
                                  model.kind_bias)
                rows.append(evidence(d, np.log(soft(raw) + 1e-4)))
                right.append(KIND_LIST.index(g["kind"]))
    stack, right = np.stack(rows), np.array(right)

    def mixed(stack, right, start):
        def loss(w):
            z = stack @ w
            z -= z.max(axis=1, keepdims=True)
            logs = z - np.log(np.exp(z).sum(axis=1, keepdims=True))
            return -logs[np.arange(len(right)), right].mean() + 0.003 * (w ** 2).sum()
        return minimize(loss, np.array(start), method="L-BFGS-B").x

    mix = mixed(stack, right, [0.5, 1, 2, 1, 1, 1, 1, 0.0])

    def state_model(train):
        rows = [state_features(d, g["kind"]) for d, g, _ in train]
        return linear(rows, [g["state"] for _, g, _ in train], None, STATE_LIST, 2, STRENGTH)

    rows, right = [], []
    held_state = {}
    for k in range(inner):
        held_state[k] = state_model([x for x, p in zip(gold, part, strict=True) if p != k])
        model = second((held_kind[k].kind_index, held_kind[k].kind_weights, held_kind[k].kind_bias),
                       mix, held_state[k])
        for (d, g, _), p in zip(gold, part, strict=True):
            if p == k:
                words = soft(model.score(state_features(d, g["kind"]), model.state_index,
                                         model.state_weights, model.state_bias))
                rows.append(state_evidence(d, np.log(words + 1e-3)))
                right.append(STATE_LIST.index(g["state"]))
    state_mix = mixed(np.stack(rows), np.array(right), [0.5, 1, 1])

    # How sure: is the reading right (act)? Again judged only on headlines not seen.
    reader = fit.reader
    xs, ys = [], []
    for k in range(inner):
        base = held_kind[k]
        trial = second((base.kind_index, base.kind_weights, base.kind_bias), mix, held_state[k],
                       state_mix=state_mix)
        held = [x for x, p in zip(gold, part, strict=True) if p == k]
        for (d, g, _), found in zip(held, trial.settle(reader, [x[0] for x in held]), strict=True):
            kinds = trial.kinds(d)
            kind = KIND_LIST[int(kinds.argmax())]
            states = trial.states(d, kind)
            xs.append(sure_features(d, kinds, states, kind, pick_state(states)))
            ys.append(act_right(found[0], g))
    sure = LogisticRegression(C=1.0, fit_intercept=False).fit(np.array(xs), ys).coef_[0]
    return second(kind_model(gold), mix, state_model(gold), sure, state_mix)


def main() -> None:
    ask = argparse.ArgumentParser(description=__doc__)
    ask.add_argument("--titles", type=Path, required=True)
    ask.add_argument("--labels", type=Path, required=True)
    ask.add_argument("--db", type=Path, required=True)
    ask.add_argument("--save", action="store_true")
    args = ask.parse_args()
    data = load(args.titles, args.labels)
    titles = [t for t, _ in data]
    reader = fit.reader = Reader(second=False)
    drafts = list(reader.drafts(titles))
    cheap = silver(reader, args.db, set(titles))
    groups = stories(titles)
    order = {g: n for n, g in enumerate(np.random.default_rng(0).permutation(np.unique(groups)))}
    gold = [(d, g, order[s]) for d, (_, g), s in zip(drafts, data, groups, strict=True)]
    print(len(gold), "labelled,", len(order), "stories")
    found: list = [None] * len(gold)
    for k in range(FOLDS):
        model = fit([x for x in gold if x[2] % FOLDS != k], cheap)
        held = [n for n, x in enumerate(gold) if x[2] % FOLDS == k]
        for n, frames in zip(held, model.settle(reader, [gold[n][0] for n in held]), strict=True):
            found[n] = frames
    labels = [g for _, g in data]
    plain, both = scores([d.frames for d in drafts], labels), scores(found, labels)
    print(f"{'':22}{'rules':>8}{'both, cross-validated':>24}")
    for name in plain:
        print(f"{name:22}{plain[name]:8.3f}{both[name]:24.3f}")
    sure = np.array([f[0].confidence for f in found])
    right = np.array([act_right(f[0], g) for f, g in zip(found, labels, strict=True)])
    for low, high in ((0, 0.5), (0.5, 0.7), (0.7, 0.85), (0.85, 1)):
        inside = (sure >= low) & (sure < high)
        if inside.any():
            print(f"confidence {low}-{high}: {inside.sum()} headlines, {right[inside].mean():.2f} right")
    if args.save:
        model = fit(gold, cheap)
        keep = np.abs(model.kind_weights).max(axis=1) > 0.15
        words = np.array(list(model.kind_index))[keep]
        np.savez_compressed(
            ROOT / "data" / "reader" / "second.npz", kind_words=words,
            kind_weights=model.kind_weights[keep].astype(np.float16), kind_bias=model.kind_bias,
            state_words=np.array(list(model.state_index)),
            state_weights=model.state_weights.astype(np.float16), state_bias=model.state_bias,
            mix=model.mix, sure=model.sure, state_mix=model.state_mix)
        print("saved. Mix:", json.dumps([round(float(x), 2) for x in model.mix]))


if __name__ == "__main__":
    main()
