"""How sensitive companies are to the market, and what markets did after a news event.

    uv run python -m globalintel.market_view build --data DIR             # words and ranks only
    uv run python -m globalintel.market_view build --data DIR --numbers   # percents, for own use
    uv run python -m globalintel.market_view symbols                      # what a price file needs

See docs/market-view.md. This is extra information. It is not part of any score, it does not show
that the news was the cause, and it is no forecast. No price ever leaves this module.
"""

from __future__ import annotations

import argparse
import json
from datetime import UTC, datetime, time
from functools import lru_cache
from pathlib import Path
from typing import ClassVar

import numpy as np
import pandas as pd
from pandas.tseries.holiday import (
    AbstractHolidayCalendar,
    GoodFriday,
    Holiday,
    USLaborDay,
    USMartinLutherKingJr,
    USMemorialDay,
    USPresidentsDay,
    USThanksgivingDay,
    nearest_workday,
    sunday_to_monday,
)

from globalintel.markets import DATA, latest, plain, replace_file
from globalintel.prices_daily import LIVE, NEW_YORK, read_answer
from globalintel.store import utcnow

DROP = "market_prices"  # folder in DATA with saved intraday answers, from any source
MARKET = "SPY"
FUNDS = {
    "Energy": "XLE", "Banks and finance": "XLF", "Technology": "XLK", "Health care": "XLV",
    "Industry": "XLI", "Everyday goods": "XLP", "Shops, cars and leisure": "XLY",
    "Power and water": "XLU", "Materials": "XLB", "Real estate": "XLRE",
    "Media and telecom": "XLC",
}  # fmt: skip
BASKETS = {
    "Cruise lines": ["CCL", "NCLH", "RCL"],
    "Airlines": ["DAL", "LUV", "UAL"],
    "Defence": ["GD", "HII", "LHX", "LMT", "NOC", "RTX"],
    "Chip makers": ["ADI", "AMD", "AVGO", "INTC", "KLAC", "LRCX", "AMAT", "MU", "NVDA", "QCOM",
                    "TXN"],
    "Hotels and travel booking": ["BKNG", "EXPE", "HLT", "MAR"],
}  # fmt: skip
GROUPS = {name: [fund] for name, fund in FUNDS.items()} | BASKETS
TRAVEL = ["CCL", "RCL", "NCLH", "DAL", "UAL", "LUV", "BKNG", "EXPE", "MAR", "HLT"]  # PLAN.md

FIT, ENOUGH, JUMP = 250, 200, 0.6  # sessions used, sessions needed, larger daily moves are errors
MIN_COMPANIES = 50  # a rank among fewer means little
STALE_DAYS = 90
SMALL, CLEAR = 0.80, 0.975  # shares of ordinary days, study/market_view/PLAN.md
OPEN, CLOSE, EARLY = time(9, 30), time(16, 0), time(13, 0)
EARLY_MINUTES = 30  # less trading than this after the news is too early
ROOM = pd.Timedelta(hours=2)  # the window ends at the first close with this much trading before it
FRESH = pd.Timedelta(minutes=60)  # how old a price may be and still count as "just before"
NOTE = ("Other news can be the cause. This is what prices did, not proof of a link. On about 4 of 10 "
        "ordinary days at least one group looks clear by chance.")  # results.json, size_words


# ---------------------------------------------------------------- sensitivity


def slopes(y: pd.DataFrame, x: pd.Series | pd.DataFrame
           ) -> tuple[pd.Series, pd.Series, pd.Series]:
    """Slope, intercept and standard error of each column of `y` on `x`, gaps left out."""
    if isinstance(x, pd.Series):
        x = pd.DataFrame(np.repeat(x.to_numpy()[:, None], y.shape[1], 1), y.index, y.columns)
    ok = y.notna() & x.notna()
    x, y, n = x.where(ok), y.where(ok), ok.sum()
    dx, dy = x - x.mean(), y - y.mean()
    slope = (dx * dy).sum() / (dx**2).sum()
    error = np.sqrt(((dy - slope * dx) ** 2).sum() / (n - 2) / (dx**2).sum())
    return slope, y.mean() - slope * x.mean(), error


def shrink(slope: pd.Series, error: pd.Series, centre: pd.Series | float) -> pd.Series:
    """Pull each slope towards `centre`, more so the less certain it is (Vasicek)."""
    spread = max(slope.var() - (error**2).mean(), 1e-6)
    return (slope * spread + centre * error**2) / (spread + error**2)


