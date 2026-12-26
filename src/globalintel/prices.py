"""Free daily prices and point-in-time S&P 500 membership, 2015-2024. See docs/prices.md.

    uv run python -m globalintel.prices build     # download pinned inputs, write the two tables
    uv run python -m globalintel.prices check     # coverage, missing members, suspicious rows

Everything from HOLDOUT on is dropped before anything is written. `close` and `adj_close` are
also freed of splits and dividends that happened after it, so no level hints at the hold-out.
"""

from __future__ import annotations

import argparse
import hashlib
import io
import re
import tempfile
from collections.abc import Iterable
from pathlib import Path

import httpx
import numpy as np
import pandas as pd
import pyarrow.parquet as pq

FIRST = pd.Timestamp("2015-01-01")
HOLDOUT = pd.Timestamp("2025-01-01")  # locked: nothing dated here or later is stored
FAR = pd.Timestamp("2100-01-01")
DATA = Path("/home/user/kgi-data/prices")

SNAPSHOT = "https://github.com/Johnbrick123/sp500-data/releases/download/snapshot-2026-12/"
FJA = "https://raw.githubusercontent.com/fja05680/sp500/6dbde3d1160add8a45ce407d226929854229f8c9/"
INPUTS = {  # name: (url, sha256)
    "prices.parquet": (
        SNAPSHOT + "prices.parquet",
        "d078a56d7b1c36ebe5119023adc65dbce778eabf29304529607d8be417e6b395",
    ),
    "membership_intervals.parquet": (
        SNAPSHOT + "membership_intervals.parquet",
        "c6397dfba383aa5eee97caaf6bed2f4a84d6f94224c1988915651086fbe8dd9a",
    ),
    "intervals.csv": (
        FJA + "S%26P%20500%20Ticker%20Intervals.csv",
        "d07aeb03c410cf039c2e08ed640a467bbb39488a0cc916a31b9865d3aa6f6aff",
    ),
    "changes.csv": (
        FJA + "inputs/sp500_changes.csv",
        "0ae3863c8e10aa317055adc2ea33ef05c187d5880d5ce35ae4318f584fd162f6",
    ),
}
ETFS = ["SPY", "XLB", "XLC", "XLE", "XLF", "XLI", "XLK", "XLP", "XLRE", "XLU", "XLV", "XLY"]

# CRSP is a paid product. Its rows reached the snapshot through a re-upload whose "MIT" label the
# uploader had no evident right to give, so they are not used.
EXCLUDED_SOURCES = {"crsp"}
SPLIT_ADJUSTED = {"yahoo", "kaggle"}  # sources whose `close` is already divided by later splits

# Listed ticker -> price key, where following renames is not enough: the ticker was reused, or the
# price series sits under a successor's ticker. (listed ticker, valid before this date, key)
KEYS: list[tuple[str, str, str]] = [
    ("ACE", "2016-01-15", "CB"), ("CB", "2016-01-15", "CB-201601"), ("CB", "2100-01-01", "CB"),
    ("ACT", "2015-06-15", "AGN"), ("AGN", "2015-03-23", "AGN-201503"), ("AGN", "2100-01-01", "AGN"),
    ("ADS", "2020-06-22", "BFH"), ("CSC", "2015-12-01", "DXC"), ("DISCA", "2022-04-11", "WBD"),
    ("DOW", "2017-09-01", "DOW-201708"), ("DOW", "2100-01-01", "DOW"), ("DPS", "2018-07-02", "KDP"),
    ("FOX", "2019-03-19", "FOX-201903"), ("FOX", "2100-01-01", "FOX"),
    ("FOXA", "2019-03-19", "FOXA-201903"), ("FOXA", "2100-01-01", "FOXA"),
    ("TFCF", "2019-03-20", "FOX-201903"), ("TFCFA", "2019-03-20", "FOXA-201903"),
    ("FTI", "2017-01-17", "FTI-201701"), ("FTI", "2100-01-01", "FTI"),
    ("GPS", "2022-02-03", "GAP"), ("HFC", "2021-06-04", "DINO"),
    ("IR", "2020-03-03", "TT"), ("IR", "2100-01-01", "IR"),
    ("TYC", "2016-09-06", "JCI"), ("JCI", "2016-09-06", "JCI-201609"), ("JCI", "2100-01-01", "JCI"),
    ("PX", "2018-10-31", "LIN"), ("UA", "2016-12-07", "UAA"), ("UA", "2100-01-01", "UA"),
    ("UA.C", "2016-12-07", "UA"), ("WLTW", "2022-01-10", "WTW"), ("WYN", "2018-05-31", "WYND"),
    ("YHOO", "2017-06-19", "AABA"),
]  # fmt: skip


