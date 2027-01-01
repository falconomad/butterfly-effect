"""Tests the three ways of PLAN.md and writes results.json.

    python study/signals/run.py FOLDER             # the choice years, 2015 to 2024
    python study/signals/run.py FOLDER --round2    # the same years, tries D and E
    python study/signals/run.py FOLDER --final     # also the last check; opened once
"""

import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd
from sklearn.ensemble import HistGradientBoostingRegressor
from sklearn.linear_model import Ridge

GROUPS = {
    "value": {"profit_price": 1, "cash_price": 1},
    "quality": {"gross_assets": 1, "operating_assets": 1, "paper_profit": -1},
    "momentum": {"momentum": 1, "sector_momentum": 1},
    "results": {"surprise": 1, "reaction": 1},
    "spending": {"growth_assets": -1, "more_shares": -1},
    "calm": {"swing": -1},
    "short_reversal": {"reversal": -1},
}
SIGNS = [s for g in GROUPS.values() for s in g]
LOCK = pd.Timestamp("2025-01-01")
COST = 0.001  # for each side of a trade


def ranked(panel: pd.DataFrame, columns: list[str]) -> pd.DataFrame:
    """Rank within the month from -1 to 1; missing is 0."""
    part = panel.groupby("date")[columns]
    return ((part.rank() - 1) / (part.transform("count") - 1).clip(lower=1) * 2 - 1).fillna(0)


def plain(x: pd.DataFrame, date: pd.Series) -> pd.DataFrame:
    """The seven groups, each ranked again so that every group weighs the same."""
    groups = pd.DataFrame({g: sum(x[s] * k for s, k in signs.items()) for g, signs in GROUPS.items()})
    return ranked(groups.assign(date=date), list(GROUPS))


def learned(make, x: pd.DataFrame, y: pd.Series, date: pd.Series, sessions: int) -> pd.Series:
    out = pd.Series(np.nan, index=x.index)
    wait = pd.Timedelta(days=sessions * 1.5 + 5)  # only months whose outcome was known
    for year in range(2015, date.max().year + 1):
        start = pd.Timestamp(year, 1, 1)
        teach, ask = (date + wait < start) & y.notna(), date.dt.year == year
        out[ask] = make().fit(x[teach], y[teach]).predict(x[ask])
    return out


def error(values: pd.Series, lags: int) -> float:
    """Standard error of a mean when neighbours overlap (Newey and West)."""
    v = values.to_numpy() - values.mean()
    total = (v @ v) / len(v)
    for k in range(1, lags + 1):
        total += 2 * (1 - k / (lags + 1)) * (v[k:] @ v[:-k]) / len(v)
    return float(np.sqrt(max(total, 1e-12) / len(v)))


def measure(panel: pd.DataFrame, signal: pd.Series, ahead: int = 21) -> dict:
    t = panel.assign(signal=signal, next=panel[f"next{ahead}"]).dropna(subset=["signal", "next"])
    t["excess"] = t["next"] - t.groupby("date")["next"].transform("mean")
    t["place"] = t.groupby("date")["signal"].rank(pct=True, method="first")
    t["label"] = np.where(t["place"] > 0.8, "buy", np.where(t["place"] <= 0.2, "sell", "hold"))
    month = t.groupby("date")
    ic = month[["signal", "next"]].apply(lambda g: g["signal"].corr(g["next"], method="spearman"))
    lags = 0 if ahead == 21 else 3
    gain = {k: t[t["label"] == k].groupby("date")["excess"].mean() for k in ("buy", "hold", "sell")}
    held = {k: t[t["label"] == k].groupby("date")["ticker"].agg(set) for k in ("buy", "sell")}
    turn = pd.Series({d: sum(1 - len(h[d] & h[before]) / len(h[d]) for h in held.values())
                      for before, d in zip(ic.index[:-1], ic.index[1:], strict=True)}).mean()
    months = ahead / 21
    spread = gain["buy"] - gain["sell"]
    cost = 2 * COST * turn * min(months, 3)  # each name that changes is sold and another one bought
    net = spread - cost
    ahead_of_spy = t["next"] > t[f"spy{ahead}"]
    return {
        "months": len(ic), "rank_correlation": round(ic.mean(), 4), "t": round(ic.mean() / error(ic, lags), 2),
        "months_above_0": round(float((ic > 0).mean()), 2),
        "buy_beat_average": round(float((t[t.label == "buy"].excess > 0).mean()), 4),
        "all_beat_average": round(float((t.excess > 0).mean()), 4),
        "sell_below_average": round(float((t[t.label == "sell"].excess < 0).mean()), 4),
        "all_below_average": round(float((t.excess < 0).mean()), 4),
        "buy_beat_spy": round(float(ahead_of_spy[t.label == "buy"].mean()), 4),
        "all_beat_spy": round(float(ahead_of_spy.mean()), 4),
        "buy_excess_pct": round(gain["buy"].mean() * 100, 3), "sell_excess_pct": round(gain["sell"].mean() * 100, 3),
        "buy_less_sell_pct": round(spread.mean() * 100, 3), "after_costs_pct": round(net.mean() * 100, 3),
        "after_costs_t": round(net.mean() / error(spread, lags), 2), "names_changed_per_month": round(turn / 2, 2)}


