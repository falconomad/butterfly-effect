"""Writes data/fuel_costs.csv from lines of the newest annual reports. Read by hand, checked here.

    PYTHONPATH=src python study/graph/round2/scripts/fuel.py /home/user/kgi-data/graph
"""

import csv
import sys
from pathlib import Path

from globalintel.graph_links import ROOT, Texts, read_csv, source_of

# ticker, unit of the table, fuel row, revenue row, a further sentence. Values are the first number.
ROWS = [
    ("DAL", 1e6, "Aircraft fuel and related taxes | 9,819", 63364, "$63,364",
     "Fuel costs represented 17%, 19% and 21% of our operating expense in 2025, 2024 and 2023, respectively."),
    ("UAL", 1e6, "2025 | 4,663 | $11,396 | $2.44 | 21%", 59070, "$59,070",
     "The Company does not currently hedge the market price of its future fuel requirements."),
    ("LUV", 1e6, "Fuel and oil | 5,240", 28063, "Total operating revenues | 28,063",
     "the Company terminated its remaining fuel hedge positions in second quarter 2025"),
    ("FDX", 1e6, "Fuel | 4,052", 94720, "REVENUE | $94,720", "We do not have any jet fuel hedging contracts."),
    ("UPS", 1e6, "Fuel | 4,316", 88661, "Revenue | $88,661",
     "Fuel and energy costs have a significant impact on our operations."),
    ("CCL", 1e6, "Fuel | 1,808", 26622, "Total Revenues | 26,622",
     "We manage our exposure to fuel price risk by managing our consumption of fuel."),
    ("RCL", 1e6, "Fuel | 1,146", 17935, "Total revenues | 17,935", ""),
    ("NCLH", 1e3, "Fuel | 675,887", 9827592, "Total revenue | $9,827,592", ""),
    ("UNP", 1e6, "Fuel | 2,390", 24510, "Total operating revenues | 24,510", ""),
    ("CSX", 1e6, "Fuel | 1,095", 14092, "Revenue | $14,092", ""),
    ("NSC", 1e6, "Fuel | 932", 12180, "Railway operating revenues | $12,180", ""),
    ("ODFL", 1e3, "Operating supplies and expenses | 570,981", 5496389, "Revenue from operations | $5,496,389",
     "We do not hedge against the risk of diesel fuel price increases."),
    ("JBHT", 1e3, "Fuel and fuel taxes | 633,324", 11999096, "Total operating revenues | 11,999,096", ""),
]
FUEL = {"DAL": 9819, "UAL": 11396, "LUV": 5240, "FDX": 4052, "UPS": 4316, "CCL": 1808, "RCL": 1146,
        "NCLH": 675887, "UNP": 2390, "CSX": 1095, "NSC": 932, "JBHT": 633324}  # ODFL gives none

graph = Path(sys.argv[1])
filings = {r["ticker"]: r for r in read_csv(graph / "texts_new.csv")}
texts = Texts(graph / "text_new", filings)


def plain(text: str) -> str:
    return " ".join(text.replace("\u200b", "").replace("|", " ").split())


with (ROOT / "data" / "fuel_costs.csv").open("w", encoding="utf-8", newline="") as file:
    out = csv.writer(file, lineterminator="\n")
    out.writerow(["ticker", "fuel_cost_usd", "revenue_usd", "fiscal_year", "source", "quote"])
    for ticker, unit, fuel, revenue, sales, more in ROWS:
        lines = [plain(x) for x in texts.lines(ticker)]
        for part in (fuel, sales, more):
            assert any(plain(part) in x for x in lines), (ticker, part)
        if ticker in FUEL:
            assert f"{FUEL[ticker]:,}" in fuel
        assert f"{revenue:,}" in sales
        filing = filings[ticker]
        out.writerow([ticker, int(FUEL[ticker] * unit) if ticker in FUEL else "", int(revenue * unit),
                      filing["fiscal_year_end"][:4], source_of(filing)["source_url"],
                      " … ".join(p for p in (fuel, sales, more) if p)])