def daily_returns(table: pd.DataFrame) -> pd.DataFrame:
    price = table.pivot(index="date", columns="ticker", values="adj_close").sort_index()
    if MARKET not in price:
        return pd.DataFrame()
    returns = price[price[MARKET].notna()].pct_change(fill_method=None)
    return returns.where(returns.abs() < JUMP)


def rank100(values: pd.Series) -> pd.Series:
    return ((values.rank() - 1) / max(len(values) - 1, 1) * 100).round().astype(int)


def word(rank: int) -> str:
    return "low" if rank < 100 / 3 else "high" if rank > 200 / 3 else "medium"


def sensitivities(returns: pd.DataFrame, yields: pd.Series | None = None) -> dict[str, dict]:
    """Rank per company. Only factors that passed the test in study/market_view are here."""
    if len(returns) < FIT:
        return {}
    r = returns.iloc[-FIT:]
    names = [t for t in r if t != MARKET and t not in FUNDS.values()
             and r[t].notna().sum() >= ENOUGH]
    if len(names) < MIN_COMPANIES:
        return {}
    market, y = r[MARKET], r[names]
    slope, start, error = slopes(y, market)
    ranks = {"market": rank100(shrink(slope, error, slope.mean()))}
    left = y - start - np.outer(market, slope)

    def cleaned(factor: pd.Series) -> pd.Series:
        b, a, _ = slopes(factor.to_frame("x"), market)
        return factor - a["x"] - b["x"] * market

    def add(name: str, factor: pd.Series | pd.DataFrame) -> None:
        b, _, e = slopes(left, factor)
        b, e = b.dropna(), e.dropna()
        if len(b) == len(names):
            ranks[name] = rank100(shrink(b, e, b.mean()))

    calm, bold = ["XLP", "XLU", "XLV"], ["XLK", "XLY"]
    if set(calm + bold) <= set(r):
        add("calm", cleaned(r[calm].mean(axis=1) - r[bold].mean(axis=1)))
    if yields is not None:
        change = yields.reindex(r.index).diff()
        if change.notna().sum() >= ENOUGH:
            add("long_rates", cleaned(change))
    group = [t for t in TRAVEL if t in names]
    if len(group) >= 5:
        whole = left[group].mean(axis=1)
        add("travel", pd.DataFrame({t: left[[g for g in group if g != t]].mean(axis=1)
                                    if t in group else whole for t in names}))
    as_of = r.index[-1].date().isoformat()
    out = {}
    for t in names:
        rank = int(ranks["market"][t])
        out[t] = {"sensitivity": word(rank), "rank": rank, "as_of": as_of}
        more = {k: int(v[t]) for k, v in ranks.items() if k != "market"}
        if more:
            out[t]["others"] = more
    return out


# ---------------------------------------------------------------- trading hours


class Holidays(AbstractHolidayCalendar):
    rules: ClassVar = [
        Holiday("New Year", month=1, day=1, observance=sunday_to_monday),
        USMartinLutherKingJr, USPresidentsDay, GoodFriday, USMemorialDay,
        Holiday("Juneteenth", month=6, day=19, start_date="2022-01-01",
                observance=nearest_workday),
        Holiday("Independence Day", month=7, day=4, observance=nearest_workday),
        USLaborDay, USThanksgivingDay,
        Holiday("Christmas", month=12, day=25, observance=nearest_workday),
    ]  # fmt: skip


@lru_cache(maxsize=8)
def sessions(first: str, last: str) -> pd.DataFrame:
    """Opening and closing time of each session. Closures decided at short notice are not known."""
    days = pd.bdate_range(first, last).difference(Holidays().holidays(first, last))
    rows = []
    for d in days:
        thanksgiving = d.month == 11 and d.weekday() == 4 and 23 <= d.day <= 29
        early = thanksgiving or (d.month, d.day) in ((7, 3), (12, 24))
        rows.append([pd.Timestamp.combine(d.date(), t).tz_localize(NEW_YORK)
                     for t in (OPEN, EARLY if early else CLOSE)])
    return pd.DataFrame(rows, index=days, columns=["open", "close"])


def calendar(around: pd.Timestamp) -> pd.DataFrame:
    year = around.tz_convert(NEW_YORK).year
    return sessions(f"{year - 1}-12-01", f"{year + 1}-01-31")


