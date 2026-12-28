"""Downloads what measure.py needs: sales per quarter from SEC frames, exchange rates from the ECB.

    python study/currency/fetch.py FOLDER
"""

import json
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from globalintel.http import Client
from globalintel.markets import ECB_ZIP

TAGS = ("RevenueFromContractWithCustomerExcludingAssessedTax", "Revenues", "SalesRevenueNet",
        "RevenueFromContractWithCustomerIncludingAssessedTax")
YEARS = range(2011, 2027)


def main() -> None:
    folder, client = Path(sys.argv[1]), Client()
    (folder / "frames").mkdir(parents=True, exist_ok=True)

    def one(job: tuple[str, int, int]) -> None:
        tag, year, quarter = job
        path = folder / "frames" / f"{tag}-{year}Q{quarter}.json"
        if path.exists():
            return
        url = f"https://data.sec.gov/api/xbrl/frames/us-gaap/{tag}/USD/CY{year}Q{quarter}.json"
        try:
            rows = {str(r["cik"]): r["val"] for r in client.get(url).json()["data"]}
        except Exception as error:  # a tag that was not in use yet has no frame
            if "404" not in str(error):
                raise
            rows = {}
        path.write_text(json.dumps(rows))

    with ThreadPoolExecutor(4) as pool:
        list(pool.map(one, [(t, y, q) for t in TAGS for y in YEARS for q in (1, 2, 3, 4)]))
    (folder / "ecb.zip").write_bytes(client.get(ECB_ZIP).content)


if __name__ == "__main__":
    main()
