"""Does China exposure explain reactions to China-directed US actions? Rules: study/PLAN.md.

`swing` measures ordinary days only and never reads the event list. `run` needs the frozen plan.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

import numpy as np
import pandas as pd

START, END = "2016-01-01", "2024-12-31"
FACTORS = {"market": ["SPY"], "market_tech": ["SPY", "XLK"]}
WINDOWS = {"reaction": (0, 1), "after": (2, 20)}
EST_FIRST, EST_LAST, EST_MIN = 250, 21, 120
MAX_AGE_DAYS, MIN_COMPANIES, EPISODE_GAP, QUIET = 460, 30, 3, 5


class Panel:
    """Daily returns, members and exposures, each as it was known on the day."""

    def __init__(self, data: Path) -> None:
        prices = pd.read_parquet(data / "prices/daily.parquet")
        prices = prices[prices["date"] <= END]
        wide = prices.pivot(index="date", columns="ticker", values="adj_close").sort_index()
        wide = wide[wide["SPY"].notna()]
        self.returns = wide.pct_change(fill_method=None)
        self.days = wide.index
        members = pd.read_parquet(data / "prices/members.parquet")
        self.members = members
        shares = pd.read_parquet(data / "exposures/exposures.parquet")
        shares["accepted_at"] = shares["accepted_at"].dt.tz_convert("America/New_York")
        # The old DuPont and old Dow kept filing as subsidiaries after the 2017 merger.
        merged = shares["cik"].isin([30554, 29915]) & (shares["accepted_at"] >= "2017-09-01")
        self.filings = shares[~merged].sort_values("accepted_at")
        self.names = members.groupby("ticker")["listed_as"].agg(set).to_dict()
        self._cache: dict = {}

    def shares(self, i: int) -> pd.Series:
        """China share per member, from the newest 10-K accepted before the close of day i-1."""
        before = self.days[i - 1]
        close = before.tz_localize("America/New_York") + pd.Timedelta(hours=16)
        known = self.filings[self.filings["accepted_at"] < close]
        fresh = known[known["accepted_at"] >= close - pd.Timedelta(days=MAX_AGE_DAYS)]
        newest = fresh.drop_duplicates("ticker", keep="last").set_index("ticker")
        m = self.members
        now = m[(m["start"] <= before) & (m["end"] > before)]
        listed = set(now["listed_as"])
        out = {}
        for key, name in zip(now["ticker"], now["listed_as"], strict=True):
            # The filing table may use today's name, the price key or another name of the company.
            others = [n for n in (key, *sorted(self.names[key])) if n not in listed]
            for alias in (name, *others):
                if alias in newest.index:
                    if newest.at[alias, "class"] == "measured":
                        out[key] = newest.at[alias, "china_share"]
                    break
        return pd.Series(out, dtype=float)

    def abnormal(self, i: int, model: str) -> pd.DataFrame:
        """Abnormal returns (rows: day offset 0..20) for members with a share, around day i."""
        key = (i, model)
        if key not in self._cache:
            shares = self.shares(i)
            names = [t for t in shares.index if t in self.returns.columns]
            est = self.returns.iloc[max(1, i - EST_FIRST) : i - EST_LAST + 1]
            win = self.returns.iloc[i : i + 21]
            factors = FACTORS[model]
            out = {}
            fx = est[factors].to_numpy()
            wx = np.column_stack([np.ones(len(win)), win[factors].to_numpy()])
            for name in names:
                y = est[name].to_numpy()
                ok = np.isfinite(y) & np.isfinite(fx).all(axis=1)
                if ok.sum() < EST_MIN:
                    continue
                x = np.column_stack([np.ones(ok.sum()), fx[ok]])
                coef = np.linalg.lstsq(x, y[ok], rcond=None)[0]
                out[name] = win[name].to_numpy() - wx @ coef
            self._cache[key] = (pd.DataFrame(out), shares)
        return self._cache[key]

    def slope(self, i: int, window: str, model: str = "market", rng=None) -> float:
        """Percent abnormal return per 10 points of China share, across companies."""
        table, shares = self.abnormal(i, model)
        first, last = WINDOWS[window]
        if len(table) <= last:
            return np.nan
        car = table.iloc[first : last + 1].sum(axis=0, skipna=False).dropna()
        if len(car) < MIN_COMPANIES:
            return np.nan
        x = shares[car.index].to_numpy() * 10
        if rng is not None:
            x = rng.permutation(x)
        x = x - x.mean()
        return float(100 * (x @ car.to_numpy()) / (x @ x))

    def all_slopes(self, window: str, model: str) -> pd.Series:
        first = int(self.days.searchsorted(pd.Timestamp(START)))
        return pd.Series(
            {i: self.slope(i, window, model) for i in range(first, len(self.days))}
        ).dropna()


def day_zero(days: pd.DatetimeIndex, stamp: str) -> int:
    """First session in which the news could trade. A bare date counts as before the close."""
    when = pd.Timestamp(stamp)
    if len(stamp) > 10:
        when = when.tz_convert("America/New_York")
        if when.hour >= 16:
            when += pd.Timedelta(days=1)
        when = when.tz_localize(None).normalize()
    return int(days.searchsorted(when))


def episodes(days: pd.DatetimeIndex, events: pd.DataFrame) -> pd.DataFrame:
    """Join events whose first days are within EPISODE_GAP sessions of the episode's first day."""
    rows: list[dict] = []
    for i, event in sorted(
        ((day_zero(days, e["first_public"]), e) for _, e in events.iterrows()), key=lambda p: p[0]
    ):
        if rows and i - rows[-1]["day"] <= EPISODE_GAP:
            rows[-1]["documents"].append(event["document"])
            rows[-1]["directions"].add(event["direction"])
        else:
            rows.append({"day": i, "documents": [event["document"]],
                         "directions": {event["direction"]}})
    return pd.DataFrame(rows, columns=["day", "documents", "directions"])