def own(panel: pd.DataFrame, ahead: int) -> pd.Series:
    """The next return without the market's part and the sector's mean."""
    rest = panel[f"next{ahead}"] - panel["beta"].fillna(1) * panel[f"spy{ahead}"]
    return rest - rest.groupby([panel["date"], panel["sector"]]).transform("mean")


def second(panel: pd.DataFrame) -> tuple[pd.DataFrame, dict[str, pd.Series]]:
    """Tries D and E: signs ranked inside the sector, outcome against the sector."""
    panel = panel.assign(next21=own(panel, 21), next63=own(panel, 63), spy21=0.0, spy63=0.0)
    signs = [s for s in SIGNS if s != "sector_momentum"]
    part = panel.groupby(["date", "sector"])[signs]
    x = ((part.rank() - 0.5) / part.transform("count") * 2 - 1).fillna(0)
    signals = {"D plain": plain(x.assign(sector_momentum=0), panel["date"]).mean(axis=1)}
    target = ranked(panel, ["next21"])["next21"].where(panel["next21"].notna())
    both = pd.DataFrame({
        "line": learned(lambda: Ridge(alpha=1000), x, target, panel["date"], 21),
        "trees": learned(lambda: HistGradientBoostingRegressor(
            max_iter=200, max_depth=3, learning_rate=0.03, min_samples_leaf=200, early_stopping=False,
            random_state=1), x, target, panel["date"], 21)})
    signals["E learned"] = ranked(both.assign(date=panel["date"]), ["line", "trees"]).mean(axis=1).where(
        both["line"].notna())
    return panel, signals


def main() -> None:
    folder, final = Path(sys.argv[1]), "--final" in sys.argv
    panel = pd.read_parquet(folder / ("panel_final.parquet" if final else "panel.parquet"))
    panel = panel.sort_values(["date", "ticker"], ignore_index=True)
    date, x = panel["date"], ranked(panel, SIGNS)
    groups = plain(x, date)
    out, signals = {}, {"A plain": groups.mean(axis=1)}
    target = ranked(panel, ["next21"])["next21"].where(panel["next21"].notna())
    signals["B line"] = learned(lambda: Ridge(alpha=1000), x, target, date, 21)
    signals["C trees"] = learned(lambda: HistGradientBoostingRegressor(
        max_iter=200, max_depth=3, learning_rate=0.03, min_samples_leaf=200, early_stopping=False,
        random_state=1), x, target, date, 21)
    if "--round2" in sys.argv:
        panel, signals = second(panel)
    choice = (date >= "2015-01-01") & (date < "2024-12-01")
    parts = {"choice": choice} | ({"last_check": date >= "2024-12-15"} if final else {})
    rng = np.random.default_rng(1)
    chance = pd.Series(rng.random(len(panel)), index=panel.index)
    for name, rows in parts.items():
        here = panel[rows]
        out[name] = {k: {"21": measure(here, s[rows]), "63": measure(here, s[rows], 63)} for k, s in signals.items()}
        out[name]["chance"] = {"21": measure(here, chance[rows])}
        out[name]["groups_of_A"] = {g: measure(here, groups.loc[rows, g]) for g in groups}
        out[name]["world_events"] = measure(here, panel.loc[rows, "world"])
        calendar = {}
        for year in sorted(here["date"].dt.year.unique()):
            calendar[int(year)] = {k: measure(panel[rows & (date.dt.year == year)], s[rows & (date.dt.year == year)])[
                "rank_correlation"] for k, s in signals.items()}
        out[name]["by_year"] = calendar
    (Path(__file__).parent / (
        "results_final.json" if final else "results_round2.json" if "--round2" in sys.argv else "results.json")).write_text(
        json.dumps(out, indent=1) + "\n")
    for name, block in out.items():
        for k, v in block.items():
            if k == "by_year":
                print(pd.DataFrame(v).round(3).to_string())
            else:
                show = v if k == "groups_of_A" else {k: v} if k == "world_events" else {f"{k} {h}": m for h, m in v.items()}
                print(name)
                print(pd.DataFrame(show).T.iloc[:, [1, 2, 4, 5, 6, 7, 12, 13, 14, 15]].to_string())


if __name__ == "__main__":
    main()
