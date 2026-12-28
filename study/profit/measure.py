"""Do the effects of currencies and raw material prices show in reported profit? Result: docs/swings.md.

    python study/profit/measure.py FOLDER [DRAWS]     # after fetch.py; needs ecb.zip of study/currency

Fixed before the first look at the result:
  y = change in operating income against the same quarter a year ago, divided by the sales of that quarter
      a year ago, cut at -30% and +30%. Quarter four is the year less three quarters if it is not reported.
  x = what the engine says for that quarter in the same unit: its effect for a price change of 100% times
      the real change (average of the quarter against a year ago). Three parts at once: makers (the engine
      says a higher price helps), users (it says it hurts) and currencies. Oil and fertiliser included.
  y = b x + (sector and quarter) + (company). b = 1: the engine is right on average. Error by drawing whole
  quarters again, 1000 times. Check: the price moves of the next year must give nothing.
  Supported: the 95% range is above 0 and holds 1. Too large: above 0 and below 1. Else not shown.
Known weakness: industries, shares and margins are those of today, used for all years.
"""

import io
import json
import sys
import zipfile
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np
import pandas as pd

from globalintel import impact, swings

SALES = ("RevenueFromContractWithCustomerExcludingAssessedTax", "Revenues", "SalesRevenueNet",
         "RevenueFromContractWithCustomerIncludingAssessedTax")
HOME = Path("/home/user/kgi-data")
CODES = {k: "EUR" if k == "eurusd" else k[3:].upper() for k in swings.MONEY}
# As in shocks/hormuz-oil-shock-2026.json and fertilizer-price-shock-2026.json. Fuel moves by 0.643 of crude.
OIL = [{"bea": ["211000"], "users": ["324110"], "makers_share": 0.6, "not_makers": ["EQT", "EXE"], "by": 1.0},
       {"bea": ["324110"], "by": 0.643}]
PRICES = {k: [k] for k in swings.MATERIALS} | {"oil": ["brent"], "fertiliser": ["urea", "dap", "potash"]}


def reported(folder: Path, tag: str, tickers: dict[str, str]) -> pd.DataFrame:
    """Quarters x tickers. Quarter four is worked out from the year where it is missing."""
    held = {}
    for path in sorted((folder / "frames").glob(f"{tag}-*.json")):
        held[path.stem.split("-")[1]] = {tickers[k]: v for k, v in json.loads(path.read_text()).items() if k in tickers}
    table = pd.DataFrame(held).T.astype(float)
    for year in sorted({k[:4] for k in held}):
        parts = [f"{year}Q{n}" for n in (1, 2, 3)]
        rest = table.loc[year] - table.loc[parts].sum(axis=0, skipna=False)
        table.loc[f"{year}Q4"] = table.loc[f"{year}Q4"].fillna(rest)
    table = table[[len(k) == 6 for k in table.index]]
    table.index = pd.PeriodIndex(table.index, freq="Q")
    return table.sort_index()


def outcome(folder: Path, accounts: pd.DataFrame) -> pd.DataFrame:
    tickers = {str(int(c)): t for t, c in zip(accounts["ticker"], accounts["cik"], strict=True)}
    sales = None
    for tag in SALES:
        table = reported(folder, tag, tickers)
        table = table.where(table > 1e6)
        sales = table if sales is None else sales.combine_first(table)
    income = reported(folder, "OperatingIncomeLoss", tickers)
    return (income - income.shift(4)) / sales.shift(4)


def moves(folder: Path) -> pd.DataFrame:
    """Change of each price and currency over a year, average of a quarter."""
    rows = pd.read_parquet(HOME / "live/series.parquet").sort_values(["date", "received_at"])
    rows["quarter"] = pd.PeriodIndex(pd.to_datetime(rows["date"]), freq="Q")
    price = rows.groupby(["quarter", "series_id"])["value"].mean().unstack()
    change = price / price.shift(4) - 1
    out = {k: change[v].mean(axis=1, skipna=False) for k, v in PRICES.items()}
    with zipfile.ZipFile(folder / "ecb.zip") as archive:
        raw = pd.read_csv(io.BytesIO(archive.read(archive.namelist()[0])), na_values="N/A")
    raw = raw.set_index(pd.to_datetime(raw["Date"])).sort_index()
    for key, code in CODES.items():
        worth = raw["USD"] / (1 if code == "EUR" else raw[code])
        each = worth.groupby(worth.index.to_period("Q")).mean()
        out[key] = each / each.shift(4) - 1
    return pd.DataFrame(out)


