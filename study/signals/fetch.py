"""Company accounts with the day each figure was filed, from the SEC's free company facts. Method: PLAN.md.

    python study/signals/fetch.py FOLDER [--again]      # FOLDER/facts/CIK.parquet, one per company
"""

import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import httpx
import pandas as pd

from globalintel.http import Client

HOME = Path("/home/user/kgi-data")
URL = "https://data.sec.gov/api/xbrl/companyfacts/CIK{:010d}.json"
SALES = ("RevenueFromContractWithCustomerExcludingAssessedTax", "Revenues", "SalesRevenueNet",
         "RevenueFromContractWithCustomerIncludingAssessedTax", "SalesRevenueGoodsNet")
TAGS = {t: "sales" for t in SALES} | {
    "EarningsPerShareDiluted": "eps", "NetIncomeLoss": "profit", "ProfitLoss": "profit2",
    "GrossProfit": "gross", "CostOfRevenue": "cost", "CostOfGoodsAndServicesSold": "cost",
    "OperatingIncomeLoss": "operating",
    "NetCashProvidedByUsedInOperatingActivities": "cash_flow",
    "PaymentsToAcquirePropertyPlantAndEquipment": "capex", "PaymentsForRepurchaseOfCommonStock": "buyback",
    "PaymentsOfDividendsCommonStock": "dividends", "PaymentsOfDividends": "dividends", "Assets": "assets",
    "StockholdersEquity": "equity", "LongTermDebt": "debt", "LongTermDebtNoncurrent": "debt2",
    "EntityCommonStockSharesOutstanding": "shares",
    "WeightedAverageNumberOfDilutedSharesOutstanding": "shares2"}


def companies() -> list[int]:
    past = pd.read_csv(HOME / "exposures/universe.csv")["cik"]
    now = pd.read_csv(HOME / "impact/members.csv")["CIK"]
    return sorted({int(c) for c in pd.concat([past, now]).dropna()})


def flat(facts: dict) -> pd.DataFrame:
    rows = []
    for family in facts.get("facts", {}).values():
        for tag, name in TAGS.items():
            for unit, values in family.get(tag, {}).get("units", {}).items():
                if unit in ("USD", "shares", "USD/shares"):
                    rows += [(name, tag, v.get("start"), v["end"], float(v["val"]), v["filed"], v["form"])
                             for v in values]
    return pd.DataFrame(rows, columns=["name", "tag", "start", "end", "value", "filed", "form"])


def main() -> None:
    folder = Path(sys.argv[1]) / "facts"
    folder.mkdir(parents=True, exist_ok=True)
    jobs = companies()
    parts = [jobs[i::4] for i in range(4)]

    def work(part: list[int]) -> list[str]:
        client, failed = Client(), []
        for cik in part:
            path = folder / f"{cik}.parquet"
            if path.exists() and "--again" not in sys.argv:
                continue
            try:
                flat(client.get(URL.format(cik)).json()).to_parquet(path)
            except (httpx.HTTPError, ValueError) as error:
                failed.append(f"{cik}: {type(error).__name__} {str(error)[:60]}")
        return failed

    with ThreadPoolExecutor(4) as pool:
        failed = [f for part in pool.map(work, parts) for f in part]
    print(len(jobs), "companies,", len(failed), "failed", *failed, sep="\n")


if __name__ == "__main__":
    main()
