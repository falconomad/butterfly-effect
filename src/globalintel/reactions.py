"""What prices did around an event, next to what we estimated. See docs/markets.md.

    uv run python -m globalintel.reactions site --data DIR
    uv run python -m globalintel.reactions event --date 2022-02-24 --up CF,MOS --down GIS

This describes what happened. It does not show that the event was the cause, and it is no forecast.
Output holds percent moves only, never a price or a price series.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from urllib.parse import urlparse

import numpy as np
import pandas as pd

from globalintel.markets import DATA, latest, plain, replace_file
from globalintel.prices import HOLDOUT
from globalintel.prices_daily import LIVE
from globalintel.store import utcnow
from globalintel.study import day_zero

LABEL = "What prices did, not proof of cause."
ROOT = Path(__file__).resolve().parents[2]
KGI = Path("/home/user/kgi-data")
WINDOWS = [1, 3, 5, 10, 20, 60]
EST_FIRST, EST_LAST, EST_MIN = 250, 21, 120
TOP, MIN_STOCKS, MOVED = 20, 5, 2.0
RENAMED = {"BNY": "BK", "FISV": "FI", "MRSH": "MMC", "VMRK": "EQR"}  # today's ticker: old store's
SECTOR_FUND = {
    "Materials": "XLB", "Communication Services": "XLC", "Energy": "XLE", "Financials": "XLF",
    "Industrials": "XLI", "Information Technology": "XLK", "Consumer Staples": "XLP",
    "Real Estate": "XLRE", "Utilities": "XLU", "Health Care": "XLV",
    "Consumer Discretionary": "XLY",
}  # fmt: skip
# News after the close counts for the next session. The shock files give only a date.
AFTER_CLOSE = {
    "reciprocal-tariffs-april-2025": "https://www.cbc.ca/lite/story/1.7500317",
    "section-232-autos-parts": "https://fidelity.com/news/article/default/"
                               "202503262047RTRSNEWSCOMBINED_L2N3Q919P_1",
}  # fmt: skip
DAILY = {"brent": "Brent crude oil", "henry_hub": "US natural gas", "jet_fuel": "Jet fuel",
         "diesel": "Diesel"}  # fmt: skip
MONTHLY = {"wheat": "Wheat", "maize": "Maize", "urea": "Urea fertiliser", "copper": "Copper",
           "aluminium": "Aluminium"}  # fmt: skip


class Panel:
    """Daily returns and volumes: the fixed store to its end, then the live table."""

    def __init__(self, prices: pd.DataFrame, live: pd.DataFrame | None, sectors: dict) -> None:
        self.returns, self.volume = self._wide(prices)
        if live is not None and len(live):
            new_returns, new_volume = self._wide(live, self.returns.index)
            for new, old in RENAMED.items():
                if new not in self.returns and old in self.returns and old not in new_returns:
                    self.returns[new], self.volume[new] = self.returns[old], self.volume[old]
            end = self.returns.index[-1]
            # Volumes are not on one scale after a split: join them on the last shared day.
            if end in new_volume.index:
                scale = (self.volume.loc[end] / new_volume.loc[end]).where(lambda x: x > 0)
                new_volume = new_volume * scale.reindex(new_volume.columns).fillna(1.0)
            later = new_returns.index > end
            past = new_returns.columns.difference(self.returns.columns)  # not in the fixed store
            old_returns = self.returns.join(new_returns.loc[~later, past])
            old_volume = self.volume.join(new_volume.loc[~later, past])
            self.returns = pd.concat([old_returns, new_returns[later]])
            self.volume = pd.concat([old_volume, new_volume[later]])
        self.days = self.returns.index
        self.sectors = sectors

    @staticmethod
    def _wide(table: pd.DataFrame, known: pd.Index | None = None
              ) -> tuple[pd.DataFrame, pd.DataFrame]:
        price = table.pivot(index="date", columns="ticker", values="adj_close").sort_index()
        traded = price["SPY"].notna()
        if known is not None:  # the live table can hold older days for a few stocks only
            traded |= price.index.isin(known)
        volume = table.pivot(index="date", columns="ticker", values="volume").sort_index()
        return price[traded].pct_change(fill_method=None), volume[traded]


def load_panel(kgi: Path = KGI, live: Path = LIVE) -> Panel:
    companies = pd.read_csv(kgi / "impact/members.csv", keep_default_na=False)
    sectors = {t: SECTOR_FUND[s] for t, s in
               zip(companies["Symbol"], companies["GICS Sector"], strict=True)}
    return Panel(pd.read_parquet(kgi / "prices/daily.parquet"),
                 pd.read_parquet(live) if live.exists() else None, sectors)


# ---------------------------------------------------------------- measures


def abnormal(panel: Panel, i: int, tickers: list[str], ahead: int = 60) -> pd.DataFrame:
    """Return minus the market-model prediction, from session -250 to +59. Columns: tickers."""
    est = slice(max(1, i - EST_FIRST), i - EST_LAST + 1)
    span = slice(max(1, i - EST_FIRST), min(len(panel.days), i + ahead))
    market = panel.returns["SPY"]
    out = {}
    for ticker in tickers:
        if ticker not in panel.returns:
            continue
        y, x = panel.returns[ticker].iloc[est].to_numpy(), market.iloc[est].to_numpy()
        ok = np.isfinite(y) & np.isfinite(x)
        if ok.sum() < EST_MIN:
            continue
        beta, alpha = np.polyfit(x[ok], y[ok], 1)
        out[ticker] = panel.returns[ticker].iloc[span] - alpha - beta * market.iloc[span]
    return pd.DataFrame(out, index=panel.days[span])


def group_sum(series: pd.Series, factor: pd.Series | None, est: np.ndarray, win: np.ndarray
              ) -> tuple[float, float] | None:
    """Summed abnormal return of one portfolio over `win`, and its standard error.

    The error comes from the portfolio's own daily series before the event. Stocks that move
    together make that series jumpy, so their common moves are already in it.
    """
    y = series.to_numpy()
    x = np.ones((len(y), 1)) if factor is None else np.column_stack([np.ones(len(y)), factor])
    ok = est & np.isfinite(y) & np.isfinite(x).all(axis=1)
    if ok.sum() < EST_MIN or not np.isfinite(y[win]).all():
        return None
    inverse = np.linalg.inv(x[ok].T @ x[ok])
    coef = inverse @ x[ok].T @ y[ok]
    left = y[ok] - x[ok] @ coef
    variance = left @ left / (ok.sum() - x.shape[1])
    total = x[win].sum(axis=0)
    error = np.sqrt(variance * (win.sum() + total @ inverse @ total))
    return float((y[win] - x[win] @ coef).sum()), float(error)


def cell(pair: tuple[float, float] | None) -> dict | None:
    if pair is None:
        return None
    value, error = pair
    return {"percent": plain(100 * value), "standard_error": plain(100 * error),
            "t": plain(value / error) if error > 0 else None}


def rank_link(table: pd.DataFrame, effect: pd.Series, est: np.ndarray, win: np.ndarray
              ) -> dict | None:
    """Rank correlation of estimate and abnormal return, next to its spread on ordinary days."""
    names = [t for t in table.columns if t in effect.index and np.isfinite(effect[t])]
    size = int(win.sum())
    moved = table[names]
    now = moved[win].sum(skipna=False).dropna()
    if len(now) < 30 or effect[now.index].nunique() < 3:
        return None
    ranks = effect[now.index].rank()
    observed = ranks.corr(now.rank())
    # The same number for every window of this length before the event, with no event in it.
    past = moved.loc[est, now.index].rolling(size).sum().iloc[size - 1 :].dropna(how="any", axis=1)
    normal = None
    if size <= 20 and len(past) >= 100:
        z = past.rank(axis=1)
        z = z.sub(z.mean(axis=1), axis=0)
        r = effect[past.columns].rank()
        r = r - r.mean()
        normal = ((z @ r) / np.sqrt((z**2).sum(axis=1) * (r @ r))).std()
    return {"rank_correlation": plain(observed), "stocks": len(now),
            "ordinary_spread": plain(normal),
            "z": plain(observed / normal) if normal else None}


def study(panel: Panel, stamp: str, direction: dict[str, int], effect: pd.Series | None = None
          ) -> dict:
    """`direction`: ticker -> +1 (should gain) or -1 (should lose). `effect`: estimate per stock.

    Group numbers are in the expected direction: above zero means prices moved as expected.
    """
    i = day_zero(panel.days, stamp)
    last = panel.days[-1]
    if i >= len(panel.days) or i < EST_LAST + EST_MIN or pd.Timestamp(stamp[:10]) < panel.days[0]:
        return {"status": "no prices for this date"}
    everyone = sorted(set(direction) | (set(effect.index) if effect is not None else set()))
    table = abnormal(panel, i, everyone)
    group = [t for t in direction if t in table]
    out = {"status": "ok", "day_zero": panel.days[i].date().isoformat(),
           "prices_until": last.date().isoformat(), "stocks_used": len(group),
           "stocks_without_history": sorted(set(direction) - set(group))}
    if len(group) < MIN_STOCKS:
        return out | {"status": "too few stocks with prices"}
    offset = np.arange(len(table)) + panel.days.get_loc(table.index[0]) - i
    est = offset <= -EST_LAST
    returns = panel.returns.loc[table.index]
    market = returns["SPY"]
    sign = pd.Series(direction)[group]
    signed = (returns[group] * sign).mean(axis=1, skipna=True)
    # Sector funds that did not exist yet leave a gap; those stocks drop out of this one measure.
    fund = {t: panel.sectors.get(t) for t in group}
    relative = pd.DataFrame({t: (returns[t] - returns[f]) * sign[t] for t, f in fund.items()
                             if f in returns})
    relative = relative.mean(axis=1, skipna=True) if len(relative.columns) else None
    volume = panel.volume.loc[table.index, group].where(lambda v: v > 0)
    usual_volume = volume[est].median()
    usual_swing = table.loc[est, group].std()

    before = {}
    for name, days in {"20_days": 20, "5_days": 5}.items():
        win = (offset >= -days) & (offset < 0)
        before[name] = cell(group_sum(signed, market, est, win))
    drift = before["20_days"]
    moving = None
    if drift and drift["t"] is not None:
        moving = ("yes, in the expected direction" if drift["t"] >= MOVED else
                  "yes, in the opposite direction" if drift["t"] <= -MOVED else "no")
    windows = []
    for days in WINDOWS:
        win = (offset >= 0) & (offset < days)
        if win.sum() < days:
            windows.append({"days": days, "status": "not enough days yet"})
            continue
        row = {"days": days, "status": "ok", "market_percent":
               plain(100 * ((1 + market[win]).prod() - 1)),
               "group": cell(group_sum(signed, market, est, win)),
               "group_against_sector": None if relative is None else
               cell(group_sum(relative, None, est, win))}
        for side, want in {"expected_losers": -1, "expected_gainers": 1}.items():
            part = [t for t in group if sign[t] == want]
            got = (cell(group_sum(returns[part].mean(axis=1, skipna=True), market, est, win))
                   if part else None)
            row[side] = got and got | {"stocks": len(part)}
        row["swing_ratio"] = plain((np.sqrt((table.loc[win, group] ** 2).mean())
                                    / usual_swing).median())
        row["volume_ratio"] = plain((volume[win].mean() / usual_volume).median())
        row["all_stocks"] = None if effect is None else rank_link(table, effect, est, win)
        windows.append(row)
    out |= {"before": before, "already_moving_before": moving, "windows": windows}
    out["stocks"] = [
        {"ticker": t, "expected": "gain" if sign[t] > 0 else "loss",
         "estimate_percent_of_revenue":
             None if effect is None or t not in effect else plain(effect[t], 3),
         "abnormal_percent": {str(w["days"]): plain(100 * table.loc[
             (offset >= 0) & (offset < w["days"]), t].sum(skipna=False))
             for w in windows if w["status"] == "ok"},
         "before_20_days_percent": plain(100 * table.loc[(offset >= -20) & (offset < 0), t].sum())}
        for t in group]
    return out


def commodities(series: pd.DataFrame | None, stamp: str) -> list[dict]:
    """Moves from the last price before the event. Monthly prices: from the month before it."""
    if series is None:
        return []
    day, out = pd.Timestamp(stamp[:10]), []
    for names, monthly in ((DAILY, False), (MONTHLY, True)):
        for key, name in names.items():
            values = series[series["series_id"] == key].set_index("date")["value"]
            values.index = pd.to_datetime(values.index)
            start = day.replace(day=1) if monthly else day
            old, new = values[values.index < start], values[values.index >= start]
            if old.empty or old.iloc[-1] <= 0 or (start - old.index[-1]).days > 40:
                continue
            steps = [1, 3] if monthly else [1, 5, 20, 60]
            out.append({"series_id": key, "name": name, "steps": "months" if monthly else "days",
                        "percent": {str(k): plain(100 * (new.iloc[k - 1] / old.iloc[-1] - 1), 1)
                                    for k in steps if len(new) >= k}})
    return out


# ---------------------------------------------------------------- all events


def estimates(file: Path) -> tuple[pd.Series, str]:
    """Central estimate per stock in percent of revenue: effect on profit, else sales at risk."""
    table = pd.read_csv(file, keep_default_na=False, na_values=[""]).set_index("ticker")
    profit = table["profit_effect_central_pct_revenue"].astype(float)
    if (profit.fillna(0) != 0).any():
        return profit, "effect on yearly profit, percent of revenue"
    sales = table["sales_at_risk_central_pct_revenue"].astype(float)
    return -sales, "yearly sales at risk, percent of revenue, shown as a loss"


def exposed(effect: pd.Series, top: int = TOP) -> dict[str, int]:
    hit = effect[effect.fillna(0) != 0]
    hit = hit.reindex(hit.abs().sort_values(ascending=False, kind="stable").index)[:top]
    return {t: int(np.sign(v)) for t, v in hit.items()}


def source(entry: dict, shock: dict) -> dict:
    host = urlparse(entry["url"]).netloc.removeprefix("www.")
    return {"url": entry["url"], "publisher": host, "title": entry.get("what it shows"),
            "published_at": None, "retrieved_at": shock.get("as_of"),
            "official": host.endswith((".gov", ".europa.eu", ".gc.ca", ".gov.cn")),
            "language": None}


def closed(shock: dict) -> bool:
    """China-only events from 2025 on would use up the study's locked hold-out (study/PLAN.md)."""
    places = {c for channel in shock["channels"] for c in channel.get("countries", [])}
    return bool(places) and places <= {"CN", "HK", "MO"} and (
        pd.Timestamp(shock["first_public"][:10]) >= HOLDOUT)