def effects() -> pd.DataFrame:
    """The engine's effect on profit as a part of sales when a price or a currency doubles."""
    t = impact.load(HOME / "impact")
    firms = impact.read_companies(HOME / "impact/accounts.csv", Path("data/mapping.csv"), Path("data/us_sales.csv"),
                                  HOME / "exposures/exposures.parquet")

    def ask(channels: list[dict], times: float) -> pd.Series:
        frame, _ = impact.evaluate(t, {"id": "x", "channels": channels}, firms)
        return frame.set_index("ticker")["profit_effect_central_pct_revenue"] / 100 * times

    def price(channel: dict, by: float = 1.0) -> dict:
        size = {f"change{e}": 0.1 * by for e in ("_low", "", "_high")}
        return {"type": "input_price"} | {k: v for k, v in channel.items() if k != "by"} | size

    out = {}
    for key, (*_, channels, _, not_makers) in swings.MATERIALS.items():
        out[key] = ask([price(c | ({"not_makers": not_makers} if not_makers else {})) for c in channels], 10)
    out["oil"] = ask([price(c, c["by"]) for c in OIL], 10)
    out["fertiliser"] = ask([price({"bea": ["325310"]})], 10)
    for key, (_, countries) in swings.MONEY.items():
        # The dollar 1% weaker makes sales there worth 1/0.99 - 1 more.
        same = {f"change{e}": -0.01 for e in ("_low", "", "_high")}
        out[key] = ask([{"type": "currency", "countries": countries} | same], 1 / (1 / 0.99 - 1))
    return pd.DataFrame(out)


def without(values: np.ndarray, cell: np.ndarray, firm: np.ndarray) -> np.ndarray:
    """Takes out sector-quarter and company averages, by turns. One column per variable."""
    values = values.copy()
    for _ in range(12):
        for group in (cell, firm):
            count = np.maximum(np.bincount(group), 1)
            for n in range(values.shape[1]):
                values[:, n] -= (np.bincount(group, values[:, n]) / count)[group]
    return values


def fit(data: np.ndarray, cell: np.ndarray, firm: np.ndarray) -> np.ndarray:
    data = without(data, cell, firm)
    return np.linalg.lstsq(data[:, 1:], data[:, 0], rcond=None)[0]


def report(title: str, table: pd.DataFrame, names: list[str], draws: int) -> dict:
    table = table.dropna(subset=["y", *names])
    names = [n for n in names if table[n].abs().sum() > 0]
    cell = pd.factorize(table["sector"] + table["quarter"].astype(str))[0]
    firm, data = pd.factorize(table["ticker"])[0], table[["y", *names]].to_numpy()
    rows = [np.flatnonzero(table["quarter"].to_numpy() == q) for q in table["quarter"].unique()]
    rng, many = np.random.default_rng(1), []
    for _ in range(draws):
        take = [rows[n] for n in rng.integers(len(rows), size=len(rows))]
        chosen = np.concatenate(take)
        again = np.concatenate([cell[r] + n * (cell.max() + 1) for n, r in enumerate(take)])
        many.append(fit(data[chosen], pd.factorize(again)[0], firm[chosen]))
    low, high = np.percentile(many, [2.5, 97.5], axis=0)
    print(f"{title}: {len(table)} rows, {table['ticker'].nunique()} companies, {len(rows)} quarters")
    out = {"rows": len(table), "companies": int(table["ticker"].nunique()), "quarters": len(rows)}
    for n, b in enumerate(fit(data, cell, firm)):
        touched = int(table.loc[table[names[n]].abs() > 0.001, "ticker"].nunique())
        out[names[n]] = {"b": round(float(b), 2), "low": round(float(low[n]), 2), "high": round(float(high[n]), 2),
                         "companies_over_0.1pct": touched}
        print(f"   {names[n]:16s} {out[names[n]]}")
    return out


def main() -> None:
    folder = Path(sys.argv[1])
    draws = int(sys.argv[2]) if len(sys.argv) > 2 else 1000
    accounts = pd.read_csv(HOME / "impact/accounts.csv")
    effect, move, y = effects(), moves(folder), outcome(folder, accounts)
    table = y.stack().rename("y").reset_index()
    table.columns = ["quarter", "ticker", "y"]
    table["y"] = table["y"].replace([np.inf, -np.inf], np.nan).clip(-0.3, 0.3)
    each = effect.reindex(table["ticker"]).to_numpy()
    money = np.array([c in swings.MONEY for c in effect])
    for end, shift in (("", 0), ("_next", -4)):
        there = move[list(effect)].shift(shift).reindex(table["quarter"]).to_numpy() * each
        table["makers" + end] = np.where(~money & (each > 0), there, 0).sum(axis=1)
        table["users" + end] = np.where(~money & (each < 0), there, 0).sum(axis=1)
        table["currency" + end] = there[:, money].sum(axis=1)
        table["everything" + end] = there.sum(axis=1)
        for n, name in enumerate(effect):
            if not money[n] and not end:
                table[name] = there[:, n]
    table["sector"] = table["ticker"].map(accounts.set_index("ticker")["sector"]).fillna("none")
    parts = ["makers", "users", "currency"]
    asked = {"main": ("three parts", table, parts, draws),
             "check": ("check: moves of the next year", table, [p + "_next" for p in parts], draws),
             "sum": ("one number", table, ["everything"], draws),
             "sum_check": ("one number, next year", table, ["everything_next"], draws),
             "each": ("each material (looked at, not a test)", table, [*PRICES], draws)}
    with ProcessPoolExecutor() as pool:
        result = dict(zip(asked, pool.map(report, *zip(*asked.values(), strict=True)), strict=True))
    Path("study/profit/result.json").write_text(json.dumps(result, indent=1) + "\n")


if __name__ == "__main__":
    main()