def window(news: pd.Timestamp) -> dict:
    """Last close before the news, the session in which trading reacts, and the last session."""
    c = calendar(news)
    before = c[c["close"] <= news].iloc[-1]
    after = c[c["close"] > news]
    long = after[after["close"] - after["open"].clip(lower=news) >= ROOM]
    return {"last_close": before["close"], "last_open": before["open"], "first": after.iloc[0],
            "end": long.iloc[0]["close"], "sessions": after[after["close"] <= long.iloc[0]["close"]],
            "in_session": bool(after.iloc[0]["open"] <= news)}


# ---------------------------------------------------------------- prices from a dropped file


def read_bars(files: list[Path]) -> pd.DataFrame:
    """Prices by the moment each bar ended. One row per moment, one column per ticker.

    The form is the one that prices_daily reads. Daily bars are left out: they go to `ingest`.
    """
    rows = []
    for file in files:
        try:
            bars = read_answer(file.read_text())
            found = [(t, pd.Timestamp(b["t"]), float(b["c"])) for t, some in bars.items()
                     for b in some or []]
        except (ValueError, KeyError, TypeError, AttributeError):
            continue  # one bad file must not stop the rest
        table = pd.DataFrame(found, columns=["ticker", "at", "price"])
        if table.empty or table["at"].dt.tz is None or not (table["price"] > 0).all():
            continue
        steps = table.sort_values("at").groupby("ticker")["at"].diff()
        length = steps[steps > pd.Timedelta(0)].min()
        if pd.isna(length) or length > pd.Timedelta(hours=1):
            continue
        # A bar carries its starting time, but its price is the one at its end.
        rows.append(table.assign(at=table["at"].dt.tz_convert(UTC) + length))
    if not rows:
        return pd.DataFrame()
    table = pd.concat(rows).drop_duplicates(["at", "ticker"], keep="last")
    return table.pivot(index="at", columns="ticker", values="price").sort_index()


def last_price(bars: pd.DataFrame, at: pd.Timestamp, age: pd.Timedelta) -> pd.Series:
    part = bars[(bars.index <= at) & (bars.index > at - age)]
    return part.ffill().iloc[-1].dropna() if len(part) else pd.Series(dtype=float)


# ---------------------------------------------------------------- reaction


def usual_days(returns: pd.DataFrame, before: pd.Timestamp) -> dict[str, dict]:
    """How far each group moves against the market on ordinary days, from the year before."""
    day = before.tz_convert(NEW_YORK).tz_localize(None).normalize()
    r = returns[returns.index <= day].iloc[-FIT:]
    if len(r) < 100 or MARKET not in r:
        return {}
    m, out = r[MARKET], {}
    out[MARKET] = {"beta": 0.0, **sizes(m)}
    for name, tickers in GROUPS.items():
        have = [t for t in tickers if t in r]
        g = r[have].mean(axis=1).dropna() if have else pd.Series(dtype=float)
        if len(g) < 100:
            continue
        x = m[g.index]
        beta = float(g.cov(x) / x.var())
        out[name] = {"beta": beta, **sizes(g - x),
                     "own": sizes(g - beta * x)}
    return out


def sizes(moves: pd.Series) -> dict:
    size = moves.abs().dropna()
    return {"small": float(size.quantile(SMALL)), "clear": float(size.quantile(CLEAR))}


def size_word(move: float, usual: dict, scale: float) -> str:
    size = abs(move) / scale
    return "clear" if size > usual["clear"] else "small" if size > usual["small"] else "usual"


def judge(change: float, market: float, usual: dict, scale: float) -> str:
    """The smaller of two verdicts: against the market, and against what its own swing explains.

    Without the second, chip makers would look hit by every piece of news on a bad market day.
    """
    order = ["usual", "small", "clear"]
    words = [size_word(change - market, usual, scale),
             size_word(change - usual["beta"] * market, usual["own"], scale)]
    return min(words, key=order.index)


def moves(old: pd.Series, new: pd.Series) -> dict[str, tuple[float, int]]:
    """Change of the market and of each group. A group needs half of its members, equal weights."""
    change = (new / old - 1).dropna()
    change = change[change.abs() < JUMP]
    out = {MARKET: (float(change[MARKET]), 1)} if MARKET in change else {}
    for name, tickers in GROUPS.items():
        have = [t for t in tickers if t in change]
        if 2 * len(have) >= len(tickers):
            out[name] = (float(change[have].mean()), len(have))
    return out


def iso(at: pd.Timestamp) -> str:
    return at.tz_convert(UTC).isoformat(timespec="minutes").replace("+00:00", "Z")


