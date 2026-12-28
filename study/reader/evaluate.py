"""How well does the reader read? Compares it with labels and prints the share that is right.

    uv run python study/reader/evaluate.py --titles T.jsonl --labels L.jsonl [--wrong] [--rules]

--wrong lists the headlines that are read wrongly, --rules leaves out the second opinion.
act: kind, real or not real, and place or target are all right.
matters: is it news of a kind that can touch companies, and is it real? Counted on labels with 2.
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))
from globalintel.reader.frame import Frame

REAL = {"happened", "ongoing", "ended", "decided"}
IDLE = {"other", "politics"}  # kinds that never reach a company through a country or a good


def load(titles: Path, labels: Path) -> list[tuple[str, dict]]:
    names = {d["id"]: d["title"] for d in map(json.loads, titles.open(encoding="utf-8"))}
    gold = [json.loads(line) for line in labels.open(encoding="utf-8") if line.strip()]
    return [(names[g["id"]], g) for g in gold if g["id"] in names]


def act_right(f: Frame, g: dict) -> bool:
    return (
        f.kind == g["kind"]
        and (f.state in REAL) == (g["state"] in REAL)
        and (list(f.place) == g["place"] or list(f.target) == g["target"])
    )


def scores(frames: list[list[Frame]], gold: list[dict]) -> dict[str, float]:
    """Shares from 0 to 1. For matters=2: found and right among all that matter (recall), and
    right among all that the reader calls real and of a kind that counts (precision)."""
    n = max(1, len(gold))
    first = [f[0] for f in frames]
    pairs = list(zip(first, gold, strict=True))
    out = {
        "kind": sum(f.kind == g["kind"] for f, g in pairs) / n,
        "state": sum(f.state == g["state"] for f, g in pairs) / n,
        "real": sum((f.state in REAL) == (g["state"] in REAL) for f, g in pairs) / n,
        **{
            side: sum(list(getattr(f, side)) == g[side] for f, g in pairs) / n
            for side in ("actor", "target", "place")
        },
        "act": sum(act_right(f, g) for f, g in pairs) / n,
    }
    either = 0
    for found, g in zip(frames, gold, strict=True):
        told = [g, g["also"]] if g.get("also") else [g]
        either += any(act_right(found[0], t) for t in told)
    out["act_also"] = either / n
    weighty = [(f, g) for f, g in pairs if g.get("matters") == 2]
    told = [
        (f, g)
        for f, g in pairs
        if f.kind not in IDLE and f.state in REAL and (g.get("matters") == 2)
    ]
    called = [(f, g) for f, g in pairs if f.kind not in IDLE and f.state in REAL]
    out["matters2_recall"] = sum(act_right(f, g) for f, g in weighty) / max(1, len(weighty))
    out["matters2_precision"] = sum(act_right(f, g) for f, g in told) / max(1, len(told))
    out["real_news_precision"] = sum(act_right(f, g) for f, g in called) / max(1, len(called))
    return out


def show(f: Frame | dict) -> str:
    get = f.get if isinstance(f, dict) else lambda key: getattr(f, key)
    return "{}/{} {}>{}@{}".format(
        get("kind"), get("state"), *(",".join(get(k)) for k in ("actor", "target", "place"))
    )


def main() -> None:
    ask = argparse.ArgumentParser(description=__doc__)
    ask.add_argument("--titles", type=Path, required=True)
    ask.add_argument("--labels", type=Path, required=True)
    ask.add_argument("--wrong", action="store_true")
    ask.add_argument("--rules", action="store_true")
    args = ask.parse_args()
    from globalintel.reader.parse import Reader

    data = load(args.titles, args.labels)
    reader = Reader(second=not args.rules)
    start = time.perf_counter()
    frames = reader.read([title for title, _ in data])
    took = time.perf_counter() - start
    if args.wrong:
        for (title, g), f in zip(data, frames, strict=True):
            if not act_right(f[0], g):
                print(f"{show(g):44} | {show(f[0]):44} | {f[0].trigger} | {title[:150]}")
    print(f"{len(data)} headlines, {len(data) / took:.0f} a second")
    for name, value in scores(frames, [g for _, g in data]).items():
        print(f"{name:20} {value:.3f}")


if __name__ == "__main__":
    main()