# First real trading day in the US; before it the series is a thin over-the-counter foreign line.
LISTED_FROM = {"AMCR": "2019-06-11", "SW": "2024-07-08"}
MAX_GAP_DAYS = 45  # a longer hole splits a series; only the piece from the membership is kept


def dotted(key: str) -> str:
    """BRK-B -> BRK.B; a dead company's key keeps its suffix: CB-201601."""
    return key if re.search(r"-\d{6}$", key) else key.replace("-", ".")


def base(key: str) -> str:
    """The listed ticker a key began as: CB-201601 -> CB, BRK-B -> BRK.B."""
    return re.sub(r"-\d{6}$", "", key).replace("-", ".")


# ---------------------------------------------------------------- membership


def rename_chain(ticker: str, end: pd.Timestamp, changes: pd.DataFrame) -> list[str]:
    """The ticker and every ticker it was later renamed to."""
    renames = changes[(changes.reason == "rename") & (changes.action == "add")]
    removed = changes[changes.action == "remove"]
    chain = [ticker]
    while True:
        step = renames[(renames.related == chain[-1]) & (renames.date == end)]
        if step.empty:
            return chain
        chain.append(step.ticker.iloc[0])
        later = removed[(removed.ticker == chain[-1]) & (removed.date > end)].date
        if later.empty:
            return chain
        end = later.min()


def build_members(
    intervals: pd.DataFrame, changes: pd.DataFrame, key_spans: pd.DataFrame
) -> pd.DataFrame:
    """One row per listed ticker and price key: `ticker` joins daily.parquet, end is exclusive."""
    spans = key_spans.assign(end=key_spans.end.fillna(FAR), base=key_spans.ticker.map(base))
    rows = []
    for r in intervals.itertuples():
        start, end = r.start_date, FAR if pd.isna(r.end_date) else r.end_date
        if start >= HOLDOUT or end <= FIRST:
            continue
        lo = max(start, FIRST)
        cuts = [(pd.Timestamp(until), key) for t, until, key in KEYS if t == r.ticker]
        if not cuts:
            chain = rename_chain(r.ticker, end, changes)
            hit = spans[
                spans.base.isin(chain) & (spans.start < min(end, HOLDOUT)) & (spans.end > lo)
            ].ticker.unique()
            if len(hit) != 1:
                raise ValueError(f"{r.ticker} {start.date()}: keys {list(hit)}; add it to KEYS")
            cuts = [(FAR, hit[0])]
        for until, key in cuts:
            hi = min(end, until, HOLDOUT)
            if lo < hi:
                rows.append((key, lo, hi, r.ticker, r.company))
                lo = hi
        if lo < min(end, HOLDOUT):
            raise ValueError(f"{r.ticker}: KEYS does not cover {lo.date()}")
    out = pd.DataFrame(rows, columns=["ticker", "start", "end", "listed_as", "company"])
    return out.sort_values(["ticker", "start"], ignore_index=True)


# ---------------------------------------------------------------- prices


def tidy_prices(raw: pd.DataFrame) -> pd.DataFrame:
    """Snapshot rows (all dates) -> date, ticker, adj_close, close, volume, source before HOLDOUT.

    close and volume become as traded: split-adjusted sources are multiplied back by every later
    split. adj_close is rescaled to equal close on the ticker's last stored day.
    """
    df = raw.sort_values(["ticker", "date"], ignore_index=True)
    split = df.stock_splits.fillna(0).where(lambda s: s > 0, 1.0)
    grouped = split.groupby(df.ticker)
    later = grouped.transform("prod") / grouped.cumprod()
    # A patched row inside a series follows the convention of the series it sits in.
    host = df.source.where(~df.source.str.contains("patch|splice")).groupby(df.ticker)
    host = host.ffill().fillna(df.source.groupby(df.ticker).bfill())
    host = host.where(~host.str.contains("patch|splice"), "yahoo")
    factor = later.where(host.isin(SPLIT_ADJUSTED), 1.0)
    df["close"] = df.close * factor
    df["volume"] = df.volume / factor
    df = df[(df.date >= FIRST) & (df.date < HOLDOUT) & ~df.source.isin(EXCLUDED_SOURCES)]
    last = df.groupby("ticker")[["close", "adj_close"]].transform("last")
    df = df.assign(adj_close=df.adj_close * last.close / last.adj_close)
    return df[["date", "ticker", "adj_close", "close", "volume", "source"]].reset_index(drop=True)