def reading(result: dict) -> str | None:
    """One plain sentence, from the 5-day window only, so that no window is picked afterwards."""
    if result["status"] != "ok":
        return None
    row = next(w for w in result["windows"] if w["days"] == 5)
    group = row.get("group")
    if not group or group["t"] is None:
        return None
    if abs(group["t"]) < MOVED:
        return "In the first 5 days the group did not move more than it normally does."
    side = "in the direction we expected" if group["t"] > 0 else "against what we expected"
    return (f"In the first 5 days the group moved {abs(group['percent']):.1f}% {side}, after "
            "taking out the market. That is more than normal.")


def site(data: Path, shocks: Path, kgi: Path = KGI, live: Path = LIVE) -> dict:
    panel = load_panel(kgi, live)
    path = data / "series.parquet"
    series = latest(pd.read_parquet(path)) if path.exists() else None
    files = [json.loads(f.read_text()) for f in sorted(shocks.glob("*.json"))]
    events = []
    for shock in files:
        results = kgi / f"impact/results/{shock['id']}.csv"
        if not results.exists():
            continue
        stamp = shock["first_public"]
        if shock["id"] in AFTER_CLOSE:
            stamp = f"{stamp[:10]}T17:00:00-04:00"
        record = {"event_id": shock["id"], "title": shock["title"], "first_public":
                  shock["first_public"], "after_close": shock["id"] in AFTER_CLOSE or None,
                  "evidence_class": "inference", "label": LABEL}
        if closed(shock):
            record |= {"status": "held back", "reason":
                       "This event is about China only. Its prices from 2025 on are kept unseen "
                       "for the final test in study/PLAN.md."}
        else:
            effect, basis = estimates(results)
            result = study(panel, stamp, exposed(effect), effect)
            near = [o["id"] for o in files if o["id"] != shock["id"] and abs(
                (pd.Timestamp(o["first_public"][:10]) - pd.Timestamp(stamp[:10])).days) <= 28]
            record |= {"estimate": basis, **result, "reading": reading(result),
                       "commodities": commodities(series, stamp), "other_events_within_4_weeks": near}
        record["sources"] = [source(s, shock) for s in shock["sources"]]
        if shock["id"] in AFTER_CLOSE:
            record["time_source"] = AFTER_CLOSE[shock["id"]]
        events.append(record)
    out = {
        "generated_at": utcnow(), "label": LABEL, "events": events,
        "prices_until": panel.days[-1].date().isoformat(),
        "limits": [
            ("Most events have a date but no hour. News after the close moves prices a day later, so "
            "the 1-day number can miss it."),
            "Other news fell in the same days. These numbers cannot separate it.",
            "Many events and windows are shown. About 1 in 20 looks unusual by chance alone.",
            ("Only today's S&P 500 companies are measured. Companies that left are missing, so "
            "losses can look smaller than they were."),
            ("The company figures behind the estimates are recent. For older events they were not "
            "known on the day."),
            ("The normal range comes from calmer days before the event. In a market panic it is too "
            "narrow, so a move looks more unusual than it is."),
        ],
    }
    replace_file(data / "site/reactions.json", lambda p: p.write_text(
        json.dumps(out, ensure_ascii=False, separators=(",", ":"), allow_nan=False) + "\n"))
    return out


