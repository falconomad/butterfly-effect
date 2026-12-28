"""Fits data/reader/effects.npz and says how good it is on headlines that it did not see.

    uv run --with scikit-learn python study/reader/train_effects.py --train T.jsonl:L.jsonl ... \
        [--test T.jsonl:L.jsonl ...] [--meaning] [--save]

--train: cross-validated by story, then fitted on all. --test: only measured. An effect counts as
right if the label says it, also as the second thing that the headline tells. It counts as missed
only if it is the main one. --meaning: with the answers of meaning.py, saved as effects_meaning.npz.
"""

from __future__ import annotations

import argparse
import itertools
import sys
from pathlib import Path

import numpy as np
from evaluate import load
from sklearn.feature_extraction import DictVectorizer
from sklearn.linear_model import LogisticRegression
from train import stories

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))
from globalintel.reader.effects import (
    TABLE,
    TABLE_MEANING,
    Effects,
    candidates,
    effects,
    of_frame,
    signs,
)
from globalintel.reader.meaning import Meaning, statement
from globalintel.reader.parse import Reader

FOLDS, LEVELS = 5, (0.3, 0.4, 0.5, 0.6, 0.7, 0.8)


def told(label: dict) -> tuple[set, set]:
    first = effects(*(label[k] for k in ("kind", "state", "actor", "target", "place")))
    also = label.get("also")
    more = effects(also["kind"], also["state"], *(also.get(k, []) for k in ("actor", "target", "place"))
                   ) if also else set()
    return first, first | more


def measure(name: str, found: list[set], labels: list[dict]) -> None:
    gold = [told(g) for g in labels]
    said, want = sum(map(len, found)), sum(len(a) for a, _ in gold)
    right = sum(len(f & b) for f, (_, b) in zip(found, gold, strict=True))
    got = sum(len(f & a) for f, (a, _) in zip(found, gold, strict=True))
    print(f"  {name:12} says {said:4}  right {right / max(1, said):.2f}   "
          f"of {want:3} effects finds {got / max(1, want):.2f}")


def pairs(texts: list[str]) -> list[tuple[Path, Path]]:
    return [tuple(map(Path, text.split(":"))) for text in texts]


def main() -> None:
    ask = argparse.ArgumentParser(description=__doc__)
    ask.add_argument("--train", nargs="+", required=True)
    ask.add_argument("--test", nargs="*", default=[])
    ask.add_argument("--save", action="store_true")
    ask.add_argument("--meaning", action="store_true")
    args = ask.parse_args()
    reader = Reader()
    meaning = Meaning() if args.meaning else None

    def fitting(titles: list[str], drafts: list) -> list[dict | None]:
        if not meaning:
            return [None] * len(titles)
        asked = [(n, e) for n, one in enumerate(drafts) for e in candidates(*one)]
        out: list[dict | None] = [{} for _ in titles]
        answers = meaning.fit([(titles[n], statement(*e)) for n, e in asked])
        for (n, e), answer in zip(asked, answers, strict=True):
            out[n][e] = answer
        return out

    def read(titles: list[str]) -> list:
        return [(d, reader.second.judge(d)) for d in reader.drafts(titles)]

    data = [x for t, y in pairs(args.train) for x in load(t, y)]
    titles, labels = [t for t, _ in data], [g for _, g in data]
    drafts = read(titles)
    fits = fitting(titles, drafts)
    rows = [(n, e) for n, (d, f) in enumerate(drafts) for e in candidates(d, f)]
    truth = np.array([e in told(labels[n])[1] for n, e in rows])
    names = DictVectorizer(sparse=True)
    signs_ = names.fit_transform([signs(*drafts[n], *e, fits[n] and fits[n][e]) for n, e in rows]).tocsr()
    group = stories(titles)
    order = dict(zip(np.random.default_rng(0).permutation(np.unique(group)), range(len(group)),
                     strict=False))
    fold = np.array([order[group[n]] % FOLDS for n, _ in rows])

    def fit(keep: np.ndarray) -> LogisticRegression:
        return LogisticRegression(max_iter=3000).fit(signs_[keep], truth[keep])

    sure = np.zeros(len(rows))
    for k in range(FOLDS):
        sure[fold == k] = fit(fold != k).predict_proba(signs_[fold == k])[:, 1]
    print(f"{len(data)} headlines, {len(rows)} questions, {truth.sum()} true. Cross-validated:")
    measure("rules", [of_frame(f[0]) for _, f in drafts], labels)
    for level in LEVELS:
        found: list[set] = [set() for _ in data]
        for (n, e), p in zip(rows, sure, strict=True):
            if p > level:
                found[n].add(e)
        measure(f"over {level}", found, labels)
    for low, high in itertools.pairwise((0, 0.2, 0.4, 0.6, 0.8, 1.01)):
        inside = (sure >= low) & (sure < high)
        print(f"  told {low:.1f} to {min(1, high):.1f}: {inside.sum():4} times, "
              f"true {truth[inside].mean():.2f}")
    model = fit(np.ones(len(rows), bool))
    weights = model.coef_[0]
    keep = np.abs(weights) > 0.02
    listed = np.array(names.get_feature_names_out())[keep]
    model = Effects(listed.tolist(), weights[keep], model.intercept_[0])
    for t, y in pairs(args.test):
        data = load(t, y)
        labels = [g for _, g in data]
        drafts = read([t for t, _ in data])
        print(f"{t.name}: {len(data)} headlines, not used above")
        measure("rules", [of_frame(f[0]) for _, f in drafts], labels)
        judged = [model.judge(*one, fit) for one, fit in
                  zip(drafts, fitting([t for t, _ in data], drafts), strict=True)]
        for level in LEVELS:
            measure(f"over {level}", [{e for e, p in j.items() if p > level} for j in judged], labels)
    if args.save:
        np.savez_compressed(TABLE_MEANING if meaning else TABLE, names=listed.astype(str), weights=weights[keep].astype(np.float32),
                            bias=model.bias)
        print("saved", keep.sum(), "weights")


if __name__ == "__main__":
    main()
