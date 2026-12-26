"""Facts for the company profiles, written to data/company_facts.csv and data/energy_inputs.csv.

    python -m globalintel.graph_facts

Segments, assets by country, spending on plant, stocks of goods, and the sentence in the annual
report about debt with a floating rate, on its main rules and on hedging. All figures are the
companies' own. Method: docs/graph.md.
"""

from __future__ import annotations

import argparse
import csv
import gzip
import json
import re
from pathlib import Path

from globalintel.graph_links import NEWER, ROOT, Texts, read_csv, source_of

COLUMNS = ["ticker", "measure", "label", "value", "unit", "as_of", "source_url", "publisher",
           "accession", "quote"]
FRAMES = "https://data.sec.gov/api/xbrl/frames/us-gaap/{}/USD/{}.json"
# In order of preference: the newest period first, then the first tag that the company uses.
CAPEX = (["CY2026", "CY2025"], ["PaymentsToAcquirePropertyPlantAndEquipment",
                                "PaymentsToAcquireProductiveAssets"])
STOCKS = (["CY2026Q3I", "CY2026Q2I", "CY2026Q1I", "CY2025Q4I"], ["InventoryNet"])
FLOATING = re.compile(
    r"(variable|floating)[- ](?:interest[- ])?rates?\b.{0,60}"
    r"(debt|borrowing|indebtedness|notes|loan|facility|obligations)|"
    r"(debt|borrowings?|indebtedness|loans?|notes)\b.{0,80}(variable|floating)[- ]"
    r"(?:interest[- ])?rate", re.IGNORECASE)
AMOUNT = re.compile(r"\$ ?[\d,.]+ (?:million|billion)|\d+(?:\.\d+)?%")
SENTENCE = re.compile(r"(?<=[a-z)%”\"\d][.;]) (?=[A-Z(“•])")
ENERGY = {"211000": "crude oil and natural gas", "212100": "coal", "324110": "refined fuels",
          "221100": "electricity", "221200": "piped natural gas"}


def floating(lines: list[str]) -> str:
    """The clearest sentence with an amount about own debt at a floating rate, or nothing."""
    best = (2, "")
    for line in lines:
        if " | " in line or not FLOATING.search(line):
            continue
        for s in SENTENCE.split(line):
            if not 40 < len(s) < 500 or not FLOATING.search(s) or not AMOUNT.search(s):
                continue
            if re.search(r"investment|receivable|customers|preferred|no (variable|floating)|"
                         r"fixed-to-floating|not have|repaid|repay|retire|redeem|to exchange|due 202[0-4]",
                         s, re.IGNORECASE):
                continue
            score = (2 + 2 * bool(re.search(r"100 basis|one percent|hypothetical|outstanding|1%", s))
                     + bool(re.search(r"\b(our|we|the company)\b", s, re.IGNORECASE)) - (len(s) > 350))
            best = max(best, (score, s), key=lambda b: b[0])
    return best[1]


def framed(folder: Path, periods: list[str], tags: list[str]) -> dict[int, dict]:
    """CIK -> newest value from the saved XBRL frames."""
    held: dict[int, dict] = {}
    for period in periods:
        for tag in tags:
            path = folder / f"{tag}-{period}.json.gz"
            if not path.exists():
                continue
            for r in json.loads(gzip.decompress(path.read_bytes()))["data"]:
                held.setdefault(r["cik"], {**r, "tag": tag, "period": period})
    return held


def from_frames(held: dict[int, dict], measure: str, members: list[dict]) -> list[dict]:
    out = []
    for m in members:
        if r := held.get(int(m["CIK"])):
            out.append({"ticker": m["Symbol"], "measure": measure, "label": r["tag"],
                        "value": r["val"], "unit": "USD", "as_of": r["end"],
                        "source_url": FRAMES.format(r["tag"], r["period"]),
                        "publisher": "SEC, figure tagged by the company", "accession": r["accn"],
                        "quote": ""})
    return out