def empty(state: str, text: str) -> dict:
    return {"state": state, "note": text}


def reaction(news: pd.Timestamp, returns: pd.DataFrame, bars: pd.DataFrame, now: pd.Timestamp,
             exact: bool = True, cache: dict | None = None) -> dict:
    """What groups did after `news`. `exact` is False if only the day of the news is known."""
    cache = {} if cache is None else cache  # what is usual, by last close
    w = window(news)
    trading = w["sessions"]
    limit = min(now, w["end"])
    begun = trading[trading["open"].clip(lower=news) < now]
    if begun.empty:
        return empty("market_closed", "The market has been closed since the news. "
                     f"It opens on {iso(w['first']['open'])}.") | {"opens": iso(w["first"]["open"])}
    hours = (begun["close"].clip(upper=limit) - begun["open"].clip(lower=news))
    if hours.sum() < pd.Timedelta(minutes=EARLY_MINUTES):
        return empty("too_early", "Too early: less than half an hour of trading since the news.")

    pairs, start, end, coarse = None, w["last_close"], None, False
    if not bars.empty and MARKET in bars:
        inside = pd.Series(False, bars.index)
        for _, s in begun.iterrows():
            inside |= (bars.index > max(s["open"], news)) & (bars.index <= min(s["close"], limit))
        used = bars[inside & bars[MARKET].notna()]
        # Prices before the regular opening are thin, so they are never used as the end.
        first = max(begun.iloc[0]["open"], news)
        if len(used) and used.index[-1] - first >= pd.Timedelta(minutes=EARLY_MINUTES):
            end = used.index[-1]
            new = last_price(bars[inside], end, FRESH)
            close = last_price(bars, w["last_close"], FRESH)
            just = last_price(bars, news, FRESH) if exact else pd.Series(dtype=float)
            at_close, at_news = moves(close, new), moves(just, new)
            if w["in_session"]:
                at_close = {}  # the close of the day before would mix in hours before the news
            if MARKET in at_news or MARKET in at_close:
                pairs = {name: (*at_news[name], news, at_news[MARKET][0])
                         for name in at_news if MARKET in at_news}
                if MARKET in at_close:
                    pairs |= {name: (*v, w["last_close"], at_close[MARKET][0])
                              for name, v in at_close.items() if name not in pairs}
                start = news if MARKET in at_news else w["last_close"]
    if pairs is None and len(returns):
        # Daily closes: from the last close before the news to the last finished session.
        days = [d for d, s in trading.iterrows() if s["close"] <= now and d in returns.index]
        base = w["last_close"].tz_localize(None).normalize()
        if days and base in returns.index and days == list(trading.index[: len(days)]):
            part = returns.loc[days]
            new = (1 + part).prod(skipna=False)
            got = moves(pd.Series(1.0, new.index), new)
            if MARKET in got:
                pairs = {n: (*v, w["last_close"], got[MARKET][0]) for n, v in got.items()}
                end, coarse = trading.loc[days[-1], "close"], w["in_session"]
    if pairs is None:
        return empty("no_prices", "No prices for the time after this news yet.")
    if w["last_close"] not in cache:
        cache[w["last_close"]] = usual_days(returns, w["last_close"])
    usual = cache[w["last_close"]]
    groups = []
    for name, (change, n, since, market) in pairs.items():
        if name not in usual:
            continue
        crossed = int(((trading["close"] >= since) & (trading["open"] < end)).sum())
        scale, whole = max(crossed, 1) ** 0.5, name == MARKET
        u = usual[name]
        move = change if whole else change - market
        row = {"name": "The whole market" if whole else name, "n": n,
               "change": plain(100 * change),
               "against_market": None if whole else plain(100 * move),
               "usual": plain(100 * u["small"] * scale),
               "size": size_word(change, u, scale) if whole else judge(change, market, u, scale),
               "direction": "up" if move > 0 else "down"}
        if since != start:
            row["from"] = iso(since)
        groups.append(row)
    if not groups:
        return empty("no_prices", "Not enough earlier prices to say what is usual.")
    groups[1:] = sorted(groups[1:], key=lambda g: (g["size"] != "clear", g["size"] != "small",
                                                   -abs(g["against_market"] or 0)))
    notes = [NOTE]
    if coarse:
        notes.append("Only daily prices: the hours before the news on that day are included.")
    elif start == w["last_close"] and news - start > pd.Timedelta(hours=1):
        notes.append("Counted from the last close, so all news since then is included.")
    if end < w["end"]:
        notes.append("Trading goes on. A part of a day is compared with a full usual day.")
    return {"state": "done" if end >= w["end"] else "so_far", "from": iso(start), "to": iso(end),
            "groups": groups, "note": " ".join(notes)}


