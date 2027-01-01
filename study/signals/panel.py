"""One row per month and member with the signs of PLAN.md, known at the close of that day, and what came next.

    python study/signals/panel.py FOLDER [--final]     # FOLDER/panel.parquet; --final: FOLDER/panel_final.parquet
"""

import glob
import gzip
import json
import re
import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np
import pandas as pd
import pyarrow.parquet as pq

HOME = Path("/home/user/kgi-data")
LOCK = pd.Timestamp("2025-01-01")
FLOWS = ("sales", "gross", "cost", "operating", "profit", "cash_flow")
STOCKS = ("assets", "equity")


def prices(folder: Path, final: bool) -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    """Returns-ready price, split-adjusted close (both sessions x ticker), splits still to come, members."""
    members = pd.read_parquet(folder / "snap/membership_intervals.parquet")
    keep = sorted(set(members[members["end"].isna() | (members["end"] > "2010-01-01")]["ticker"]) | {"SPY"})
    where = [("ticker", "in", keep), ("date", ">=", pd.Timestamp("2009-01-01"))]
    if not final:
        where.append(("date", "<", LOCK))
    raw = pq.read_table(folder / "snap/prices.parquet", filters=where,
                        columns=["date", "ticker", "close", "adj_close", "stock_splits", "source"]).to_pandas()
    raw = raw[raw["source"] != "crsp"].drop_duplicates(["date", "ticker"], keep="last")
    full = raw.pivot(index="date", columns="ticker", values="adj_close").sort_index()
    full = full[full["SPY"].notna()]
    splits = raw.pivot(index="date", columns="ticker", values="stock_splits").reindex(full.index)
    splits = splits.where(splits > 0, 1.0).fillna(1.0)
    close = raw.pivot(index="date", columns="ticker", values="close").reindex(full.index)
    other = raw[raw["source"].isin(["tiingo", "wiki"])].groupby("ticker").size() > 250
    traded = [t for t in other.index[other] if t in close]  # these sources store the price as traded
    later = splits.iloc[::-1].cumprod().iloc[::-1].shift(-1).fillna(1.0)
    close[traded] = close[traded] / later[traded]
    return full, close, later, members


def moved_firms() -> dict[int, int]:
    """New CIK -> the one before it, for companies that filed under a new number later (Exxon Mobil)."""
    past = pd.read_csv(HOME / "exposures/universe.csv").dropna(subset=["cik"])
    past = past[past["end"].isna()]
    old = {str(t).replace(".", "-"): int(c) for t, c in zip(past["ticker"], past["cik"], strict=True)}
    now = pd.read_csv(HOME / "impact/members.csv")
    return {int(c): old[k] for t, c in zip(now["Symbol"], now["CIK"], strict=True)
            if (k := str(t).replace(".", "-")) in old and old[k] != int(c)}


def match(members: pd.DataFrame) -> dict[str, int]:
    past = pd.read_csv(HOME / "exposures/universe.csv").dropna(subset=["cik"])
    now = pd.read_csv(HOME / "impact/members.csv")
    table = {str(t).replace(".", "-"): int(c) for t, c in zip(past["ticker"], past["cik"], strict=True)}
    table |= {str(t).replace(".", "-"): int(c) for t, c in zip(past["company"], past["cik"], strict=True)}
    today = {str(t).replace(".", "-"): int(c) for t, c in zip(now["Symbol"], now["CIK"], strict=True)}
    out = {}
    for ticker in members["ticker"].unique():
        bare = re.sub(r"-\d{6}$", "", ticker)
        if ticker in today or ticker in table:
            out[ticker] = today.get(ticker, table.get(ticker))
        elif bare != ticker and bare in table and bare not in today:  # a dead ticker used by nobody since
            out[ticker] = table[bare]
    return out


def last_year(facts: pd.DataFrame, day: pd.Timestamp) -> tuple[float, pd.Timestamp] | None:
    """Sum of the last twelve months: a full year, or year + part of this year - same part of last year."""
    newest = facts["end"].max()
    if (day - newest).days > 200:
        return None
    rows = facts[facts["end"] == newest]
    full = rows[rows["days"].between(350, 380)]
    if len(full):
        return full["value"].iloc[-1], newest
    part = rows[rows["days"] < 300].sort_values("days")
    if part.empty:
        return None
    part = part.iloc[-1]
    year = facts[facts["days"].between(350, 380) & ((facts["end"] - part["start"]).dt.days.abs() <= 10)]
    same = facts[((facts["end"] - (newest - pd.Timedelta(days=365))).dt.days.abs() <= 10)
                 & ((facts["days"] - part["days"]).abs() <= 10)]
    if year.empty or same.empty:
        return None
    return year["value"].iloc[-1] + part["value"] - same["value"].iloc[-1], newest


