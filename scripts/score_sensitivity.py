"""How much the scores depend on STAKE, our guess of what a news event puts at stake.

    uv run python scripts/score_sensitivity.py --data DATA

Works on a copy in a temporary folder. DATA is only read. Results are in docs/scorecard.md.
"""

from __future__ import annotations

import argparse
import shutil
import tempfile
from pathlib import Path

import pandas as pd

from globalintel import scorecard
from globalintel.health import DATA

NEEDED = ("companies", "links", "impacts", "events", "chains", "relations")


def build(data: Path, stake: float) -> pd.DataFrame:
    scorecard.STAKE = stake
    with tempfile.TemporaryDirectory() as folder:
        site = Path(folder) / "site"
        shutil.copytree(data / "site" / "impacts", site / "impacts")
        for name in NEEDED:
            if (path := data / "site" / f"{name}.json").exists():
                shutil.copy(path, site)
        cards = scorecard.build(Path(folder))["cards"]
    return pd.DataFrame(cards).set_index("ticker")[
        ["score", "score_without_news", "part_from_figures"]].astype(float)


def main() -> None:
    parser = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    parser.add_argument("--data", type=Path, default=DATA)
    data, usual = parser.parse_args().data, scorecard.STAKE
    base = build(data, usual)
    rows = {f"stake {s:g}%": build(data, s)["score"] for s in (1.0, usual, 5.0)}
    rows["no news"] = base["score_without_news"]
    print(f"{int(base['score'].notna().sum())} companies with a score, usual stake {usual:g}%")
    lowest, highest = set(base["score"].nsmallest(50).index), set(base["score"].nlargest(50).index)
    for name, score in rows.items():
        both = pd.concat([base["score"], score], axis=1, keys=["a", "b"]).dropna()
        ranks, moved = both.rank(), (both["b"] - both["a"]).abs()
        print(f"{name:10}  n {len(both)}  rank correlation {ranks['a'].corr(ranks['b']):.3f}"
              f"  median change {moved.median():.0f}  95% within {moved.quantile(0.95):.0f}"
              f"  largest {moved.max():.0f} ({moved.idxmax()})"
              f"  same in lowest 50: {len(lowest & set(score.nsmallest(50).index))}"
              f"  highest 50: {len(highest & set(score.nlargest(50).index))}"
              f"  median score {score.median():.0f}  above 50: {int((score > 50).sum())}")
    news = base[base["part_from_figures"] < 0.5]
    print(f"{len(news)} companies get more than half of their total from news rules")


if __name__ == "__main__":
    main()
