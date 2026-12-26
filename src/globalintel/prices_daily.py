"""Daily prices after the end of the fixed store, taken from saved Alpaca answers. docs/markets.md.

    uv run python -m globalintel.prices_daily symbols            # the lists to ask for, by batch
    uv run python -m globalintel.prices_daily ingest FILE...     # append the saved JSON answers
    uv run python -m globalintel.prices_daily check

This module never calls Alpaca. A Claude session calls the read-only tool `get_stock_bars` with
adjustment=all, and its saved answer is the input here. The table is private and lives outside the
repository, apart from the study's store, which stays closed to everything from 2025 on.
"""

from __future__ import annotations

import argparse
import json
import os
from datetime import UTC, datetime
from pathlib import Path

import pandas as pd

from globalintel.prices import ETFS

LIVE = Path("/home/user/kgi-data/prices_live/daily.parquet")
MEMBERS = Path("/home/user/kgi-data/impact/members.csv")
COLUMNS = ["date", "ticker", "adj_close", "volume", "received_at"]
NEW_YORK = "America/New_York"
BATCH = 100  # symbols in one call; 100 symbols x 20 days is 2,000 bars, the tool allows 10,000
MAX_DRIFT = 0.02  # if a stored and a new daily return differ by more, the ticker is refused


def read_answer(text: str) -> dict:
    """The `bars` of one saved answer: the plain API body, the connector's wrapper, or MCP text."""
    body = json.loads(text)
    if isinstance(body, list):  # [{"type": "text", "text": "..."}]
        body = json.loads("".join(part.get("text", "") for part in body))
    body = body.get("data", body)
    if not body.get("bars"):
        raise ValueError("no price bars in this file")
    if body.get("next_page_token"):
        raise ValueError("the answer was cut off (next_page_token): ask for fewer symbols or days")
    return body["bars"]


def to_frame(bars: dict, now: datetime | None = None) -> pd.DataFrame:
    """Finished sessions only: a bar of today counts from 16:15 New York time."""
    now = now or datetime.now(UTC)
    rows = [(b["t"], ticker, float(b["c"]), float(b["v"])) for ticker, day in bars.items()
            for b in day or []]
    out = pd.DataFrame(rows, columns=["date", "ticker", "adj_close", "volume"])
    stamp = pd.to_datetime(out["date"], utc=True).dt.tz_convert(NEW_YORK)
    out["date"] = stamp.dt.tz_localize(None).dt.normalize()
    local = pd.Timestamp(now).tz_convert(NEW_YORK)
    today = local.tz_localize(None).normalize()
    done = local.hour * 60 + local.minute >= 16 * 60 + 15
    out = out[(out["date"] <= today) if done else (out["date"] < today)]
    if (out["adj_close"] <= 0).any():
        raise ValueError("a price is not positive")
    out["received_at"] = now.isoformat(timespec="seconds")
    return out.drop_duplicates(["date", "ticker"], keep="last")[COLUMNS]


def append(stored: pd.DataFrame, new: pd.DataFrame) -> tuple[pd.DataFrame, list[str]]:
    """Add the days after each ticker's last stored day. Stored rows are never changed.

    `adjustment=all` rescales the whole past after each dividend or split. So new rows are first
    brought to the stored scale on the last day that both have. Without such a day they are refused.
    """
    parts, notes = [stored], []
    old = dict(iter(stored.groupby("ticker")))
    for ticker, rows in new.groupby("ticker"):
        rows = rows.sort_values("date")
        if ticker in old:
            have = old[ticker].set_index("date")
            both = have.index.intersection(rows["date"])
            last = have.index.max()
            if last not in both:
                if rows["date"].max() > last:
                    notes.append(f"{ticker}: refused, the answer does not include {last.date()}")
                continue
            fresh = rows.set_index("date")
            gap = (have.loc[both, "adj_close"].sort_index().pct_change()
                   - fresh.loc[both, "adj_close"].sort_index().pct_change()).abs().max()
            if gap > MAX_DRIFT:
                notes.append(f"{ticker}: refused, stored and new returns differ by {gap:.1%}")
                continue
            price = have.at[last, "adj_close"] / fresh.at[last, "adj_close"]
            volume = (have.at[last, "volume"] / fresh.at[last, "volume"]
                      if fresh.at[last, "volume"] > 0 and have.at[last, "volume"] > 0 else 1.0)
            rows = rows[rows["date"] > last]
            rows = rows.assign(adj_close=rows["adj_close"] * price, volume=rows["volume"] * volume)
        parts.append(rows)
    out = pd.concat([p for p in parts if len(p)] or [stored], ignore_index=True)
    return out.sort_values(["ticker", "date"], ignore_index=True), notes


def ingest(files: list[Path], target: Path = LIVE) -> list[str]:
    stored = pd.read_parquet(target) if target.exists() else pd.DataFrame(columns=COLUMNS)
    before, notes, answers = len(stored), [], []
    for file in files:
        try:
            new = to_frame(read_answer(file.read_text()))
        except (ValueError, KeyError, TypeError) as error:  # one bad file must not stop the rest
            notes.append(f"{file.name}: skipped, {error}")
            continue
        if len(new):
            answers.append(new)
    for new in sorted(answers, key=lambda a: a["date"].min()):  # oldest first, whatever the names
        stored, more = append(stored, new)
        notes += more
    target.parent.mkdir(parents=True, exist_ok=True)
    temporary = target.with_suffix(".tmp")
    stored.to_parquet(temporary, index=False)
    os.replace(temporary, target)
    notes.append(f"{len(stored) - before:,} rows added, {len(stored):,} stored")
    return notes


def symbols(members: Path = MEMBERS) -> list[str]:
    listed = pd.read_csv(members, keep_default_na=False)["Symbol"]
    return ETFS + sorted(set(listed) - set(ETFS))


def check(target: Path = LIVE) -> str:
    table = pd.read_parquet(target)
    last = table.groupby("ticker")["date"].max()
    newest = last.max()
    behind = last[last < newest]
    sessions = table[table["ticker"] == "SPY"]["date"]
    count = table.groupby("ticker").size()
    short = count[count < len(sessions)]
    moves = table.groupby("ticker")["adj_close"].pct_change()
    big = table[moves.abs() > 0.4].assign(move=moves.round(3))
    missing = sorted(set(symbols()) - set(count.index)) if MEMBERS.exists() else []
    return "\n".join([
        f"{len(table):,} rows, {len(last)} tickers, {len(sessions)} sessions, last {newest.date()}",
        f"not at the last day: {behind.dt.date.astype(str).to_dict()}",
        f"fewer days than SPY: {short.to_dict()}", f"members without prices: {missing}",
        "daily moves above 40%:", big[["date", "ticker", "move"]].to_string(index=False)])


def main() -> None:
    parser = argparse.ArgumentParser(prog="globalintel.prices_daily")
    parser.add_argument("command", choices=["symbols", "ingest", "check"])
    parser.add_argument("files", nargs="*", type=Path)
    parser.add_argument("--out", type=Path, default=LIVE)
    args = parser.parse_args()
    if args.command == "symbols":
        if args.out.exists():
            last = pd.read_parquet(args.out, columns=["date"])["date"].max()
            print(f"start={last.date()} (the last stored day, which must be in the answer)")
        names = symbols()
        for i in range(0, len(names), BATCH):
            print(",".join(names[i : i + BATCH]))
    elif args.command == "ingest":
        print("\n".join(ingest(args.files, args.out)))
    else:
        print(check(args.out))


if __name__ == "__main__":
    main()
