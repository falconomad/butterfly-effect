"""How much of a currency's move do companies show in their sales? Result: docs/swings.md.

    python study/currency/measure.py FOLDER      # after fetch.py

Fixed before the first look at the result:
  y = growth of quarterly sales against the same quarter a year ago, cut at -50% and +100%.
  x = sum over 11 currencies of (share of sales there, as the engine has it) x (change of the currency
      against the dollar, average of the quarter against a year ago), as if all sales were in local money.
  y = b x + (sector and quarter) + (company). b is the part of sales in local money that the engine assumes:
  0.8 in general, 0.5 for software and computers, 0.1 for oil, metals and chips.
  Error by drawing whole quarters again, 1000 times. Check: the currency move of the next year in place of
  this year's must give nothing.
Known weakness: the shares are those of today, used for all years.
"""

import io
import json
import sys
import zipfile
from pathlib import Path

import numpy as np
import pandas as pd

from globalintel import impact, swings

TAGS = ("RevenueFromContractWithCustomerExcludingAssessedTax", "Revenues", "SalesRevenueNet",
        "RevenueFromContractWithCustomerIncludingAssessedTax")
HOME = Path("/home/user/kgi-data")
CODES = {k: "EUR" if k == "eurusd" else k[3:].upper() for k in swings.MONEY}


def sales(folder: Path, accounts: pd.DataFrame) -> pd.DataFrame:
    """Quarterly sales, quarters x tickers. A company's growth uses one tag for both quarters."""
    tickers = {str(int(c)): t for t, c in zip(accounts["ticker"], accounts["cik"], strict=True)}
    growth = None
    for tag in TAGS:
        held = {}
        for path in sorted((folder / "frames").glob(f"{tag}-*.json")):
            rows = json.loads(path.read_text())
            held[pd.Period(path.stem.split("-")[1], "Q")] = {tickers[k]: v for k, v in rows.items() if k in tickers}
        table = pd.DataFrame(held).T.sort_index().astype(float)
        table = table.where(table > 1e6)
        change = table / table.shift(4) - 1
        growth = change if growth is None else growth.combine_first(change)
    return growth


def moves(folder: Path) -> pd.DataFrame:
    """Change of each currency against the dollar over a year, average of a quarter."""
    with zipfile.ZipFile(folder / "ecb.zip") as archive:
        raw = pd.read_csv(io.BytesIO(archive.read(archive.namelist()[0])), na_values="N/A")
    raw = raw.set_index(pd.to_datetime(raw["Date"])).sort_index()
    worth = pd.DataFrame({k: raw["USD"] / (1 if c == "EUR" else raw[c]) for k, c in CODES.items()})
    each = worth.groupby(worth.index.to_period("Q")).mean()
    return each / each.shift(4) - 1


def shares() -> tuple[pd.DataFrame, pd.Series, pd.Series]:
    """Share of sales per currency area, what the company sells, and whether a filing says it."""
    t = impact.load(HOME / "impact")
    firms = impact.read_companies(HOME / "impact/accounts.csv", Path("data/mapping.csv"), Path("data/us_sales.csv"),
                                  HOME / "exposures/exposures.parquet")
    kind = {f.ticker: max(("dollar", "part", "local"), key=lambda g, f=f: sum(
        w for r, c, w in f.segments if g == (
            "dollar" if c.startswith(impact.DOLLAR_GOODS) and r not in ("service", "reseller")
            else "part" if c.startswith(impact.PART_GOODS) else "local"))) for f in firms}
    impact.IN_LOCAL_MONEY = impact.IN_DOLLARS = impact.IN_PART = (1.0, 1.0, 1.0)
    exports, out, stated = t.trade["exports"].to_numpy(), {}, {}
    for key, (_, countries) in swings.MONEY.items():
        channel = {"countries": countries, "change": -0.5}  # makes the change in value 100%
        there = impact.covers(t.trade, channel)
        full = channel | {"_all_goods": float((exports * there).sum() / exports.sum())}
        part = impact.partner_shares(t, channel)
        found = {f.ticker: impact.currency_change(t, full, f, part) for f in firms}
        out[key] = {k: v[0][1] for k, v in found.items()}
        stated[key] = {k: v[1] == "company filing" for k, v in found.items()}
    return pd.DataFrame(out), pd.Series(kind), pd.DataFrame(stated)["eurusd"]


def slope(y: np.ndarray, x: np.ndarray, cell: np.ndarray, firm: np.ndarray) -> float:
    """Slope after taking out sector-quarter and company averages, by turns."""
    y, x = y.copy(), x.copy()
    for _ in range(12):
        for group in (cell, firm):
            count = np.maximum(np.bincount(group), 1)
            y -= (np.bincount(group, y) / count)[group]
            x -= (np.bincount(group, x) / count)[group]
    return float(x @ y / (x @ x))


def report(name: str, table: pd.DataFrame, x: str, draws: int) -> dict:
    table = table.dropna(subset=["y", x])
    cell = pd.factorize(table["sector"] + table["quarter"].astype(str))[0]
    firm, y, value = pd.factorize(table["ticker"])[0], table["y"].to_numpy(), table[x].to_numpy()
    rows = [np.flatnonzero(q) for q in (table["quarter"].to_numpy() == p for p in table["quarter"].unique())]
    rng, many = np.random.default_rng(1), []
    for _ in range(draws):
        take = [rows[n] for n in rng.integers(len(rows), size=len(rows))]
        chosen = np.concatenate(take)
        # A quarter drawn twice is two quarters.
        again = np.concatenate([cell[r] + n * (cell.max() + 1) for n, r in enumerate(take)])
        many.append(slope(y[chosen], value[chosen], pd.factorize(again)[0], firm[chosen]))
    low, high = np.percentile(many, [2.5, 97.5])
    out = {"b": round(slope(y, value, cell, firm), 2), "low": round(float(low), 2), "high": round(float(high), 2),
           "rows": len(table), "companies": int(table["ticker"].nunique()), "quarters": len(rows)}
    print(f"{name:42s} {out}")
    return out


def main() -> None:
    folder = Path(sys.argv[1])
    draws = int(sys.argv[2]) if len(sys.argv) > 2 else 1000
    accounts = pd.read_csv(HOME / "impact/accounts.csv")
    share, kind, stated = shares()
    growth, move = sales(folder, accounts), moves(folder)
    table = growth.stack().rename("y").reset_index()
    table.columns = ["quarter", "ticker", "y"]
    table["y"] = table["y"].clip(-0.5, 1.0)
    for name, shift in (("x", 0), ("next", -4)):
        there = move.shift(shift).reindex(table["quarter"]).to_numpy()
        table[name] = (there * share.reindex(table["ticker"]).to_numpy()).sum(axis=1)
    table["sector"] = table["ticker"].map(accounts.set_index("ticker")["sector"]).fillna("none")
    table["kind"], table["stated"] = table["ticker"].map(kind), table["ticker"].map(stated)
    result = {"all": report("all companies", table, "x", draws),
              "placebo": report("check: currency move of the next year", table, "next", draws)}
    for group in ("local", "part", "dollar"):
        result[group] = report(f"goods in group {group}", table[table["kind"] == group], "x", draws)
    result["filing"] = report("euro share from the filing", table[table["stated"]], "x", draws)
    result["filing_local"] = report("the same, group local", table[table["stated"] & (table["kind"] == "local")], "x", draws)
    Path("study/currency/result.json").write_text(json.dumps(result, indent=1) + "\n")


if __name__ == "__main__":
    main()
