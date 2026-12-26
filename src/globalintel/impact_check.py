"""Compare the August 2025 result with the tariff costs that companies reported themselves."""

from __future__ import annotations

import sys
from pathlib import Path

import pandas as pd

EVENT = "us-tariffs-in-force-august-2025"


def compare(reported: pd.DataFrame, results: pd.DataFrame) -> pd.DataFrame:
    """One row per company: its newest full-year figure before its own counter-measures."""
    found = reported[reported["event"].str.contains("about (?:Aug|Oct-Nov) 2025")
                     & ~reported["basis"].str.startswith("net")
                     & ~reported["period"].str.contains("quarter|second half|first nine|actual")]
    found = found.assign(reported=found[["amount_low", "amount_high"]].mean(axis=1) / 1e6,
                         gross=found["basis"].str.startswith("gross"))
    found = found[found["reported"] > 0].sort_values(["gross", "said_on"], kind="stable")
    out = found.drop_duplicates("ticker", keep="last").merge(results, on="ticker")
    for level in ("low", "central", "high"):
        out[level] = -out[f"profit_effect_{level}_usd"] / 1e6
    out["revenue"] = -out["central"] / out["profit_effect_central_pct_revenue"] * 100
    out["ratio"] = out["central"] / out["reported"]
    return out[["ticker", "basis", "reported", "low", "central", "high", "revenue", "ratio"]]


def summary(t: pd.DataFrame) -> dict:
    def rank(a: pd.Series, b: pd.Series) -> float:
        return round(a.rank().corr(b.rank()), 2)

    return {"companies": len(t), "median ratio": round(t["ratio"].median(), 2),
            "within 2x": int(t["ratio"].between(1 / 2, 2).sum()),
            "within 3x": int(t["ratio"].between(1 / 3, 3).sum()),
            "inside our range": int(t["reported"].between(t["low"], t["high"]).sum()),
            "rank correlation, dollars": rank(t["central"], t["reported"]),
            "rank correlation, % of revenue": rank(t["central"] / t["revenue"],
                                                   t["reported"] / t["revenue"]),
            "company size alone, dollars": rank(t["revenue"], t["reported"])}


if __name__ == "__main__":
    table = compare(pd.read_csv("data/reported_costs.csv"),
                    pd.read_csv(Path(sys.argv[1]) / f"{EVENT}.csv"))
    print(table.sort_values("ratio").round(2).to_string(index=False))
    print(summary(table))