def placebo(slopes: pd.Series, days, chosen: list[int], busy: set[int], draws: int, seed: int
            ) -> np.ndarray:
    """Mean slope of random quiet days, drawn with the same number of days per calendar year."""
    rng = np.random.default_rng(seed)
    quiet = [i for i in slopes.index if all(abs(i - b) > QUIET for b in busy)]
    pools: dict[int, np.ndarray] = {}
    for i in quiet:
        pools.setdefault(days[i].year, []).append(slopes[i])
    total = np.zeros(draws)
    years = pd.Series([days[i].year for i in chosen]).value_counts()
    for year, count in years.items():
        pool = np.asarray(pools[year])
        picks = np.array([rng.choice(pool, count, replace=False) for _ in range(draws)])
        total += picks.sum(axis=1)
    return total / len(chosen)


def swing(panel: Panel) -> pd.DataFrame:
    """Spread of the slope over all days, and the smallest mean effect n episodes can show."""
    rows = []
    for model in FACTORS:
        for window in WINDOWS:
            s = panel.all_slopes(window, model)
            sd = s.std()
            rows.append({"model": model, "window": window, "days": len(s), "sd": sd,
                         **{f"mde_{n}": 2.49 * sd / n**0.5 for n in (15, 25, 40, 60)}})
    return pd.DataFrame(rows)


def test(panel: Panel, found: pd.DataFrame, busy: set[int], window: str, model: str,
         draws: int = 10_000) -> dict:
    slopes = panel.all_slopes(window, model)
    chosen = [i for i in found["day"] if i in slopes.index]
    values = slopes[chosen]
    null = placebo(slopes, panel.days, chosen, busy, draws, seed=20261226)
    rng = np.random.default_rng(7)
    shuffled = [np.mean([panel.slope(i, window, model, rng) for i in chosen]) for _ in range(500)]
    observed = float(values.mean())
    return {
        "window": window, "model": model, "episodes": len(chosen), "mean_slope": observed,
        "median_slope": float(values.median()), "share_negative": float((values < 0).mean()),
        "p_lower": float((1 + (null <= observed).sum()) / (1 + draws)),
        "p_upper": float((1 + (null >= observed).sum()) / (1 + draws)),
        "placebo_mean": float(null.mean()), "placebo_sd": float(null.std()),
        "shuffled_mean": float(np.mean(shuffled)), "shuffled_sd": float(np.std(shuffled)),
        "per_episode": {str(panel.days[i].date()): round(float(values[i]), 3) for i in chosen},
    }


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("command", choices=["swing", "run"])
    parser.add_argument("--data", type=Path, required=True)
    parser.add_argument("--events", type=Path)
    parser.add_argument("--out", type=Path)
    args = parser.parse_args()
    panel = Panel(args.data)
    if args.command == "swing":
        print(swing(panel).round(3).to_string(index=False))
        return
    events = pd.read_csv(args.events, dtype=str)
    active = events[events["direction"].isin(["tighten", "ease"])]
    busy = {day_zero(panel.days, s) for s in active["first_public"]}
    sets = {
        "tighten_broad": active[(active["breadth"] == "broad")],
        "tighten_all": active,
        "ease_broad": active[(active["breadth"] == "broad")],
    }
    results = []
    for name, chosen in sets.items():
        want = {"ease"} if name.startswith("ease") else {"tighten"}
        found = episodes(panel.days, chosen)
        found = found[found["directions"].map(lambda d, w=want: d == w)]
        for model in FACTORS if len(found) else ():
            for window in WINDOWS:
                results.append({"set": name, **test(panel, found, busy, window, model)})
    args.out.write_text(json.dumps(results, indent=1) + "\n")
    print(pd.DataFrame(results).drop(columns="per_episode").round(3).to_string(index=False))


if __name__ == "__main__":
    main()