def main() -> None:
    parser = argparse.ArgumentParser(prog="globalintel.reactions")
    parser.add_argument("command", choices=["site", "event"])
    parser.add_argument("--data", type=Path, default=DATA)
    parser.add_argument("--shocks", type=Path, default=ROOT / "shocks")
    parser.add_argument("--date", help="first public day, or a full time with zone")
    parser.add_argument("--up", default="", help="tickers expected to gain, with commas")
    parser.add_argument("--down", default="", help="tickers expected to lose, with commas")
    args = parser.parse_args()
    if args.command == "event":
        direction = {t: s for s, names in ((1, args.up), (-1, args.down))
                     for t in names.split(",") if t}
        print(json.dumps({"label": LABEL} | study(load_panel(), args.date, direction), indent=1))
        return
    for e in site(args.data, args.shocks)["events"]:
        print(f"\n{e['event_id']}: {e['status']} {e.get('day_zero', '')} "
              f"before: {e.get('already_moving_before')}")
        for w in e.get("windows", []):
            if w["status"] == "ok":
                g, s, a = w["group"] or {}, w["group_against_sector"] or {}, w["all_stocks"] or {}
                print(f"  {w['days']:>2}d market {w['market_percent']:>6} group {g.get('percent')} "
                      f"(t {g.get('t')}) sector {s.get('percent')} (t {s.get('t')}) rank "
                      f"{a.get('rank_correlation')} (z {a.get('z')}) swing {w['swing_ratio']} "
                      f"volume {w['volume_ratio']}")


if __name__ == "__main__":
    main()
