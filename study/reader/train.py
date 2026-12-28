"""Fits the second opinion (data/reader/second.npz) and says honestly how good it is.

    uv run python study/reader/train.py --titles T.jsonl --labels L.jsonl --db DATA/live/engine.db

Two sources: the labelled headlines, and many unlabelled ones from our own collection whose kind the
rules read clearly and whose category in the event module agrees. The second source only teaches
which words go together. Scores are cross-validated: headlines on the same story are kept in the
same part, so no headline is judged by a model that saw it or its twin.
"""

from __future__ import annotations

import argparse
import sqlite3
import sys
from pathlib import Path

import numpy as np
from evaluate import act_right, load, scores
from scipy.sparse import csr_matrix
from sklearn.linear_model import LogisticRegression

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))
from globalintel.reader.parse import Reader
from globalintel.reader.second import KIND_LIST, SIGNS, Second, features, signs
from globalintel.reader.words import base_forms

# Which kinds fit the category that the event module gave by its own rules.
FITS = {
    "conflict": {"attack", "clash", "threat", "military_move", "truce"},
    "infrastructure_attack": {"attack", "cyber"},
    "shipping": {"attack", "route_closed", "accident"},
    "sanctions": {"sanction"},
    "tariff": {"tariff", "trade_limit"},
    "trade_agreement": {"trade_deal"},
    "export_control": {"export_control"},
    "central_bank": {"central_bank"},
    "macro_data": {"other"},
    "corporate": {"other"},
    "resource_disruption": {"supply", "price"},
    "disaster": {"disaster", "outbreak", "accident"},
    "election": {"politics"},
    "politics": {"politics", "unrest"},
    "diplomacy": {"diplomacy", "truce"},
    "economic_policy": {"policy", "price", "aid"},
    "regulation": {"policy", "trade_limit"},
}
FOLDS, EACH = 5, 350


def silver(reader: Reader, db: Path, skip: set[str]) -> list:
    con = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
    rows = [
        (t, c)
        for t, c in con.execute(
            "select title, json_extract(payload,'$.category') from document where source='gdelt'"
            " and json_extract(payload,'$.language')='en' order by fingerprint"
        )
        if t not in skip
    ]
    out, count = [], dict.fromkeys(KIND_LIST, 0)
    for n in range(0, min(len(rows), 14_000), 2000):
        part = rows[n : n + 2000]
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
    bags = [
        {b for w in t.lower().split() if len(w) > 3 for b in base_forms(w.strip(".,:'\"?"))[-1:]}
        for t in titles
    ]
    group = list(range(len(titles)))
    for i, a in enumerate(bags):
        for j in range(i):
            if len(a & bags[j]) >= 0.4 * max(1, min(len(a), len(bags[j]))):
                old, new = group[i], group[j]
                group = [new if g == old else g for g in group]
    return np.array(group)


def matrix(rows: list[list[str]], index: dict[str, int]) -> csr_matrix:
    where, column, value = [], [], []
    for r, found in enumerate(rows):
        known = [index[f] for f in found if f in index]
        for c in known:
            where.append(r)
            column.append(c)
            value.append(1 / np.sqrt(len(known)))
    return csr_matrix((value, (where, column)), shape=(len(rows), len(index)))


def vocabulary(rows: list[list[str]], least: int) -> dict[str, int]:
    count: dict[str, int] = {}
    for found in rows:
        for f in found:
            count[f] = count.get(f, 0) + 1
    return {f: i for i, f in enumerate(sorted(f for f, n in count.items() if n >= least))}


def word_model(gold: list, cheap: list) -> dict:
    """Which words go with which kind. A label counts as much as ten headlines read by the rules."""
    rows = [features(d) for d, _, _ in gold] + [features(d) for d, _ in cheap]
    kinds = [g["kind"] for _, g, _ in gold] + [k for _, k in cheap]
    index = vocabulary(rows, 3)
    model = LogisticRegression(C=8.0, max_iter=300)
    model.fit(matrix(rows, index), kinds, sample_weight=[3.0] * len(gold) + [0.3] * len(cheap))
    weights, bias = np.zeros((len(index), len(KIND_LIST))), np.full(len(KIND_LIST), -6.0)
    for n, kind in enumerate(model.classes_):
        weights[:, KIND_LIST.index(kind)], bias[KIND_LIST.index(kind)] = (
            model.coef_[n],
            model.intercept_[n],
        )
    return {"words": np.array(list(index)), "weights": weights, "bias": bias}