def quarters(facts: pd.DataFrame) -> pd.Series:
    """Profit of each quarter; the fourth is the year less the three before it."""
    short = facts[facts["days"].between(75, 105)].groupby("end")["value"].last()
    for end, start, value in facts[facts["days"].between(350, 380)][["end", "start", "value"]].to_numpy():
        if end not in short.index:
            inside = short[(short.index > start) & (short.index < end)]
            if len(inside) == 3:
                short.loc[end] = value - inside.sum()
    return short.sort_index()


def at(day: pd.Timestamp, known: dict[str, pd.DataFrame]) -> dict:
    """The figures that stand after the filings up to `day`."""
    row = {}
    for name in FLOWS:
        found = last_year(known[name], day) if len(known[name]) else None
        row[name] = found[0] if found else np.nan
    if np.isnan(row["gross"]):
        row["gross"] = row["sales"] - row["cost"]
    for name in STOCKS:
        held = known[name].groupby("end")["value"].last() if len(known[name]) else pd.Series(dtype=float)
        row[name] = row[name + "_ago"] = np.nan
        if len(held) and (day - held.index[-1]).days <= 200:
            row[name] = held.iloc[-1]
            before = held[np.abs((held.index - (held.index[-1] - pd.Timedelta(days=365))).days) <= 20]
            row[name + "_ago"] = before.iloc[-1] if len(before) else np.nan
    row["surprise"] = np.nan
    if len(known["profit"]):
        each = quarters(known["profit"])
        gap = pd.Series({e: v - each[near[-1]] for e, v in each.items() if len(near := each.index[
            np.abs((each.index - (e - pd.Timedelta(days=365))).days) <= 12])}, dtype=float)
        if len(gap) >= 6 and (day - gap.index[-1]).days <= 200:
            spread = gap.iloc[-9:-1].std()
            row["surprise"] = gap.iloc[-1] / spread if spread > 0 else np.nan
    return row


def company(job: tuple[int, str]) -> pd.DataFrame | None:
    """One row per filing day of one company."""
    cik, path = job
    facts = pd.read_parquet(path)
    for c in ("start", "end", "filed"):
        facts[c] = pd.to_datetime(facts[c])
    facts = facts[facts["form"].str.startswith(("10-", "20-F", "40-F"))].sort_values("filed", kind="stable")
    facts["days"] = (facts["end"] - facts["start"]).dt.days + 1
    if not (facts["name"] == "profit").any():
        facts.loc[facts["name"] == "profit2", "name"] = "profit"
    groups = {n: facts[facts["name"] == n] for n in (*FLOWS, *STOCKS, "shares2", "shares")}
    out = []
    for day in sorted(facts["filed"].unique()):
        since = day - pd.Timedelta(days=365 * 4)
        known = {n: g[(g["filed"] <= day) & (g["end"] >= since)] for n, g in groups.items()}
        row = at(day, known) | {"filed": day, "cik": cik, "shares": np.nan}
        held = known["shares2"]
        held = held[held["days"].between(75, 380)]
        if held.empty:
            held = known["shares"]
        if len(held) and (day - held["end"].max()).days <= 200:
            new = held[held["end"] == held["end"].max()].iloc[-1]
            row |= {"shares": new["value"], "shares_filed": new["filed"]}
        out.append(row)
    return pd.DataFrame(out) if out else None


def accounts(folder: Path, final: bool) -> pd.DataFrame:
    jobs = [(int(Path(p).stem), p) for p in sorted(glob.glob(str(folder / "facts/*.parquet")))]
    with ProcessPoolExecutor() as pool:
        rows = pd.concat([r for r in pool.map(company, jobs, chunksize=8) if r is not None], ignore_index=True)
    for new, old in moved_firms().items():
        first = rows.loc[rows["cik"] == new, "filed"].min()
        before = rows[(rows["cik"] == old) & ~(rows["filed"] >= first)]
        rows = pd.concat([rows, before.assign(cik=new)], ignore_index=True)
    return rows if final else rows[rows["filed"] < LOCK]


def result_days() -> dict[int, list[pd.Timestamp]]:
    """Filing days of form 8-K with item 2.02, by company."""
    out: dict[int, set] = {}
    for path in glob.glob(str(HOME / "exposures/submissions/*.json.gz")):
        held = json.loads(gzip.decompress(Path(path).read_bytes()))
        held = held.get("filings", {}).get("recent", held)
        cik = int(re.search(r"CIK(\d+)", path).group(1))
        out.setdefault(cik, set()).update(
            d for d, f, i in zip(held["filingDate"], held["form"], held["items"], strict=True)
            if f == "8-K" and "2.02" in (i or ""))
    for new, old in moved_firms().items():
        out[new] = out.get(new, set()) | out.get(old, set())
    return {k: [pd.Timestamp(d) for d in sorted(v)] for k, v in out.items()}