def drop_detached(daily: pd.DataFrame, members: pd.DataFrame) -> pd.DataFrame:
    """Drop rows from before a US listing, and pieces cut off by a long hole and never in the index.

    Such pieces are another company's bars under a reused ticker, or a stray archive month."""
    first = pd.to_datetime(daily.ticker.map(LISTED_FROM))
    daily = daily[first.isna() | (daily.date >= first)].reset_index(drop=True)
    gap = daily.groupby("ticker").date.diff().dt.days > MAX_GAP_DAYS
    piece = gap.groupby(daily.ticker).cumsum()
    keep = pd.Series(True, index=daily.index)
    for ticker in daily.ticker[gap].unique():
        spells = members[members.ticker == ticker]
        rows = daily.index[daily.ticker == ticker]
        for _, part in daily.loc[rows].groupby(piece[rows]):
            lo, hi = part.date.min(), part.date.max()
            if not ((spells.start <= hi) & (spells.end > lo)).any():
                keep[part.index] = False
    return daily[keep].reset_index(drop=True)


def final_tickers(members: pd.DataFrame) -> dict[str, str]:
    """key -> the ticker in use on the last day before HOLDOUT, where a later rename moved the key."""
    last = members[members.end == HOLDOUT]
    return {k: t for k, t in zip(last.ticker, last.listed_as, strict=True) if k != t}


def key_for(members: pd.DataFrame, listed: str, day: str | pd.Timestamp) -> str | None:
    """The daily.parquet ticker of the index member that traded as `listed` on `day`."""
    day = pd.Timestamp(day)
    hit = members[(members.listed_as == listed) & (members.start <= day) & (members.end > day)]
    return None if hit.empty else hit.ticker.iloc[0]


def merge_fill(daily: pd.DataFrame, fill: pd.DataFrame | None) -> pd.DataFrame:
    """Add whole missing tickers from the optional Alpaca file. Existing tickers are untouched."""
    if fill is not None:
        fill = fill[(fill.date < HOLDOUT) & ~fill.ticker.isin(daily.ticker.unique())]
        daily = pd.concat([daily, fill[daily.columns]])
    return daily.sort_values(["ticker", "date"], ignore_index=True)


# ---------------------------------------------------------------- checks


def member_days(members: pd.DataFrame, sessions: Iterable[pd.Timestamp]) -> pd.DataFrame:
    days = pd.DatetimeIndex(sessions)
    parts = [
        pd.DataFrame({"date": days[(days >= m.start) & (days < m.end)], "ticker": m.ticker})
        for m in members.itertuples()
    ]
    return pd.concat(parts, ignore_index=True).drop_duplicates()


def coverage(daily: pd.DataFrame, members: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame]:
    """(member-days and share priced by year, member-days without a price by ticker)."""
    need = member_days(members, daily[daily.ticker == "SPY"].date)
    got = need.merge(daily[["date", "ticker", "adj_close"]], how="left", on=["date", "ticker"])
    got["priced"] = got.adj_close.notna()
    by_year = got.groupby(got.date.dt.year).priced.agg(member_days="size", priced="mean")
    gaps = got[~got.priced].groupby("ticker").date.agg(days="size", first="min", last="max")
    return by_year, gaps