def fit(gold: list, cheap: list, parts: int = 4) -> Second:
    """gold: [(draft, label, story)], cheap: [(draft, kind)]. The sureness is fitted on headlines
    that the word model did not see, or it would trust it too much."""
    xs, ys = [], []
    for k in range(parts):
        words = Second(
            {
                **word_model([x for x in gold if x[2] % parts != k], cheap),
                "sure": np.zeros(len(SIGNS)),
            }
        )
        for d, g, _ in (x for x in gold if x[2] % parts == k):
            xs.append(signs(d, d.frames[0], words.fit(d)))
            ys.append(act_right(d.frames[0], g))
    sure = LogisticRegression(C=1.0, fit_intercept=False, max_iter=300).fit(np.array(xs), ys)
    return Second({**word_model(gold, cheap), "sure": sure.coef_[0]})


def main() -> None:
    ask = argparse.ArgumentParser(description=__doc__)
    ask.add_argument("--titles", type=Path, required=True, nargs="+")
    ask.add_argument("--labels", type=Path, required=True, nargs="+")
    ask.add_argument("--db", type=Path, required=True)
    ask.add_argument("--save", action="store_true")
    args = ask.parse_args()
    lists = [load(t, y) for t, y in zip(args.titles, args.labels, strict=True)]
    data = [x for part in lists for x in part]
    source = np.concatenate([[n] * len(part) for n, part in enumerate(lists)])
    titles = [t for t, _ in data]
    reader = Reader(second=False)
    drafts = list(reader.drafts(titles))
    cheap = silver(reader, args.db, set(titles))
    groups = stories(titles)
    order = {g: n for n, g in enumerate(np.random.default_rng(0).permutation(np.unique(groups)))}
    gold = [(d, g, order[s]) for d, (_, g), s in zip(drafts, data, groups, strict=True)]
    print(len(gold), "labelled,", len(order), "stories")
    found: list = [None] * len(gold)
    guess = [""] * len(gold)
    for k in range(FOLDS):
        model = fit([x for x in gold if x[2] % FOLDS != k], cheap)
        held = [n for n, x in enumerate(gold) if x[2] % FOLDS == k]
        for n in held:
            found[n] = model.judge(gold[n][0])
            guess[n] = KIND_LIST[int(model.fit(gold[n][0]).argmax())]
    labels = [g for _, g in data]
    for n, path in enumerate(args.titles):
        mine = [i for i in range(len(data)) if source[i] == n]
        print(f"\n{path.name}: {len(mine)} headlines, rules")
        for name, value in scores([found[i] for i in mine], [labels[i] for i in mine]).items():
            print(f"  {name:20}{value:.3f}")
        print(
            f"  kind by words alone {np.mean([guess[i] == labels[i]['kind'] for i in mine]):.3f}"
            " (cross-validated)"
        )
    print("\nconfidence, cross-validated")
    sure = np.array([f[0].confidence for f in found])
    right = np.array([act_right(f[0], g) for f, g in zip(found, labels, strict=True)])
    for low, high in ((0, 0.5), (0.5, 0.7), (0.7, 0.8), (0.8, 0.9), (0.9, 1)):
        inside = (sure >= low) & (sure < high)
        if inside.any():
            print(
                f"confidence {low}-{high}: {inside.sum()} headlines, "
                f"{right[inside].mean():.2f} right"
            )
    if args.save:
        model = fit(gold, cheap)
        keep = np.abs(model.weights).max(axis=1) > 0.15
        np.savez_compressed(
            ROOT / "data" / "reader" / "second.npz",
            words=np.array(list(model.index))[keep],
            weights=model.weights[keep].astype(np.float16),
            bias=model.bias,
            sure=model.sure,
        )
        print("saved.", dict(zip(SIGNS, model.sure.round(2).tolist(), strict=True)))


if __name__ == "__main__":
    main()
