"""Point-in-time China revenue share of S&P 500 companies, from their own 10-K filings only.

Steps (each one caches in the data directory, so a run can be repeated or resumed):

  universe   index members 2016-2024 and their SEC filer numbers (CIK)  -> universe.csv
  filings    every 10-K they filed, with SEC's acceptance time          -> filings.csv
  revenue    total revenue exactly as each filing reported it           -> revenue.csv
  documents  the filing itself, taken from a public archive             -> docs/
  extract    China revenue from tagged facts or from the tables         -> exposures.parquet
  sample     random rows to check by reading                            -> sample_<seed>.csv

SEC's www host asks automated clients for company contact details, which this project does not
give, so filings come from the "Edgar 10-Ks" archive on Zenodo (unchanged EDGAR main documents).
Lists, acceptance times and revenue totals come from data.sec.gov. Documents are untrusted input:
they are parsed, never executed. A share is only written when the filing states both numbers.
"""

from __future__ import annotations

import argparse
import csv
import gzip
import hashlib
import json
import random
import re
import time
import zipfile
from collections import defaultdict
from concurrent.futures import ProcessPoolExecutor
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from pathlib import Path

from .http import Client

DATA = Path("/home/user/kgi-data/exposures")
LISTS = Path("/home/user/falconomad/kaibot/src/kaibot/ingest/sp500")
FIRST, LAST = date(2016, 1, 1), date(2024, 12, 31)
FILED_FROM = "2015-01-01"
SUBMISSIONS = "https://data.sec.gov/submissions/{}"
FACTS = "https://data.sec.gov/api/xbrl/companyfacts/CIK{:010d}.json"
CURRENT_CIKS = (
    "https://raw.githubusercontent.com/datasets/s-and-p-500-companies/main/data/constituents.csv"
)
MORE_CIKS = (
    "https://raw.githubusercontent.com/jadchaar/sec-cik-mapper/main/mappings/stocks/"
    "ticker_to_cik.json"
)
ZENODO = {
    2015: 13872511, 2016: 13872528, 2017: 13872585, 2018: 13872601, 2019: 13872609,
    2020: 13872611, 2021: 13872655, 2022: 13872647, 2023: 13872783, 2024: 13872663,
}
ORIGINAL = {"10-K", "10-KT", "10-K405"}
FORMS = ORIGINAL | {"10-K/A", "10-KT/A"}

# Company id -> filer numbers, for companies that left the index, whose ticker was reused, or that
# changed filer number in a reorganisation (oldest first). Each is checked in `filings`: the filer's
# name is stored next to the ticker, and members without a 10-K are listed in universe_gaps.csv.
CIKS: dict[str, list[int]] = {
    "AABA": [1011006], "ABMD": [815094], "ADS": [1101215], "ADT": [1546640], "AET": [1122304],
    "AGN": [1578845], "ALXN": [899866], "ANDV": [50104], "APC": [773910], "ARG": [804212],
    "ATVI": [718877], "BBBY": [886158], "BCR": [9892], "BRCM": [1054374], "BXLT": [1620546],
    "CA": [356028], "CAM": [941548], "CCE": [1491675], "CELG": [816284], "CERN": [804753],
    "CHK": [895126], "COL": [1137411], "CPGX": [1629995], "CSRA": [1646383], "CTLT": [1596783],
    "CTXS": [877890], "CVC": [1053112], "CXO": [1358071], "DD#2017": [30554], "DISH": [1001082],
    "DNB": [1115222], "DO": [949039], "DOW#2017": [29915], "DRE": [783280], "EMC": [790070],
    "ENDP": [1593034], "ESRX": [1532063], "ESV": [314808], "ETFC": [1015780], "EVHC": [1678531],
    "FBHS": [1519751], "FLIR": [354908], "FRC": [1132979], "FTR": [20520], "GAS": [1004155],
    "GGP": [1496048], "GMCR": [909954], "GPS": [39911], "HAR": [800459], "HFC": [48039],
    "HOT": [316206], "INFO": [1598014], "KSU": [54480], "LLTC": [791907],
    "LM": [704051], "LVLT": [794323], "MJN": [1452575], "MNK": [1567892], "MON": [1110783],
    "MRO": [101778], "MXIM": [743316], "MYL": [1623613], "NBL": [72207], "NFX": [912750],
    "NLSN": [1492633], "PBCT": [1378946], "PCL": [849213], "PCP": [79958], "POM": [1135971],
    "PX": [884905], "PXD": [1038357], "RAI": [1275283], "RHT": [1087423], "RTN": [1047122],
    "SBNY": [1288784], "SCG": [754737], "SE": [1373835], "SIVB": [719739], "SNDK#2016": [1000180],
    "SNI": [1430602], "SPLS": [791519], "SRCL": [861878], "STI": [750556], "STJ": [203077],
    "SWN": [7332], "TE": [350563], "TIF": [98246], "TSS": [721683], "TWC": [1377013],
    "TWTR": [1418091], "TWX": [1105705], "VAR": [203527], "VIAB": [1339947], "WCG": [1279363],
    "WFM": [865436], "WRK": [1636023, 1732845], "WYND": [1361658], "XEC": [1168054],
    "XL": [875159], "XLNX": [743988], "XRX": [108772, 1770450], "FTI": [1135152, 1681459],
    "DXC": [23082, 1688568], "AVGO": [1441634, 1649338, 1730168], "DIS": [1001039, 1744489],
    "CI": [701221, 1739940], "BKR": [808362, 1701605], "JCI": [53669, 833444],
    "GOOGL": [1288776, 1652044], "FOXA": [1308161, 1754301], "APA": [6769, 1841666],
    "BLK": [1364742, 2012383], "BG": [1144519, 1996862], "LIN": [1707925], "TRIP": [1526520],
    "LLL": [1056239, 1039101], "XOM": [34088],
}
# Filer number -> first day on which the next number in CIKS files for the listed company. Later
# filings of the old number (now a subsidiary) and earlier ones of the new are not this company's.
REPLACED = {
    1636023: "2018-11-02", 108772: "2019-07-31", 1135152: "2017-03-01", 23082: "2017-04-03",
    1441634: "2016-02-01", 1649338: "2018-04-04", 1001039: "2019-03-20", 701221: "2018-12-20",
    808362: "2017-07-03", 53669: "2016-09-06", 1288776: "2015-10-02", 1308161: "2019-03-19",
    6769: "2021-03-01", 1364742: "2024-10-01", 1144519: "2023-11-01", 1056239: "2017-01-01",
}


# ------------------------------------------------------------------ small helpers


def read_csv(path: Path) -> list[dict[str, str]]:
    with path.open(newline="", encoding="utf-8") as fh:
        return list(csv.DictReader(x for x in fh if x.strip() and not x.startswith("#")))