def from_geo(path: Path, members: set[str]) -> list[dict]:
    """Segments and long-lived assets by country, newest year in the table."""
    rows = [r for r in read_csv(path) if r["ticker"] in members and r["pct"]
            and r["line_type"] in ("segment", "long_lived_assets")]
    newest: dict[tuple, str] = {}
    for r in rows:
        key = (r["ticker"], r["line_type"])
        newest[key] = max(newest.get(key, ""), r["fiscal_year"])
    out = []
    for r in rows:
        share = float(r["pct"]) / 100
        if r["fiscal_year"] != newest[r["ticker"], r["line_type"]] or not 0 < share <= 1:
            continue
        measure = "segment" if r["line_type"] == "segment" else "assets_in"
        place = measure != "segment"
        if place and len(r["iso_codes"]) != 2:
            continue
        out.append({"ticker": r["ticker"], "measure": measure,
                    "label": r["iso_codes"] if place else r["label"], "value": round(share, 4),
                    "unit": "share", "as_of": r["period_end"],
                    "source_url": "https://zenodo.org/records/25561454",
                    "publisher": "MetricsHour, figures the company tagged in its annual report",
                    "accession": r["accession"], "quote": f"{r['label']},{r['amount']},{r['pct']}"})
    return out


def energy_inputs(book: Path, names: dict[str, str]) -> list[dict]:
    """What each industry bought from energy industries for one dollar of output, in 2017."""
    import openpyxl

    sheet = openpyxl.load_workbook(book, read_only=True)["2017"]
    rows = list(sheet.iter_rows(values_only=True))
    codes = next(r for r in rows if r[0] == "Code")
    table = {str(r[0]): r for r in rows if r[0] is not None}
    out = []
    for i, code in enumerate(codes[2:], 2):
        total = table["T008"][i] if code is not None else None
        if str(code) in names and total:
            shares = {say: round((table[c][i] or 0) / total, 4) for c, say in ENERGY.items()}
            out.append({"bea_code": code, "industry": names[str(code)], **shares})
    return out


def reviewed_quotes(path: Path, filings: dict[str, dict], texts: Texts) -> list[dict]:
    """Sentences on regulation, hedging and main plants that were read and chosen by hand."""
    out = []
    with path.open(encoding="utf-8", newline="") as file:
        for r in csv.DictReader(file, delimiter="\t", quoting=csv.QUOTE_NONE):
            if not texts.holds(r["ticker"], r["quote"]):
                raise ValueError(f"{r['ticker']}: this sentence is not in the filing: {r['quote']}")
            source = source_of(filings[r["ticker"]])
            source.pop("published_at")
            out.append({"ticker": r["ticker"], "measure": r["measure"], "label": "sentence",
                        "value": "", "unit": "", **source, "quote": r["quote"]})
    return out


def write(path: Path, rows: list[dict], columns: list[str]) -> None:
    with path.open("w", encoding="utf-8", newline="") as file:
        writer = csv.DictWriter(file, columns, lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data", type=Path, default=Path("/home/user/kgi-data"))
    args = parser.parse_args()
    graph = args.data / "graph"
    members = read_csv(args.data / "impact" / "members.csv")
    filings = {r["ticker"]: r for r in read_csv(graph / "texts_new.csv")}
    texts = Texts(graph / "text_new", filings)
    rows = from_geo(graph / "inputs" / "geo.csv.gz", {m["Symbol"] for m in members})
    rows += from_frames(framed(graph / "frames", *CAPEX), "capital_spending", members)
    rows += from_frames(framed(graph / "frames", *STOCKS), "stocks_of_goods", members)
    for ticker, filing in filings.items():
        if quote := floating(texts.lines(ticker)):
            source = source_of(filing)
            source.pop("published_at")
            rows.append({"ticker": ticker, "measure": "floating_rate_debt", "label": "sentence",
                         "value": "", "unit": "", **source, "quote": quote})
    rows += reviewed_quotes(NEWER / "quotes.tsv", filings, texts)
    rows.sort(key=lambda r: (r["ticker"], r["measure"], str(r["label"])))
    write(ROOT / "data" / "company_facts.csv", rows, COLUMNS)
    names = json.loads((args.data / "impact" / "names.json").read_text())
    book = args.data / "io" / "IOUse_Before_Redefinitions_PRO_2017_Detail.xlsx"
    energy = energy_inputs(book, names)
    write(ROOT / "data" / "energy_inputs.csv", energy, ["bea_code", "industry", *ENERGY.values()])
    print(len(rows), "facts,", len(energy), "industries")


if __name__ == "__main__":
    main()
