"""How much trade with the US changed after wars, ends of wars and big earthquakes. See docs/event-sizes.md.

    uv run python study/sizes/measure.py FOLDER     # downloads three free files into FOLDER once

US trade by country and month: Census Bureau. Deaths in battle and people: World Bank (Uppsala data).
Earthquakes: the list of the US Geological Survey with alert level red, read by hand below.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import httpx
import numpy as np
import pandas as pd

BANK = "https://api.worldbank.org/v2/country/all/indicator/VC.BTL.DETH?format=json&per_page=20000&date=1989:2025"
FILES = {"country.xlsx": "https://www.census.gov/foreign-trade/balance/country.xlsx", "deaths.json": BANK}
NAMES = {"Congo, Dem. Rep.": "Democratic Republic of Congo", "Congo, Rep.": "Congo",
         "Egypt, Arab Rep.": "Egypt", "Iran, Islamic Rep.": "Iran", "Kyrgyz Republic": "Kyrgyzstan",
         "Lao PDR": "Laos", "Myanmar": "Burma", "North Macedonia": "Macedonia",
         "Russian Federation": "Russia", "Somalia, Fed. Rep.": "Somalia", "Syrian Arab Republic": "Syria",
         "Turkiye": "Turkey", "Venezuela, RB": "Venezuela", "Yemen, Rep.": "Republic of Yemen"}
# Alert level red since 2013. Left out: the same quake again, under 6 in China, sea quakes, the US.
QUAKES = [("2025-08", "Afghanistan"), ("2025-03", "Burma"), ("2024-01", "Japan"), ("2023-10", "Afghanistan"),
          ("2023-09", "Morocco"), ("2023-02", "Turkey"), ("2021-09", "Mexico"), ("2021-08", "Haiti"),
          ("2018-09", "Indonesia"), ("2017-11", "Iran"), ("2017-11", "Iraq"), ("2017-09", "Mexico"),
          ("2016-08", "Italy"), ("2016-04", "Japan"), ("2015-04", "Nepal"), ("2013-09", "Pakistan")]
MONTHS = ["JAN", "FEB", "MAR", "APR", "MAY", "JUN", "JUL", "AUG", "SEP", "OCT", "NOV", "DEC"]
FLOOR, DEAD, NEW = 50, 500, 0.3    # million dollars a year before; deaths in the year; part of them before
YEARS = range(1991, 2025)


def fetch(folder: Path) -> None:
    folder.mkdir(parents=True, exist_ok=True)
    for name, address in FILES.items():
        if not (folder / name).exists():
            answer = httpx.get(address, timeout=90, follow_redirects=True, headers={"User-Agent": "Mozilla/5.0"})
            answer.raise_for_status()
            (folder / name).write_bytes(answer.content)


def trade(folder: Path) -> dict[str, pd.DataFrame]:
    table = pd.read_excel(folder / "country.xlsx")
    table = table[table["CTY_CODE"] >= 1000].assign(CTYNAME=lambda t: t["CTYNAME"].str.strip())
    out = {}
    for name, sign in (("US exports", "E"), ("US imports", "I")):
        long = table.melt(["year", "CTYNAME"], [sign + m for m in MONTHS])
        long["month"] = pd.PeriodIndex([f"{y}-{MONTHS.index(v[1:]) + 1:02d}" for y, v in
                                        zip(long["year"], long["variable"], strict=True)], freq="M")
        out[name] = long.pivot_table(index="month", columns="CTYNAME", values="value", aggfunc="sum")
    return out | {"both": out["US exports"] + out["US imports"]}


def against_the_rest(now: pd.DataFrame | pd.Series, before, floor: float):
    """Log change, less the middle one of all countries at the same time."""
    change = np.log((now + 1) / (before + 1)).where(before > floor)
    return change - change.median() if change.ndim == 1 else change.sub(change.median(axis=1), axis=0)


def middle(values: list[float], lands: list[str]) -> str:
    """The middle change in percent, with 95% of the middles when countries are drawn again."""
    v, draw = np.array(values), np.random.default_rng(0)
    where = [np.flatnonzero(np.array(lands) == c) for c in sorted(set(lands))]
    drawn = [np.median(v[np.concatenate([where[n] for n in draw.integers(0, len(where), len(where))])])
             for _ in range(2000)]
    low, high = np.percentile(drawn, [2.5, 97.5])
    return "{:+.0%} ({:+.0%} to {:+.0%})".format(*np.expm1([np.median(v), low, high])) + f", {len(v)} cases"


def main() -> None:
    folder = Path(sys.argv[1])
    fetch(folder)
    flows = trade(folder)
    rows = json.loads((folder / "deaths.json").read_text(encoding="utf-8"))[1]
    deaths = pd.DataFrame([(NAMES.get(r["country"]["value"], r["country"]["value"]), int(r["date"]), r["value"])
                           for r in rows if r["value"] is not None], columns=["land", "year", "dead"])
    deaths = deaths.pivot_table(index="year", columns="land", values="dead").reindex(range(1989, 2025)).fillna(0)
    kinds = {"a war starts or grows": lambda d, y: d[y] >= DEAD and max(d[y - 2], d[y - 1]) < NEW * d[y],
             "a war ends": lambda d, y: d[y - 1] >= DEAD and d[y] < 0.2 * d[y - 1]}
    for name, flow in flows.items():
        year = flow.groupby(flow.index.year).sum().loc[1988:2025]
        before = year.shift(1).rolling(2).mean()
        same, later = (against_the_rest(year.shift(-n), before, FLOOR) for n in (0, 1))
        for kind, fits in kinds.items():
            cases = [(c, y) for c in deaths if c in same for y in YEARS
                     if fits(deaths[c], y) and pd.notna(same.loc[y, c]) and pd.notna(later.loc[y, c])]
            lands = [c for c, _ in cases]
            print(f"{name:11} {kind:22} that year {middle([same.loc[y, c] for c, y in cases], lands)};"
                  f" next {middle([later.loc[y, c] for c, y in cases], lands)}")
        full = flow.index[flow.sum(axis=1) > 0].max()
        for months in (3, 12):
            found = []
            for at, land in QUAKES:
                t = pd.Period(at, "M")
                if t + months <= full:    # against the same months of the year before
                    change = against_the_rest(flow.loc[t + 1:t + months].sum(),
                                              flow.loc[t - 11:t - 12 + months].sum(), FLOOR * months / 12)
                    if pd.notna(change[land]):
                        found.append((change[land], land))
            print(f"{name:11} earthquake, {months:2} months  {middle(*map(list, zip(*found, strict=True)))}")


if __name__ == "__main__":
    main()