def write_csv(path: Path, rows: list[dict], columns: list[str]) -> None:
    tmp = path.with_suffix(path.suffix + ".tmp")
    with tmp.open("w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, columns, lineterminator="\n", extrasaction="ignore")
        w.writeheader()
        w.writerows(rows)
    tmp.replace(path)


def cached_json(client: Client, url: str, path: Path):
    if not path.exists():
        path.parent.mkdir(parents=True, exist_ok=True)
        body = client.get(url).content
        json.loads(body)
        path.write_bytes(gzip.compress(body))
    return json.loads(gzip.decompress(path.read_bytes()))


# ------------------------------------------------------------------ universe


def spells(changes: list[dict], ticker_map: list[dict]) -> list[tuple[str, str, date, date | None]]:
    """(company, ticker, start, end) of each index membership; end is the first day outside."""
    aliases = defaultdict(list)
    for r in ticker_map:
        aliases[r["ticker"]].append((date.fromisoformat(r["until"]), r["company"], r["kind"]))

    def company(ticker: str, day: date) -> str:
        for until, name, _ in sorted(aliases.get(ticker, [])):
            if day <= until:
                return name if name == ticker else company(name, until + timedelta(1))
        return ticker

    second = {"GOOG", "FOX", "NWS", "UA", "DISCK"}  # second share classes of a listed company
    current: set[str] = set()
    open_: dict[str, tuple[str, date]] = {}
    out = []
    for r in changes:
        day = date.fromisoformat(r["date"])
        current -= set(filter(None, r["removed"].split(",")))
        current |= set(filter(None, r["added"].split(",")))
        now = {}
        for t in sorted(current - second):
            c = company(t, day)
            dup = any(k == "dup" and day <= u for u, _, k in aliases.get(t, []))
            if not dup or c not in now:
                now[c] = t
        for c in [c for c in open_ if c not in now or now[c] != open_[c][0]]:
            t, start = open_.pop(c)
            out.append((c, t, start, day))
        for c, t in now.items():
            open_.setdefault(c, (t, day))
    out += [(c, t, start, None) for c, (t, start) in open_.items()]
    return sorted(x for x in out if x[2] <= LAST and (x[3] is None or x[3] > FIRST))


def build_universe(data: Path, lists: Path) -> None:
    inputs = data / "inputs"
    inputs.mkdir(parents=True, exist_ok=True)
    for name in ("changes.csv", "ticker_map.csv"):
        if not (inputs / name).exists():
            (inputs / name).write_bytes((lists / name).read_bytes())
    client = Client(0.5)
    for url, name in ((CURRENT_CIKS, "constituents.csv"), (MORE_CIKS, "ticker_to_cik.json")):
        if not (inputs / name).exists():
            (inputs / name).write_bytes(client.get(url).content)
    current = {r["Symbol"]: int(r["CIK"]) for r in read_csv(inputs / "constituents.csv")}
    more = {k: int(v) for k, v in json.loads((inputs / "ticker_to_cik.json").read_text()).items()}
    rows, gaps = [], []
    for c, t, start, end in spells(
        read_csv(inputs / "changes.csv"), read_csv(inputs / "ticker_map.csv")
    ):
        if c in CIKS:
            ciks, how = CIKS[c], "by hand"
        elif c in current:
            ciks, how = [current[c]], "current member list"
        elif c in more:
            ciks, how = [more[c]], "ticker list"
        else:
            gaps.append({"company": c, "ticker": t, "problem": "no CIK found"})
            continue
        for cik in ciks:
            rows.append({"company": c, "ticker": t, "start": start, "end": end or "",
                         "cik": cik, "mapping": how})
    write_csv(data / "universe.csv", rows, ["company", "ticker", "start", "end", "cik", "mapping"])
    write_csv(data / "universe_gaps.csv", gaps, ["company", "ticker", "problem"])
    print(f"{len({r['company'] for r in rows})} companies, {len({r['cik'] for r in rows})} CIKs,"
          f" {len(gaps)} unmapped")


# ------------------------------------------------------------------ filings


def filing_rows(doc: dict) -> list[dict]:
    keep = ("accessionNumber", "form", "acceptanceDateTime", "filingDate", "reportDate",
            "primaryDocument")
    return [dict(zip(keep, v, strict=True)) for v in zip(*(doc[k] for k in keep), strict=True)]


def build_filings(data: Path) -> None:
    client = Client(0.25)
    universe = read_csv(data / "universe.csv")
    company = {int(r["cik"]): r["company"] for r in universe}
    starts = {CIKS[c][i + 1]: REPLACED[old]
              for c, ciks in CIKS.items() for i, old in enumerate(ciks[:-1])}
    rows = []
    for cik in sorted(company):
        name = f"CIK{cik:010d}.json"
        doc = cached_json(client, SUBMISSIONS.format(name), data / "submissions" / f"{name}.gz")
        found = filing_rows(doc["filings"]["recent"])
        for old in doc["filings"]["files"]:
            if old["filingTo"] >= FILED_FROM:
                found += filing_rows(cached_json(
                    client, SUBMISSIONS.format(old["name"]),
                    data / "submissions" / f"{old['name']}.gz"))
        for f in found:
            accepted = f["acceptanceDateTime"]
            if f["form"] in FORMS and FILED_FROM <= accepted[:10] and accepted < "2025-01-01T05":
                if f["filingDate"] > LAST.isoformat():
                    continue
                if not starts.get(cik, "") <= accepted[:10] < REPLACED.get(cik, "9999"):
                    continue
                rows.append({
                    "company": company[cik], "cik": cik, "filer": doc["name"], "accession": f["accessionNumber"],
                    "form": f["form"], "accepted_at": accepted, "filed": f["filingDate"],
                    "fiscal_year_end": f["reportDate"], "document": f["primaryDocument"],
                })
    rows.sort(key=lambda r: (r["cik"], r["accepted_at"]))
    write_csv(data / "filings.csv", rows, ["company", "cik", "filer", "accession", "form", "accepted_at",
                                           "filed", "fiscal_year_end", "document"])
    print(f"{len(rows)} filings of {len({r['cik'] for r in rows})} filers")


# ------------------------------------------------------------------ revenue totals

REVENUE_TAGS = [
    "Revenues", "RevenueFromContractWithCustomerExcludingAssessedTax",
    "RevenueFromContractWithCustomerIncludingAssessedTax", "SalesRevenueNet",
    "SalesRevenueGoodsNet", "SalesRevenueServicesNet", "RevenuesNetOfInterestExpense",
    "RealEstateRevenueNet", "HealthCareOrganizationRevenue", "OilAndGasRevenue",
    "ElectricUtilityRevenue", "RegulatedAndUnregulatedOperatingRevenue",
    "FoodAndBeverageRevenue", "ContractsRevenue", "TechnologyServicesRevenue",
    "RevenueMineralSales", "RefiningAndMarketingRevenue", "UtilityRevenue", "SalesRevenueEnergyServices",
    "RevenuesExcludingInterestAndDividends", "AdvertisingRevenue", "LicensesRevenue",
]


def true_year_end(listed: str, facts: list[tuple]) -> str:
    """SEC's list sometimes gives another date as the period; the newest full year then decides."""
    full = [end for _, _, days, end, _ in facts if 340 <= days <= 380]
    if not full or not listed:
        return listed or max((f[3] for f in facts), default=listed)
    day = date.fromisoformat
    if any(abs((day(e) - day(listed)).days) <= 10 for e in full):
        return listed
    newest = max(full)
    return newest if 0 <= (day(listed) - day(newest)).days <= 100 else listed


def build_revenue(data: Path) -> None:
    client = Client(0.25)
    filings = read_csv(data / "filings.csv")
    wanted = {r["accession"]: r["fiscal_year_end"] for r in filings}
    out = data / "revenue"
    out.mkdir(exist_ok=True)
    rows = []
    for cik in sorted({int(r["cik"]) for r in filings}):
        path = out / f"{cik}.json"
        if not path.exists():
            try:
                facts = client.get(FACTS.format(cik)).json()["facts"].get("us-gaap", {})
            except Exception as exc:
                if "404" not in str(exc):
                    raise
                facts = {}
            path.write_text(json.dumps([
                [f["accn"], tag, unit, f["start"], f["end"], f["val"]]
                for tag in REVENUE_TAGS for unit, fs in facts.get(tag, {}).get("units", {}).items()
                for f in fs if f["accn"] in wanted and "start" in f
            ]))
        by_filing = defaultdict(list)
        for accn, tag, unit, start, end, val in json.loads(path.read_text()):
            if accn in wanted:
                days = (date.fromisoformat(end) - date.fromisoformat(start)).days
                by_filing[accn].append((tag, unit, days, end, val))
        for accn, facts in by_filing.items():
            for tag, unit, days, end, val in facts:
                year_end = true_year_end(wanted[accn], facts)
                if abs((date.fromisoformat(end) - date.fromisoformat(year_end)).days) <= 10 and (
                        80 <= days <= 380):
                    rows.append({"accession": accn, "tag": tag, "unit": unit, "days": days,
                                 "end": end, "value": val})
    write_csv(data / "revenue.csv", rows, ["accession", "tag", "unit", "days", "end", "value"])
    print(f"{len(rows)} totals for {len({r['accession'] for r in rows})} filings")


# ------------------------------------------------------------------ documents


def build_documents(data: Path, years=tuple(ZENODO)) -> None:
    """Take the needed filings out of each monthly archive, then delete the archive."""
    client = Client(1.0)
    wanted = {r["accession"].replace("-", "") for r in read_csv(data / "filings.csv")}
    docs, zips = data / "docs", data / "zips"
    docs.mkdir(exist_ok=True)
    zips.mkdir(exist_ok=True)
    for year in years:
        record = ZENODO[year]
        files = None
        for month in range(1, 13):
            done = data / "docs" / f"done-{year}-{month:02d}"
            if done.exists():
                continue
            path = zips / f"{year}-{month:02d}.zip"
            if files is None and not path.exists():
                meta = client.get(f"https://zenodo.org/api/records/{record}").json()
                files = {f["key"]: f for f in meta["files"]}
            if not path.exists():
                f = files.get(f"{month:02d}.zip")
                if f is None:
                    print(f"{year}-{month:02d}: not in the archive")
                    continue
                body = client.get(f["links"]["self"]).content
                if "md5:" + hashlib.md5(body).hexdigest() != f["checksum"]:
                    raise ValueError(f"checksum mismatch: {year}-{month:02d}")
                path.write_bytes(body)
            n = 0
            with zipfile.ZipFile(path) as z:
                for info in z.infolist():
                    stem = Path(info.filename).name.partition(".")[0]
                    if stem in wanted and info.file_size < 200_000_000:
                        (docs / f"{stem}.gz").write_bytes(gzip.compress(z.read(info), 5))
                        n += 1
            done.write_text(str(n))
            path.unlink()
            print(f"{year}-{month:02d}: {n} filings", flush=True)


# ------------------------------------------------------------------ reading one filing

NUMBER = re.compile(r"^\(?\$?\s*\(?(\d{1,3}(?:,\d{3})+|\d+)?(\.\d+)?\)?\s*%?\)?$")
SPACE = re.compile(r"[\s\u00a0\u200b\u2003\u2009\ufeff]+")
CHINA = re.compile(r"china|\bprc\b|people.?s republic", re.IGNORECASE)
NOT_CHINA = re.compile(
    r"exclu|other than|outside|except|\bex[- ]|\bnon[- ]?|without|indochina|south china sea|"
    r"china (?:grove|lake|spring)|rest of|other asia", re.IGNORECASE)
HONG_KONG = re.compile(r"hong ?kong", re.IGNORECASE)
TAIWAN = re.compile(r"taiwan|greater ?china|\bgc\b", re.IGNORECASE)
ASIA = re.compile(r"asia|\bapac\b|\bapj\b|far east|\baap\b|pacific rim", re.IGNORECASE)
# What may stand next to "China" in a row label that still means China alone.
FILLER = re.compile(
    r"china|people.?s republic of|\bprc\b|mainland|greater|total|hong ?kong|taiwan|maca[ou]|"
    r"includ\w*|\band\b|\bthe\b|\bof\b|\bin\b|\bto\b|\bfrom\b|\bour\b|net|sales|revenues?|division|segment|region|"
    r"customers?|external|third part\w+|operations|footnote|note|\bsar\b|\bs\.?a\.?r\.?\b|[^a-z]|"
    r"\b[a-z]\b", re.IGNORECASE)
REVENUE_WORD = re.compile(r"revenue|sales", re.IGNORECASE)
NOT_REVENUE = re.compile(r"cost of|percent|growth|deferred|receivable|expense|income from", re.IGNORECASE)
MAIN_TAGS = ("Revenues", "SalesRevenueNet", "RevenuesNetOfInterestExpense",
             "RevenueFromContractWithCustomerExcludingAssessedTax",
             "RevenueFromContractWithCustomerIncludingAssessedTax", "SalesRevenueGoodsNet",
             "RealEstateRevenueNet", "HealthCareOrganizationRevenue", "OilAndGasRevenue",
             "RegulatedAndUnregulatedOperatingRevenue", "SalesRevenueServicesNet")
GEOGRAPHY_AXES = {"statementgeographicalaxis", "geographicalaxis"}
SEGMENT_AXES = {"statementbusinesssegmentsaxis", "segmentsaxis", "subsegmentsaxis"}
SCOPES = ("china", "china_incl_hk", "greater_china")
NEUTRAL = {"operatingsegmentsmember", "reportablesegmentmember", "reportablesubsegmentsmember",
           "geographicconcentrationriskmember", "reportablegeographicalcomponentsmember"}


def squash(text: str) -> str:
    return SPACE.sub(" ", text).strip()


def china_scope(label: str) -> str | None:
    """Scope of a row label or member name: a China scope, asia_pacific_only, or None."""
    text = re.sub(r"(?<=[a-z])(?=[A-Z])", " ", label)
    text = re.sub(r"\bMember\b|\(\s*\w{1,2}\s*\)", " ", text)
    text = re.sub(r"[(,]?\s*exclu\w+(?: of)?\s+(?:hong ?kong|taiwan|maca[ou]|and|,|\s)+\)?", " ", text,
                  flags=re.IGNORECASE)
    if CHINA.search(text) and not NOT_CHINA.search(text):
        if FILLER.sub("", text).strip() == "":
            if TAIWAN.search(text):
                return "greater_china"
            return "china_incl_hk" if HONG_KONG.search(text) else "china"
        return "asia_pacific_only" if len(text) < 90 else None  # China together with others
    if ASIA.search(text) and len(text) < 90:
        return "asia_pacific_only"
    return None


@dataclass
class Row:
    label: str
    values: list[tuple[int, float, bool]]  # (column, number, is a percentage)
    cells: list[tuple[int, int, str]]  # (first column, last column, text)


@dataclass
class Hit:
    how: str  # tagged | table | table_columns | percent_table | tagged_percent
    scope: str
    label: str
    value: float | None
    total: float | None
    share: float
    tag: str
    quote: str
    adds_up: bool = False


@dataclass
class Reading:
    hits: list[Hit] = field(default_factory=list)
    asia: str = ""  # label of the Asia row, when only the region is given
    mentions: str = ""  # a sentence that gives a China revenue number in words
    unread: str = ""  # a printed China revenue line that did not match the company total
    has_statements: bool = False
    total: float | None = None
    total_tag: str = ""
    members: str = ""
    printed_total: bool = False
    note: str = ""  # China defined with Hong Kong or Taiwan in a footnote


def text_before(table) -> str:
    """The last few hundred characters printed before a table."""
    parts: list[str] = []
    node = table
    for _ in range(5):
        for n, p in enumerate(node.itersiblings(preceding=True)):
            if isinstance(p.tag, str):
                parts.append(squash(" ".join(p.itertext()))[-700:])
            if sum(map(len, parts)) > 400 or n > 12:
                break
        node = node.getparent()
        if node is None or sum(map(len, parts)) > 150:
            break
    return " ".join(reversed(parts))[-700:]


def read_table(table) -> list[Row]:
    rows = []
    for tr in table.iter("tr"):
        col, cells = 0, []
        for td in tr:
            if td.tag not in ("td", "th"):
                continue
            try:
                span = max(1, min(60, int(td.get("colspan") or 1)))
            except ValueError:
                span = 1
            text = squash(" ".join(td.itertext()))
            if text:
                cells.append((col, col + span - 1, text))
            col += span
        if not cells:
            continue
        label, values = "", []
        for n, (a, _, text) in enumerate(cells):
            m = NUMBER.match(text.replace(" ", ""))
            if m and (m.group(1) or m.group(2)):
                number = float((m.group(1) or "0").replace(",", "") + (m.group(2) or ""))
                after = cells[n + 1][2] if n + 1 < len(cells) else ""
                percent = "%" in text or after.lstrip(")").strip().startswith("%")
                values.append((a, -number if "(" in text else number, percent))
            elif text in ("-", "—", "–", "$—", "$ —", "*"):
                values.append((a, 0.0, False))
            elif not values and text not in ("$", "%"):
                label = squash(label + " " + text)
        rows.append(Row(label, values, cells))
    return rows


def money(row: Row) -> list[tuple[int, float]]:
    return [(c, v) for c, v, pct in row.values if not pct]


def is_total(value: float, total: float) -> float | None:
    """The scale (1, 1e3, 1e6, 1e9) at which a table number is this total, else None."""
    for scale in (1e6, 1e3, 1.0, 1e9, 1e5, 1e8):
        digits = value * scale
        if value and abs(digits - total) <= max(0.51 * scale if value % 1 == 0 else 0.06 * scale,
                                                1e-9 * total) and value >= (3 if value % 1 else 100):
            return scale
    return None


TOTAL_LABEL = re.compile(
    r"total|consolidated|revenue|sales|year|fiscal|20\d\d|worldwide|as reported|external|company|"
    r"months|twelve", re.IGNORECASE)


def rows_add_up(rows: list[Row], i: int, column: int, target: float) -> bool:
    """True when consecutive rows around row i add up to the total, so the rows split revenue."""
    amounts = []
    for r in rows:
        ms = money(r)
        v = ms[column][1] if column < len(ms) else None
        amounts.append(None if v is None or re.match(r"(sub)?total", r.label, re.IGNORECASE) else v)
    slack = max(2.0, 0.0015 * target)
    for start in range(i, max(-1, i - 40), -1):
        acc = 0.0
        for j in range(start, min(len(rows), start + 60)):
            if amounts[j] is None or (abs(amounts[j] - target) <= 1 and j != i):
                continue
            acc += amounts[j]
            if j >= i and abs(acc - target) <= slack:
                return True
    return False


def percent_share(rows: list[Row], i: int, before: str, head: str, year_end: str) -> float | None:
    """The fiscal year's figure from a table that splits revenue in per cent (columns sum to 100)."""
    mine = [v for _, v, _ in rows[i].values]
    if not mine or not re.search(r"revenue|sales", before + head, re.IGNORECASE) or not all(
            0 <= v < 100 for v in mine) or re.search(
            r"growth|change|increase|asset|income|cost", before.rsplit(". ", 1)[-1], re.IGNORECASE):
        return None
    years: list[int] = []
    top = 0
    for n, r in enumerate(rows[:i]):
        found = [int(y) for _, _, t in r.cells for y in re.findall(r"\b(20[012]\d)\b", t)]
        if len(found) == len(mine) == len(set(found)):
            years, top = found, n + 1
    year = int(year_end[:4] or 0)
    fiscal = year if year in years else year - 1 if years and max(years) == year - 1 else None
    if fiscal is None:
        return None
    k = years.index(fiscal)
    column = [r.values[k][1] for r in rows[top:] if len(r.values) == len(mine)
              and not re.match(r"(sub)?total", r.label, re.IGNORECASE)]
    whole = sum(v for v in column if v < 100)
    marked = any(p for r in rows for _, _, p in r.values) or 100 in column
    base = any(re.match(r"total (?:net )?(?:revenues?|sales)", r.label, re.IGNORECASE) for r in rows[i:])
    return mine[k] / 100 if marked and (97 <= whole <= 103 or (base and whole < 100)) else None


def table_hits(rows: list[Row], totals: dict[str, float], before: str, head: str,
               year_end: str) -> list[Hit]:
    hits = []
    for i, row in enumerate(rows):
        scope = china_scope(row.label)
        if scope is None or scope == "asia_pacific_only":
            continue
        mine = money(row)
        if mine:
            order = list(range(i + 1, min(len(rows), i + 45))) + list(range(i - 1, max(-1, i - 45), -1))
            found = None
            for j in order:
                theirs = money(rows[j])
                if re.search(r"[A-Za-z]{2}", rows[j].label) and not TOTAL_LABEL.search(rows[j].label):
                    continue
                if len(theirs) != len(mine) and len(theirs) < 1:
                    continue
                for k, (col, v) in enumerate(theirs):
                    for tag, total in totals.items():
                        scale = is_total(v, total)
                        if scale is None:
                            continue
                        if len(theirs) == len(mine):
                            pick = k
                        else:
                            near = [n for n, (c, _) in enumerate(mine) if abs(c - col) <= 1]
                            if len(near) != 1:
                                continue
                            pick = near[0]
                        value = mine[pick][1]
                        if 0 <= value < v:
                            found = (value, v, scale, total, tag, pick, j)
                            break
                    if found:
                        break
                if found:
                    break
            if found:
                value, v, scale, total, tag, pick, j = found
                between = rows[min(i, j) + 1:max(i, j)]
                other = [r for r in between if china_scope(r.label) not in (None, "asia_pacific_only")
                         and money(r) and j > i]
                bad = any(NOT_REVENUE.search(r.label) or re.search(
                    r"asset|income|property|profit|expens|ebit|cost|employee|capital", r.label, re.IGNORECASE)
                    for r in between)
                adds = rows_add_up(rows, i, pick, v)
                named = re.match(r"(?:total|consolidated|worldwide|net sales|(?:net )?revenues?|sales)\b|$",
                                 rows[j].label, re.IGNORECASE) and not re.search("bil", rows[j].label, re.IGNORECASE)
                if not other and not bad and (adds or (j > i and named)):
                    hits.append(Hit("table", scope, row.label, value * scale, total,
                                    value * scale / total, tag,
                                    f"{row.label}: {value:g} | {rows[j].label or 'total'}: {v:g}",
                                    adds))
        share = percent_share(rows, i, before, head, year_end)
        if share is not None:
            hits.append(Hit("percent_table", scope, row.label, None, None, share, "",
                            f"{row.label}: {share:.1%} of revenue"))
    # regions across the top, one line per year
    for h, top in enumerate(rows[:12]):
        for a, b, text in top.cells:
            scope = china_scope(text) if len(text) < 60 else None
            if scope in (None, "asia_pacific_only") or (a, text) == (0, top.label):
                continue
            for r in rows[h + 1:]:
                ms = money(r)
                here = [v for c, v in ms if a - 1 <= c <= b + 1]
                for _, v in ms:
                    for tag, total in totals.items():
                        scale = is_total(v, total)
                        inside = [x for c, x in ms if a <= c <= b] or here
                        if scale and len(inside) == 1 and 0 <= inside[0] < v:
                            others = sum(x for _, x in ms) - v
                            hits.append(Hit(
                                "table_columns", scope, text, inside[0] * scale, total,
                                inside[0] * scale / total, tag,
                                f"{text}: {inside[0]:g} | {r.label}: {v:g}",
                                abs(others - v) <= 2))
    return hits


def tagged_facts(tree) -> tuple[dict, list]:
    contexts = {}
    for c in tree.iter("xbrli:context", "context"):
        dims, start, end = {}, None, None
        for e in c.iter():
            if not isinstance(e.tag, str):
                continue
            name = e.tag.rsplit(":", 1)[-1]
            if name == "explicitmember":
                axis = (e.get("dimension") or "").rsplit(":", 1)[-1].lower()
                dims[axis] = squash("".join(e.itertext()))
            elif name == "typedmember":
                dims["typed"] = "typed"
            elif name == "startdate":
                start = squash("".join(e.itertext()))
            elif name == "enddate":
                end = squash("".join(e.itertext()))
        contexts[c.get("id")] = (dims, start, end)
    facts = []
    for e in tree.iter("ix:nonfraction"):
        text = squash("".join(e.itertext())).replace(",", "").replace("$", "").replace(" ", "")
        if (e.get("format") or "").endswith(("zerodash", "fixed-zero", "nocontent", "numdash")):
            text = "0"
        try:
            value = float(text) * 10 ** int(e.get("scale") or 0)
        except ValueError:
            continue
        if e.get("sign") == "-":
            value = -value
        facts.append((e.get("name") or "", e.get("contextref"), value, e))
    return contexts, facts


def full_year(start: str | None, end: str | None, year_end: str, short: bool) -> bool:
    try:
        s, e = date.fromisoformat(start or ""), date.fromisoformat(end or "")
        near = abs((e - date.fromisoformat(year_end)).days) <= 10
    except ValueError:
        return False
    return near and (340 <= (e - s).days <= 380 or (short and 80 <= (e - s).days < 340))


def row_label(element) -> str:
    for up in element.iterancestors("tr"):
        for td in up:
            text = squash(" ".join(td.itertext())) if td.tag in ("td", "th") else ""
            if re.search(r"[A-Za-z]{2}", text):
                return text[:120]
        break
    return ""


def tagged_hits(tree, year_end: str, short: bool) -> tuple[list[Hit], dict[str, float], list[str]]:
    contexts, facts = tagged_facts(tree)
    totals: dict[str, float] = {}
    for name, ref, value, _ in facts:
        dims, start, end = contexts.get(ref, ({"?": ""}, None, None))
        tag = name.rsplit(":", 1)[-1]
        if not dims and tag in REVENUE_TAGS and full_year(start, end, year_end, short):
            totals[tag] = max(value, totals.get(tag, 0))
    total, _ = main_total(totals)
    hits, members = [], set()
    for name, ref, value, e in facts:
        dims, start, end = contexts.get(ref, ({}, None, None))
        if not dims or not full_year(start, end, year_end, short):
            continue
        rest = {a: m for a, m in dims.items() if m.rsplit(":", 1)[-1].lower() not in NEUTRAL}
        tag = name.rsplit(":", 1)[-1]
        percent = tag == "ConcentrationRiskPercentage"
        if percent:
            bench = rest.pop("concentrationriskbenchmarkaxis", "")
            rest.pop("concentrationriskbytypeaxis", None)
            if not REVENUE_WORD.search(bench) or re.search("segment|product", bench, re.IGNORECASE):
                continue
        elif not (tag in REVENUE_TAGS or (REVENUE_WORD.search(tag) and not NOT_REVENUE.search(tag)
                                          and "Percent" not in tag)):
            continue
        if len(rest) != 1:
            continue
        axis, member = next(iter(rest.items()))
        if axis not in GEOGRAPHY_AXES | SEGMENT_AXES:
            continue
        local = member.rsplit(":", 1)[-1]
        members.add(local)
        scope = "china" if member == "country:CN" else china_scope(local)
        if scope in (None, "asia_pacific_only"):
            continue
        shown = row_label(e)
        seen = china_scope(shown)
        if scope == "china" and seen in ("china_incl_hk", "greater_china"):
            scope = seen
        if member == "country:CN" and seen == "asia_pacific_only" and CHINA.search(shown):
            continue  # tagged China, but the printed line adds other countries
        label = f"{member} [{shown}]" if shown else member
        if percent:
            if 0 <= value < 1:
                hits.append(Hit("tagged_percent", scope, label, None, None, value, name,
                                f"{shown}: {value:.1%}"))
        elif total and 0 <= value < total:
            base = totals.get(tag, 0)  # the same tag's company total, unless it covers only a part
            base = base if base >= 0.9 * total and value < base else total
            hits.append(Hit("tagged", scope, label, value, base, value / base, name,
                            f"{shown or local}: {value:.0f} | total: {base:.0f}",
                            axis in GEOGRAPHY_AXES and (seen in SCOPES or not re.search(
                                r"[A-Za-z]{3}", shown) or bool(TOTAL_LABEL.search(shown)))))
    return hits, totals, sorted(members)


def main_total(totals: dict[str, float]) -> tuple[float | None, str]:
    """The filing's total revenue: `Revenues` when used, else the largest of the usual tags."""
    usual = {t: v for t, v in totals.items() if t in MAIN_TAGS} or totals
    if not usual:
        return None, ""
    tag = max(usual, key=lambda t: (usual[t], t == "Revenues"))
    return usual[tag], tag


NOT_SHARE = re.compile(
    r"increas|decreas|grew|grow|declin|tariff|\btax|impair|\binvest|\bown(?:s|ed)|interest in|"
    r"joint venture|purchase|higher|lower|\bup \d|\bdown \d|currency|charge|employees|assets|cash|"
    r"goodwill|milestone|license fee|royalt|capital|expense|acqui|supplier|manufactur|petroleum|"
    r"mobile|telecom|unicom|china (?:national|merchants|southern|eastern|airlines)", re.IGNORECASE)
AMOUNT = (r"(?:approximately |about |nearly |roughly |an estimated )?(?:\$\s?(?P<usd>[\d,]+(?:\.\d+)?)"
          r"(?:\s(?P<unit>million|billion))?|(?P<pct>\d+(?:\.\d+)?)\s?(?:%|percent))")
THE_PRC = (r"(?:the )?(?:mainland |greater |people.s republic of )*china(?:[ -]based customers)?"
           r"(?:,? ?[(/]?(?:including |and |/)?(?:hong kong|taiwan|macau|and|, )+\)?)?")
# "Sales to customers in China, including Hong Kong, accounted for approximately 28% of our net sales"
STATES = re.compile(
    r"(?P<who>(?:\b(?:net |total )*(?:sales|revenues?)(?: from products)?(?: attribut\w+| shipped)? "
    r"(?:in|to|into|from|for) (?:(?:end )?customers (?:located |based )?in |our operations in )?"
    r"|(?:^|[,;)\u2022] |additionally,? |the |of ))"
    + THE_PRC + r"(?:,? including [^,.$%]{0,50},)?(?:,? ?\b(?:in|for) [^.$%;]{0,70}?)?),? ?"
    r"(?:accounted for|represent(?:ed|s|ing)|comprised|constituted|totall?ed|were|was|of)\s+"
    + AMOUNT + r"(?P<rest>[^;]{0,260})", re.IGNORECASE)
# "Of our total revenue for fiscal 2015, approximately 49% ($841.0 million) was attributable to ..."
OF_TOTAL = re.compile(
    r"\bof our total (?:net )?(?:revenues?|sales) (?:for|in) (?:fiscal )?(?P<year>20\d\d) ?, "
    r"(?:approximately |about )?(?P<pct>\d+(?:\.\d+)?) ?% (?:\( ?\$ ?[\d.,]+ (?:million|billion) ?\) )?"
    r"was attributable to customers (?:located |based )?in (?P<who>" + THE_PRC + ")", re.IGNORECASE)
STATED = re.compile(r"\b(?:sales|revenues?) (?:in|to|into|from|for|attribut\w+ to) (?:customers in )?"
                    + THE_PRC + r"[^.$%;]{0,60}\b(?:of|were|was|totaled) " + AMOUNT, re.IGNORECASE)
OF_COMPANY = re.compile(
    r"\bof (?:our |the company.s |its |total |consolidated |worldwide |global |company |annual )*"
    r"(?:net )?(?:operating )?(?:sales|revenues?)\b", re.IGNORECASE)
COUNTRY = re.compile(
    r"japan|korea|germany|france|united kingdom|india\b|brazil|mexico|canada|singapore|malaysia|"
    r"europe|russia|australia|united states|asia|systemwide|segment|third quarter|fourth quarter|"
    r"first quarter|second quarter", re.IGNORECASE)


def sentences(text: str):
    """Sentences that name China together with revenue and an amount."""
    last = -1
    for m in re.finditer(r"\bchina\b|\bPRC\b", text, re.IGNORECASE):
        if m.start() < last:
            continue
        a = max(text.rfind(". ", 0, m.start()) + 2, m.start() - 500, 0)
        b = text.find(". ", m.end())
        last = b + 1 if 0 < b < m.end() + 500 else m.end() + 500
        s = text[a:last].strip()
        if re.search(r"revenue|sales", s, re.IGNORECASE) and re.search(r"\d\s?%|\d percent|\$\s?\d", s):
            yield s


def text_figures(text: str, year_end: str, total: float | None, scale: float | None
                 ) -> tuple[list[Hit], str]:
    """China revenue stated in a sentence, taken only when year and base are both stated."""
    hits, first = [], ""
    for s in sentences(text):
        numbers = len(re.findall(r"\d[\d,.]*", s))
        if not first and (numbers < 25 and not NOT_SHARE.search(s) or STATED.search(s)):
            first = s[:600]
        for m in OF_TOTAL.finditer(s):
            if int(m.group("year")) == int(year_end[:4] or 0):
                scope = "china_incl_hk" if HONG_KONG.search(m.group("who")) else "china"
                hits.append(Hit("text_percent", scope, m.group("who"), None, None,
                                float(m.group("pct")) / 100, "", m.group(0)))
        for m in STATES.finditer(s):
            who, rest = m.group("who"), m.group("rest")
            span = who + rest[:140]
            if re.search(r"quarter|six months|nine months", s, re.IGNORECASE):
                continue
            around = s[max(0, m.start() - 120): m.start() + 380]
            lead = s[max(0, m.start() - 40): m.start()]
            if not re.search(r"(?:^|[,;:)\u2022\u2014] ?|\b(?:our|total|reported|that|and|the|while|"
                             r"includes|as) )$", lead, re.IGNORECASE) and not re.match(
                                 r"(?:Net |Total )?(?:Sales|Revenues?) ", m.group(0)):
                continue
            if (NOT_SHARE.search(span) or COUNTRY.search(span)
                    or not re.search(r"revenue|sales|shipped", who + rest[:90], re.IGNORECASE)):
                continue
            before = s[max(0, m.start() - 60): m.start()]
            if re.search(r"exclud|other than|outside|except", before + who, re.IGNORECASE):
                continue
            years = [int(y) for y in re.findall(r"\b(20[012]\d)\b", rest)] or [
                int(y) for y in re.findall(r"\b(20[012]\d)\b", s[: m.start("who") + len(who)])]
            if not years or years[0] != int(year_end[:4] or 0):
                continue
            scope = "greater_china" if TAIWAN.search(who) else (
                "china_incl_hk" if HONG_KONG.search(who) else "china")
            if m.group("pct"):
                share = float(m.group("pct")) / 100
                if OF_COMPANY.search(rest[:60]) and 0 < share < 1:
                    hits.append(Hit("text_percent", scope, re.sub(r"[ ,]+(?:and)?$", "", squash(who))[:120], None, None, share, "",
                                    around))
            elif total:
                unit = {"million": 1e6, "billion": 1e9}.get((m.group("unit") or "").lower(), scale)
                value = float(m.group("usd").replace(",", "")) * (unit or 0)
                if 0 < value < 0.95 * total and re.search(r"revenue|sales|shipped", who, re.IGNORECASE):
                    hits.append(Hit("text_amount", scope, re.sub(r"[ ,]+(?:and)?$", "", squash(who))[:120], value, total,
                                    value / total, "", around))
    return hits, first


# A definition of China printed with the figures: "(1) China includes Hong Kong", not any mention.
CHINA_NOTE = re.compile(
    r"(?:\(\w{1,2}\)|(?<![\d.])\d\.?|\*)\s*(?:(?:net )?(?:sales|revenues?)[^.;()]{0,30} )?(?:greater )?china,? "
    r"(?:also )?(?:includ|consist|compris)\w*[^.;]{0,80}?(?:hong kong|taiwan)[^.;]{0,60}|"
    r"\bchina (?:\(?which )?(?:also )?(?:includes|consists of|comprises|is comprised of|primarily includes)"
    r"[^.;]{0,80}?(?:hong kong|taiwan)[^.;]{0,60}", re.IGNORECASE)
STATEMENT_ROW = re.compile(
    r"^(total )?(net )?(operating )?(revenues?|sales)(, net|and other income|:)?( \(.{1,12}\))?$", re.IGNORECASE)


def printed_total(tree) -> float | None:
    """Total revenue from the printed income statement, for filings without a usable tag."""
    for t in tree.iter("table"):
        if t.find(".//table") is not None:
            continue
        text = squash(" ".join(t.itertext()))
        if not re.search(r"net (income|earnings|loss|\(loss\))", text, re.IGNORECASE) or not re.search(
                r"per share|per common share", text, re.IGNORECASE):
            continue
        around = text[:400] + squash(" ".join(
            " ".join(p.itertext()) for p in list(t.itersiblings(preceding=True))[:6]
            if isinstance(p.tag, str)))[-600:]
        scale = re.search(r"in (millions|thousands|billions)|(millions|thousands) of", around, re.IGNORECASE)
        if not scale:
            continue
        unit = {"m": 1e6, "t": 1e3, "b": 1e9}[(scale.group(1) or scale.group(2))[0].lower()]
        found = [money(r)[0][1] for r in read_table(t)[:25]
                 if STATEMENT_ROW.match(r.label) and money(r)]
        if found:
            return max(found) * unit
    return None


def read_filing(body: bytes, year_end: str, reported: dict[str, float], short: bool) -> Reading:
    from lxml import etree, html

    parser = html.HTMLParser(huge_tree=True, encoding="utf-8", remove_comments=True)
    try:
        tree = html.fromstring(body, parser=parser)
    except (etree.ParserError, ValueError):
        return Reading()
    out = Reading()
    totals = dict(reported)
    if b"ix:nonfraction" in body.lower():
        tagged, found, members = tagged_hits(tree, year_end, short)
        totals |= found
        out.hits += tagged
        out.members = ";".join(members)[:500]
    if not totals and (printed := printed_total(tree)):
        totals = {"Revenues": printed}
        out.printed_total = True
    out.total, out.total_tag = main_total(totals)
    main = {t: v for t, v in totals.items() if t in MAIN_TAGS and v > 0} or {
        t: v for t, v in totals.items() if v > 0}
    main = {t: v for t, v in main.items() if v >= 0.5 * (out.total or 0)}
    tables = [t for t in tree.iter("table") if t.find(".//table") is None]
    seen_total, scales = 0, defaultdict(int)
    for t in tables:
        text = squash(" ".join(t.itertext()))
        if len(text) < 15:
            continue
        if not out.has_statements and all(re.search(w, text, re.IGNORECASE) for w in (
                r"operati(?:ng|ons)", "financing", "investing", "cash")):
            out.has_statements = bool(
                re.search(r"operating activities.*financing activities", text, re.IGNORECASE)
                or sum(1 for r in read_table(t) if money(r)) >= 12)
        near_china, near_asia = CHINA.search(text), ASIA.search(text)
        if not (near_china or near_asia or (main and seen_total < 5)):
            continue
        rows = read_table(t)
        found = [k for r in rows for _, v in money(r) for x in main.values() if (k := is_total(v, x))]
        seen_total += bool(found)
        for k in found:
            scales[k] += 1
        if near_china:
            before = text_before(t)
            fresh = table_hits(rows, main, before, text[:300], year_end)
            out.hits += fresh
            if not fresh and not out.unread and re.search(
                    r"(?:sales|revenues?)\b", before[-300:] + text[:150], re.IGNORECASE) and not re.search(
                    r"asset|square|stores|propert|tax|income|expense", before[-200:] + text[:150], re.IGNORECASE):
                for r in rows:
                    if china_scope(r.label) in SCOPES and r.values:
                        out.unread = f"{before[-160:]} | {r.label}: " + ", ".join(
                            f"{v:g}" for _, v, _ in r.values[:4])
                        break
        if near_asia and found and not out.asia:
            for r in rows:
                if china_scope(r.label) == "asia_pacific_only" and money(r):
                    out.asia = r.label[:120]
                    break
    text = squash(" ".join(tree.itertext()))
    scale = max(scales, key=lambda k: scales[k]) if scales else None
    figures, out.mentions = text_figures(text, year_end, out.total, scale)
    out.hits += figures
    if m := CHINA_NOTE.search(text):
        out.note = m.group(0)[:300]
    return out


# ------------------------------------------------------------------ all filings -> exposures

COLUMNS = ["cik", "ticker", "company", "accession", "form", "accepted_at", "fiscal_year_end",
           "china_revenue", "total_revenue", "china_share", "china_label", "scope", "revenue_tag",
           "evidence_url", "class", "method", "agreement", "quote", "reason", "in_index"]
HOW = ("tagged", "table", "table_columns", "text_amount", "tagged_percent", "percent_table",
       "text_percent")


def choose(hits: list[Hit]) -> tuple[Hit | None, str]:
    """The best figure and how the filing's other figures compare with it."""
    if not hits:
        return None, ""
    hits = [h for h in hits if h.share > 0]  # a dash or 0 is not evidence of no sales
    if not hits:
        return None, "zero"
    best = min(hits, key=lambda h: (h.value is None, h.how.startswith("text"),
                                    SCOPES.index(h.scope), "mainland" not in h.label.lower(),
                                    not h.adds_up, HOW.index(h.how), -h.share))
    same = [h for h in hits if h is not best and h.scope == best.scope
            and (best.how.startswith("text") or not h.how.startswith("text"))]
    if any(abs(h.share - best.share) > 0.006 + 0.03 * best.share for h in same):
        return best, "conflict"
    if any(h.how != best.how for h in same):
        return best, "confirmed"
    return best, "single"


def judge(filing: dict, reported: dict, short: bool, path: Path) -> dict:
    row = {c: None for c in COLUMNS} | {
        "cik": int(filing["cik"]), "accession": filing["accession"], "form": filing["form"],
        "accepted_at": filing["accepted_at"], "fiscal_year_end": filing["fiscal_year_end"],
        "evidence_url": "https://www.sec.gov/Archives/edgar/data/{}/{}/{}".format(
            filing["cik"], filing["accession"].replace("-", ""), filing["document"]),
        "class": "not_checked",
    }
    if not path.exists():
        return row | {"reason": "filing not in the free archive"}
    reading = read_filing(gzip.decompress(path.read_bytes()), filing["fiscal_year_end"],
                          reported, short)
    hit, agreement = choose(reading.hits)
    if hit:
        scope = hit.scope
        if scope == "china" and reading.note:
            scope = "greater_china" if TAIWAN.search(reading.note) else "china_incl_hk"
        return row | {
            "china_revenue": hit.value, "total_revenue": hit.total, "china_share": hit.share,
            "china_label": hit.label, "scope": scope, "revenue_tag": hit.tag, "class": "measured",
            "method": hit.how, "agreement": agreement, "quote": hit.quote,
            "reason": "footnote: " + reading.note[:200] if scope != hit.scope else None,
        }
    if agreement == "zero":
        reading.unread = reading.unread or reading.hits[0].quote
    if reading.unread or reading.mentions:
        return row | {"class": "not_extracted", "quote": reading.unread or reading.mentions,
                      "scope": "asia_pacific_only" if reading.asia else None,
                      "china_label": reading.asia or None,
                      "reason": "may give a China figure; not turned into a number"}
    if not reading.has_statements:
        return row | {"reason": "financial statements not in the main document"}
    if reading.asia:
        return row | {"class": "not_disclosed", "scope": "asia_pacific_only",
                      "china_label": reading.asia}
    return row | {"class": "not_disclosed", "scope": "not_disclosed"}


def build_exposures(data: Path, workers: int = 4) -> list[dict]:
    totals, periods, ends = defaultdict(dict), defaultdict(int), {}
    revenue = read_csv(data / "revenue.csv")
    for r in revenue:
        periods[r["accession"]] = max(periods[r["accession"]], int(r["days"]))
    for r in revenue:
        if int(r["days"]) >= min(340, periods[r["accession"]]):
            old = totals[r["accession"]].get(r["tag"], 0)
            totals[r["accession"]][r["tag"]] = max(old, float(r["value"]))
            ends[r["accession"]] = r["end"]
    members = defaultdict(list)
    for u in read_csv(data / "universe.csv"):
        members[u["company"]].append((u["start"], u["end"] or "9999", u["ticker"]))
    filings = read_csv(data / "filings.csv")
    rows = []
    with ProcessPoolExecutor(workers) as pool:
        jobs = []
        for f in filings:
            end = ends.get(f["accession"])
            if end and abs((date.fromisoformat(end) - date.fromisoformat(
                    f["fiscal_year_end"] or end)).days) > 10 or not f["fiscal_year_end"]:
                f["fiscal_year_end"] = end or ""
            jobs.append(pool.submit(
                judge, f, totals[f["accession"]], periods[f["accession"]] < 340,
                data / "docs" / f"{f['accession'].replace('-', '')}.gz"))
        for f, job in zip(filings, jobs, strict=True):
            row = job.result()
            day = f["accepted_at"][:10]
            spells_ = sorted(members[f["company"]])
            known = [t for s, _, t in spells_ if s <= day] or [spells_[0][2]]
            row |= {"company": f["filer"], "ticker": known[-1],
                    "in_index": any(s <= day < e for s, e, _ in spells_)}
            rows.append(row)
    return rows


def write_exposures(data: Path, rows: list[dict]) -> None:
    import pyarrow as pa
    import pyarrow.parquet as pq

    kinds = {"cik": pa.int64(), "china_revenue": pa.float64(), "total_revenue": pa.float64(),
             "china_share": pa.float64(), "in_index": pa.bool_(),
             "accepted_at": pa.timestamp("s", tz="UTC"), "fiscal_year_end": pa.date32()}
    schema = pa.schema([(c, kinds.get(c, pa.string())) for c in COLUMNS])
    for r in rows:
        r["accepted_at"] = datetime.fromisoformat(r["accepted_at"])
        end = r["fiscal_year_end"]
        r["fiscal_year_end"] = date.fromisoformat(end) if end else None
    for name, keep in (("exposures", True), ("exposures_amendments", False)):
        part = [r for r in rows if (r["form"] in ORIGINAL) == keep]
        table = pa.Table.from_pylist(part, schema=schema)
        pq.write_table(table, data / f"{name}.parquet")
        print(f"{name}: {len(part)} rows")


def coverage(data: Path) -> list[dict]:
    """For each 1 July: what the members' latest original 10-K accepted by then says about China."""
    import pyarrow.parquet as pq

    by_cik = defaultdict(list)
    for r in pq.read_table(data / "exposures.parquet").to_pylist():
        by_cik[r["cik"]].append(r)
    universe = read_csv(data / "universe.csv")
    out = []
    for year in range(FIRST.year, LAST.year + 1):
        day = date(year, 7, 1)
        ciks = defaultdict(set)
        for u in universe:
            if u["start"] <= day.isoformat() < (u["end"] or "9999"):
                ciks[u["company"]].add(int(u["cik"]))
        count: dict[str, int] = defaultdict(int)
        for numbers in ciks.values():
            known = [r for n in numbers for r in by_cik[n]
                     if timedelta(0) <= day - r["accepted_at"].date() <= timedelta(460)]
            last = max(known, key=lambda r: r["accepted_at"], default=None)
            count[last["class"] if last else "no_filing"] += 1
        total = len(ciks)
        out.append({"year": year, "members": total} | {
            k: f"{count[k] / total:.1%}" for k in
            ("measured", "not_disclosed", "not_extracted", "not_checked", "no_filing")})
    write_csv(data / "coverage.csv", out, list(out[0]))
    return out


def sample(data: Path, seed: int, shares: int = 40, blanks: int = 20) -> Path:
    """A random sample to check by reading the filings; `verdict` is filled in by the reader."""
    import pyarrow.parquet as pq

    rows = pq.read_table(data / "exposures.parquet").to_pylist()
    pick = random.Random(seed)
    order = sorted(rows, key=lambda r: (r["accession"], r["cik"]))
    chosen = pick.sample([r for r in order if r["china_share"] is not None], shares)
    chosen += pick.sample([r for r in order if r["scope"] == "not_disclosed"], blanks)
    path = data / f"sample_{seed}.csv"
    columns = ["ticker", "company", "accession", "fiscal_year_end", "china_revenue",
               "total_revenue", "china_share", "scope", "china_label", "quote"]
    write_csv(path, [r | {"verdict": "", "url": r["evidence_url"]} for r in chosen],
              columns + ["verdict", "url"])
    return path


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    parser.add_argument("step", choices=["all", "universe", "filings", "revenue", "documents",
                                         "extract", "coverage", "sample"])
    parser.add_argument("--data", type=Path, default=DATA)
    parser.add_argument("--lists", type=Path, default=LISTS)
    parser.add_argument("--seed", type=int, default=1)
    args = parser.parse_args(argv)
    args.data.mkdir(parents=True, exist_ok=True)
    steps = {
        "universe": lambda: build_universe(args.data, args.lists),
        "filings": lambda: build_filings(args.data),
        "revenue": lambda: build_revenue(args.data),
        "documents": lambda: build_documents(args.data),
        "extract": lambda: write_exposures(args.data, build_exposures(args.data)),
        "coverage": lambda: print(*coverage(args.data), sep="\n"),
    }
    if args.step == "sample":
        print(sample(args.data, args.seed))
        return
    for name, run in steps.items():
        if args.step in ("all", name):
            started = time.monotonic()
            run()
            print(f"{name}: {time.monotonic() - started:.0f} s", flush=True)


if __name__ == "__main__":
    main()