def sectors(members: pd.DataFrame, ciks: dict[str, int]) -> dict[str, str]:
    """The sector; for companies that left, the one most common among members with the same SIC group."""
    now = pd.read_csv(HOME / "impact/members.csv")
    named = dict(zip(now["CIK"].astype(int), now["GICS Sector"], strict=True))
    sic = {}
    for path in glob.glob(str(HOME / "exposures/submissions/CIK??????????.json.gz")):
        sic[int(Path(path).name[3:13])] = str(json.loads(gzip.decompress(Path(path).read_bytes())).get("sic") or "")
    table = pd.DataFrame({"sic": [sic.get(c, "") for c in named], "sector": list(named.values())})
    usual = {n: table[table["sic"] != ""].groupby(table["sic"].str[:n])["sector"].agg(lambda s: s.mode()[0])
             for n in (4, 3, 2, 1)}
    out = {}
    for ticker, cik in ciks.items():
        code = sic.get(cik, "")
        guess = next((usual[n][code[:n]] for n in (4, 3, 2, 1) if code and code[:n] in usual[n]), "none")
        out[ticker] = named.get(cik, guess)
    return out


def world(folder: Path, days: pd.DatetimeIndex) -> pd.DataFrame:
    """The price part of our score: effect of each price and currency times its change against a year ago."""
    sys.path.insert(0, "study/profit")
    import io
    import zipfile

    import measure

    effect = measure.effects()
    rows = pd.read_parquet(HOME / "live/series.parquet").sort_values(["date", "received_at"])
    rows["date"] = pd.to_datetime(rows["date"])
    series = {k: g.groupby("date")["value"].last() for k, g in rows.groupby("series_id")}
    with zipfile.ZipFile(HOME / "profit/ecb.zip") as archive:
        raw = pd.read_csv(io.BytesIO(archive.read(archive.namelist()[0])), na_values="N/A")
    raw = raw.set_index(pd.to_datetime(raw["Date"])).sort_index()
    for key, code in measure.CODES.items():
        series[key] = (raw["USD"] / (1 if code == "EUR" else raw[code])).dropna()
    parts = {k: [k] for k in measure.CODES} | measure.PRICES

    def change(values: pd.Series, day: pd.Timestamp) -> float:
        slow = values.index.to_series().diff().median() > pd.Timedelta(days=20)
        end = day - pd.Timedelta(days=40 if slow else 4)  # a month's value is out early in the next month
        span = pd.Timedelta(days=95 if slow else 90)
        ago = end - pd.Timedelta(days=365)
        now, then = values[(values.index <= end) & (values.index > end - span)], values[
            (values.index <= ago) & (values.index > ago - span)]
        return now.mean() / then.mean() - 1 if len(now) and len(then) else np.nan

    moved = pd.DataFrame({k: [np.mean([change(series[v], d) for v in names]) for d in days]
                          for k, names in parts.items()}, index=days)
    return moved[list(effect)].fillna(0) @ effect.T


def newest(full: pd.DataFrame, close: pd.DataFrame, later: pd.DataFrame, live: Path) -> list[pd.DataFrame]:
    """The tables carried on with the daily returns of the live table."""
    more = pd.read_parquet(live).pivot(index="date", columns="ticker", values="adj_close").sort_index()
    more.columns = more.columns.str.replace(".", "-")
    more = more.reindex(columns=full.columns)
    grown = more[more.index > full.index[-1]] / more.loc[full.index[-1]]
    ones = pd.DataFrame(1.0, index=grown.index, columns=later.columns)
    return [pd.concat([full, grown * full.iloc[-1]]), pd.concat([close, grown * close.iloc[-1]]),
            pd.concat([later, ones])]


