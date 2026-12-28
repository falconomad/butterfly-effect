"""How far the result of measure.py depends on our cut, on single years and companies. Looked at afterwards.

    python study/profit/sensitivity.py FOLDER
"""

import sys
from pathlib import Path

import measure
import numpy as np
import pandas as pd

from globalintel import swings

PARTS = ["makers", "users", "currency"]


def show(name: str, table: pd.DataFrame) -> None:
    table = table.dropna(subset=["y", *PARTS])
    cell, firm = pd.factorize(table["sector"] + table["quarter"].astype(str))[0], pd.factorize(table["ticker"])[0]
    print(f"{name:20s}", dict(zip(PARTS, measure.fit(table[["y", *PARTS]].to_numpy(), cell, firm).round(2), strict=True)))


def main() -> None:
    folder = Path(sys.argv[1])
    accounts = pd.read_csv(measure.HOME / "impact/accounts.csv")
    effect, move = measure.effects(), measure.moves(folder)
    table = measure.outcome(folder, accounts).stack().rename("raw").reset_index()
    table.columns = ["quarter", "ticker", "raw"]
    raw = table["raw"].replace([np.inf, -np.inf], np.nan)
    each, money = effect.reindex(table["ticker"]).to_numpy(), np.array([c in swings.MONEY for c in effect])
    there = move[list(effect)].reindex(table["quarter"]).to_numpy() * each
    table["makers"] = np.where(~money & (each > 0), there, 0).sum(axis=1)
    table["users"] = np.where(~money & (each < 0), there, 0).sum(axis=1)
    table["currency"] = there[:, money].sum(axis=1)
    table["sector"] = table["ticker"].map(accounts.set_index("ticker")["sector"])
    for cut in (0.1, 0.3, 0.5, 1.0, 3.0):
        show(f"cut at {cut:.0%}", table.assign(y=raw.clip(-cut, cut)))
    table["y"], year = raw.clip(-1, 1), table["quarter"].dt.year
    show("100%, to 2019", table[year < 2020])
    show("100%, from 2020", table[year >= 2020])
    show("100%, no 2020-21", table[~year.isin([2020, 2021])])
    show("100%, no EQT, EXE", table[~table["ticker"].isin(["EQT", "EXE"])])


if __name__ == "__main__":
    main()
