"""Downloads sales and operating income per quarter and per year from SEC frames for measure.py.

    python study/profit/fetch.py FOLDER
"""

import json
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from globalintel.http import Client

TAGS = ("RevenueFromContractWithCustomerExcludingAssessedTax", "Revenues", "SalesRevenueNet",
        "RevenueFromContractWithCustomerIncludingAssessedTax", "OperatingIncomeLoss")
YEARS = range(2010, 2027)


def main() -> None:
    folder, client = Path(sys.argv[1]), Client()
    (folder / "frames").mkdir(parents=True, exist_ok=True)

    def one(job: tuple[str, int, str]) -> None:
        tag, year, part = job
        path = folder / "frames" / f"{tag}-{year}{part}.json"
        if path.exists():
            return
        url = f"https://data.sec.gov/api/xbrl/frames/us-gaap/{tag}/USD/CY{year}{part}.json"
        try:
            rows = {str(r["cik"]): r["val"] for r in client.get(url).json()["data"]}
        except Exception as error:  # a tag that was not in use yet has no frame
            if "404" not in str(error):
                raise
            rows = {}
        path.write_text(json.dumps(rows))

    with ThreadPoolExecutor(4) as pool:
        list(pool.map(one, [(t, y, q) for t in TAGS for y in YEARS for q in ("", "Q1", "Q2", "Q3", "Q4")]))


if __name__ == "__main__":
    main()