def build(folder: Path, final: bool, today: bool = False) -> pd.DataFrame:
    full, close, later, members = prices(folder, final or today)
    if today:
        full, close, later = newest(full, close, later, HOME / "prices_live/daily.parquet")
    ciks = match(members)
    sector = sectors(members, ciks)
    filed, told = accounts(folder, final or today), result_days()
    held = {c: g.sort_values("filed").reset_index(drop=True) for c, g in filed.groupby("cik")}
    sessions = full.index
    month = pd.Series(np.arange(len(sessions)), index=sessions).groupby(sessions.to_period("M")).last()
    if today:
        month = month.iloc[-1:]
    filled = full.ffill()
    gain = full.pct_change(fill_method=None).clip(-0.9, 3)
    swing = gain.rolling(60, min_periods=40).std()
    against = gain.sub(gain["SPY"], axis=0)
    out = []
    for place in month:
        day = sessions[place]
        if day < pd.Timestamp("2010-12-01") or (not today and place + 22 >= len(sessions)):
            continue
        inside = members[(members["start"] <= day) & (members["end"].isna() | (members["end"] > day))]["ticker"]
        names = [t for t in inside.unique() if t in full and pd.notna(full[t].iloc[place])]
        rows = pd.DataFrame({"date": day, "ticker": names})
        here = filled.iloc[place]

        def back(n: int, place=place) -> pd.Series:
            return full.iloc[place - n]

        rows["momentum"] = (back(21) / back(252) - 1)[names].to_numpy()
        rows["reversal"] = (here / back(21) - 1)[names].to_numpy()
        rows["swing"] = swing.iloc[place][names].to_numpy()
        past = gain.iloc[place - 251:place + 1]
        spy = past["SPY"] - past["SPY"].mean()
        slope = past[names].mul(spy, axis=0).sum() / (past[names].notna().mul(spy**2, axis=0)).sum()
        rows["beta"] = (0.5 + 0.5 * slope).to_numpy()
        rows["sector"] = [sector.get(t, "none") for t in names]
        rows["sector_momentum"] = rows.groupby("sector")["momentum"].transform("mean").where(rows["sector"] != "none")
        start = filled.iloc[min(place + 1, len(sessions) - 1)]
        for ahead in (21, 63):
            last = place + 1 + ahead
            rows[f"next{ahead}"] = ((filled.iloc[last] / start - 1)[names].to_numpy()
                                    if last < len(sessions) else np.nan)
            rows[f"spy{ahead}"] = filled["SPY"].iloc[last] / start["SPY"] - 1 if last < len(sessions) else np.nan
        found = []
        for ticker in names:
            cik, row = ciks.get(ticker), {}
            book = held.get(cik)
            if book is not None:
                n = int(book["filed"].searchsorted(day, "left")) - 1  # filed on an earlier day
                if n >= 0 and (day - book["filed"].iloc[n]).days <= 200:
                    row = book.iloc[n].to_dict()
                    past = int(book["filed"].searchsorted(day - pd.Timedelta(days=365), "left")) - 1

                    def count(r: pd.Series, ticker=ticker) -> float:
                        """Shares in today's units, so splits do not look like new shares."""
                        if pd.isna(r.get("shares")) or pd.isna(r.get("shares_filed")):
                            return np.nan
                        spot = min(int(sessions.searchsorted(r["shares_filed"])), len(sessions) - 1)
                        return r["shares"] * later[ticker].iloc[spot]

                    row["worth"] = count(book.iloc[n]) * close[ticker].iloc[place]
                    row["more_shares"] = count(book.iloc[n]) / count(book.iloc[past]) - 1 if past >= 0 else np.nan
            recent = [d for d in told.get(cik, []) if d < day - pd.Timedelta(days=2) and (day - d).days <= 100]
            if recent:
                spot = int(sessions.searchsorted(recent[-1]))
                row["reaction"] = against[ticker].iloc[max(spot - 1, 0):spot + 2].sum(min_count=1)
            found.append(row)
        rows = pd.concat([rows, pd.DataFrame(found, index=rows.index).drop(
            columns=["cik", "filed", "shares_filed"], errors="ignore")], axis=1)
        out.append(rows)
    table = pd.concat(out, ignore_index=True)
    table["profit_price"] = table["profit"] / table["worth"]
    table["cash_price"] = table["cash_flow"] / table["worth"]
    table["gross_assets"] = table["gross"] / table["assets"]
    table["operating_assets"] = table["operating"] / table["assets"]
    table["paper_profit"] = (table["profit"] - table["cash_flow"]) / table["assets"]
    table["growth_assets"] = table["assets"] / table["assets_ago"] - 1
    effect = world(folder, pd.DatetimeIndex(table["date"].unique())).stack().rename("world")
    effect.index.names = ["date", "listed"]
    table["listed"] = table["ticker"].str.replace("-", ".")
    return table.merge(effect.reset_index(), how="left", on=["date", "listed"]).replace([np.inf, -np.inf], np.nan)


if __name__ == "__main__":
    where, last = Path(sys.argv[1]), "--final" in sys.argv
    panel = build(where, last)
    panel.to_parquet(where / ("panel_final.parquet" if last else "panel.parquet"))
    signs = ["momentum", "reversal", "swing", "sector_momentum", "worth", "profit_price", "cash_price", "gross_assets",
             "operating_assets", "paper_profit", "growth_assets", "more_shares", "surprise", "reaction", "world"]
    print(len(panel), panel["date"].min(), panel["date"].max())
    print(panel.groupby(panel["date"].dt.year)[signs].agg(lambda s: s.notna().mean()).round(2).T.to_string())
    seen = panel[panel["ticker"].isin(["AAPL", "XOM", "NVDA", "JPM"]) & (panel["date"] > "2024-10-01")]
    print(seen[["date", "ticker", *signs]].groupby("ticker").first().T.to_string())