def suspicious(daily: pd.DataFrame, stale_run: int = 4) -> tuple[pd.DataFrame, pd.DataFrame]:
    """(days whose adjusted and raw returns or sizes look like a split error, stale-price runs)."""
    df = daily.sort_values(["ticker", "date"])
    g = df.groupby("ticker")
    df = df.assign(ret=g.adj_close.pct_change(), raw_ret=g.close.pct_change())
    ratio = 1 + df.ret
    splits = np.array([2, 3, 4, 5, 7, 8, 10, 15, 20, 1.5])
    near = np.min(np.abs(np.log(ratio.to_numpy()[:, None]) - np.log(np.r_[splits, 1 / splits])), 1)
    jumps = df[(near < 0.03) & (df.ret.abs() > 0.3) | (df.ret.abs() > 0.5)]
    run = (df.close != g.close.shift()).cumsum()
    size = df.groupby(["ticker", run]).date.agg(n="size", first="min", last="max")
    stale = size[size.n >= stale_run].reset_index("ticker").reset_index(drop=True)
    return jumps, stale


# ---------------------------------------------------------------- commands


def download(name: str, folder: Path) -> Path:
    url, want = INPUTS[name]
    path, digest = folder / name, hashlib.sha256()
    with httpx.stream("GET", url, follow_redirects=True, timeout=120) as response:
        response.raise_for_status()
        with path.open("wb") as fh:
            for block in response.iter_bytes():
                digest.update(block)
                fh.write(block)
    if digest.hexdigest() != want:
        raise ValueError(f"{name}: sha256 {digest.hexdigest()}, expected {want}")
    return path


def build(data: Path = DATA) -> None:
    data.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="kgi-prices-") as tmp:  # holds hold-out rows: deleted
        files = {name: download(name, Path(tmp)) for name in INPUTS}
        members = build_members(
            pd.read_csv(files["intervals.csv"], parse_dates=["start_date", "end_date"]),
            pd.read_csv(files["changes.csv"], parse_dates=["date"]),
            pq.read_table(files["membership_intervals.parquet"]).to_pandas(),
        )
        keep = sorted(set(members.ticker) | set(ETFS))
        columns = ["date", "ticker", "close", "volume", "adj_close", "stock_splits", "source"]
        raw = pq.read_table(
            files["prices.parquet"], columns=columns,
            filters=[("ticker", "in", keep), ("date", ">=", FIRST)],
        ).to_pandas()  # fmt: skip
    daily = tidy_prices(raw)
    del raw
    fill = data / "alpaca_fill.parquet"
    daily["ticker"] = daily.ticker.map(dotted)
    members["ticker"] = members.ticker.map(dotted)
    names = final_tickers(members)
    if set(names.values()) & set(members.ticker):
        raise ValueError("a final ticker is already another company's key")
    daily["ticker"] = daily.ticker.replace(names)
    members["ticker"] = members.ticker.replace(names)
    members = members.sort_values(["ticker", "start"], ignore_index=True)
    daily = drop_detached(daily, members)
    daily = merge_fill(daily, pd.read_parquet(fill) if fill.exists() else None)
    if daily.duplicated(["date", "ticker"]).any():
        raise ValueError("duplicate date and ticker")
    if not (daily.date.max() < HOLDOUT and (daily.adj_close > 0).all() and (daily.close > 0).all()):
        raise ValueError("a price is not positive, or a row is in the hold-out")
    daily.to_parquet(data / "daily.parquet", index=False)
    members.to_parquet(data / "members.parquet", index=False)
    print(f"{len(daily):,} rows, {daily.ticker.nunique()} tickers; {len(members)} member periods")


def check(data: Path = DATA) -> str:
    daily = pd.read_parquet(data / "daily.parquet")
    members = pd.read_parquet(data / "members.parquet")
    by_year, gaps = coverage(daily, members)
    jumps, stale = suspicious(daily)
    out = io.StringIO()
    for title, table in {
        "coverage by year": by_year, "members without a price": gaps,
        "large or split-like moves": jumps.drop(columns="volume"), "stale runs": stale,
        "rows by source": daily.source.value_counts().to_frame(),
    }.items():  # fmt: skip
        out.write(f"\n== {title} ({len(table)})\n{table.to_string()}\n")
    return out.getvalue()


def main() -> None:
    parser = argparse.ArgumentParser(prog="globalintel.prices")
    parser.add_argument("command", choices=["build", "check"])
    parser.add_argument("--data", type=Path, default=DATA)
    args = parser.parse_args()
    if args.command == "build":
        build(args.data)
    print(check(args.data))


if __name__ == "__main__":
    main()