def without_numbers(view: dict) -> dict:
    """What may be shown to others while the price licence does not clearly allow percents."""
    hide = {"change", "against_market", "usual"}
    events = {}
    for key, value in view["events"].items():
        r = value["reaction"]
        if "groups" in r:
            r = r | {"groups": [{k: v for k, v in g.items() if k not in hide}
                                for g in r["groups"]]}
        events[key] = {"reaction": r}
    return view | {"events": events, "numbers": False}


# ---------------------------------------------------------------- build


def build(data: Path, live: Path | None = None, now: datetime | None = None,
          numbers: bool = False) -> dict:
    """Write DATA/site/market_view.json. Percents only with `numbers`; see the terms in the doc."""
    path = live or (data.parent / "prices_live/daily.parquet")
    if live is None and not path.exists() and data == DATA:
        path = LIVE
    now = pd.Timestamp(now or datetime.now(UTC)).tz_convert(UTC)
    returns = daily_returns(pd.read_parquet(path)) if path.exists() else pd.DataFrame()
    yields = None
    if (data / "series.parquet").exists():
        s = latest(pd.read_parquet(data / "series.parquet"))
        s = s[s["series_id"] == "ust_10y"]
        if len(s):
            yields = s.assign(date=pd.to_datetime(s["date"])).set_index("date")["value"]
    today = now.tz_convert(NEW_YORK).tz_localize(None)
    fresh = len(returns) > 0 and (today - returns.index[-1]).days <= STALE_DAYS
    companies = sensitivities(returns, yields) if fresh else {}
    bars = read_bars(sorted((data / DROP).glob("*.json")))
    events, spans, cache = {}, {}, {}
    file = data / "site/events.json"
    for e in json.loads(file.read_text())["events"] if file.exists() else []:
        try:
            stamp = str(e["first_public"])
            news = pd.Timestamp(stamp)
        except (KeyError, ValueError):
            continue
        if pd.isna(news):
            continue
        # Midnight sharp nearly always means that only the day is known.
        exact = "T" in stamp and news.time() != time(0, 0)
        if news.tzinfo is None:
            news = news.tz_localize(NEW_YORK)
        if news > now:
            continue
        r = reaction(news.tz_convert(UTC), returns, bars, now, exact, cache)
        events[e["event_id"]] = {"reaction": r}
        if "groups" in r:
            key = window(news)["last_close"]
            spans.setdefault(key, []).append(e["event_id"])
    for ids in spans.values():
        for i in ids if len(ids) > 1 else []:
            r = events[i]["reaction"]
            r["other_events"] = len(ids) - 1
            r["note"] += f" {len(ids) - 1} other events on our list came in the same period."
    out = {"generated_at": utcnow(), "numbers": True, "label":
           "Extra information. Not part of the score, not proof of a cause, no forecast.",
           "prices_until": returns.index[-1].date().isoformat() if len(returns) else None,
           "companies": {t: {"reaction": v} for t, v in companies.items()}, "events": events}
    out = out if numbers else without_numbers(out)
    replace_file(data / "site/market_view.json", lambda p: p.write_text(
        json.dumps(out, ensure_ascii=False, separators=(",", ":"), allow_nan=False) + "\n"))
    return out


def symbols() -> list[str]:
    return [MARKET, *sorted({t for names in GROUPS.values() for t in names})]


def main() -> None:
    parser = argparse.ArgumentParser(prog="globalintel.market_view")
    parser.add_argument("command", choices=["build", "symbols"])
    parser.add_argument("--data", type=Path, default=DATA)
    parser.add_argument("--prices", type=Path, help="the daily table, if it is somewhere else")
    parser.add_argument("--numbers", action="store_true", help="percents too: for own use only")
    args = parser.parse_args()
    if args.command == "symbols":
        print(",".join(symbols()))
        return
    out = build(args.data, args.prices, numbers=args.numbers)
    states = pd.Series([e["reaction"]["state"] for e in out["events"].values()], dtype=object)
    print(f"{len(out['companies'])} companies, {len(out['events'])} events: "
          f"{states.value_counts().to_dict()}, prices until {out['prices_until']}")


if __name__ == "__main__":
    main()
