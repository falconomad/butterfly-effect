"""Builds the word tables of the reader that are not kept by hand. Run it again only to renew them.

    uv run python study/reader/build_tables.py --db DATA/live/engine.db --cities cities15000.json

cities.csv: GeoNames (geonames.org, CC BY 4.0), as packed in geonamescache on PyPI.
lower.txt: words that English headlines write with a small letter, counted in our own collection.
firms.csv: the names of the companies in dashboard/start.json.
"""

from __future__ import annotations

import argparse
import collections
import csv
import json
import re
import sqlite3
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))
OUT = ROOT / "data" / "reader"
WORD = re.compile(r"[A-Za-z][a-z'’-]*[a-z]|[A-Za-z]")
SUFFIX = re.compile(
    r"(?:,? (?:Inc\.?|Corp\.?|Corporation|Company|Companies|Co\.?|plc|PLC|Ltd\.?|Limited|N\.?V\.?|"
    r"S\.?A\.?|Group|Holdings?|International|Incorporated|Technologies|Industries|\(.*\)|& Co\.?|"
    r"The|Class [ABC]|Enterprises|Platforms|Brands|Systems))+$"
)
# Company names that are also everyday words, places or persons: only the full name counts.
COMMON = {
    "target",
    "gap",
    "visa",
    "block",
    "match",
    "ball",
    "fox",
    "news",
    "ford",
    "public",
    "carrier",
    "general",
    "electric",
    "southern",
    "international",
    "progressive",
    "west",
    "first",
    "the",
    "american",
    "united",
    "dominion",
    "crown",
    "fair",
    "dover",
    "garmin",
    "jacobs",
    "teradyne",
    "best",
    "loews",
    "cooper",
    "cummins",
    "allegiant",
    "centene",
    "discover",
    "paramount",
    "hunt",
    "jack",
    "henry",
    "charles",
    "willis",
    "marsh",
    "ross",
    "waters",
    "pool",
    "pentair",
    "church",
    "steel",
    "realty",
    "weyerhaeuser",
    "simon",
    "regency",
    "host",
    "equity",
    "essex",
    "federal",
    "extra",
    "digital",
    "camden",
    "iron",
    "mountain",
    "welltower",
    "ventas",
    "kimco",
    "viatris",
    "baxter",
    "amcor",
    "old",
    "live",
    "nation",
    "global",
    "payments",
    "edison",
    "xylem",
    "eaton",
    "genuine",
    "parts",
    "state",
    "street",
    "keys",
    "truist",
    "principal",
    "travelers",
    "hartford",
    "assurant",
    "everest",
    "arch",
    "brown",
    "analog",
    "monolithic",
    "emerson",
    "trade",
    "desk",
    "apa",
    "on",
    "entergy",
    "evergy",
    "linde",
    "mosaic",
    "smurfit",
    "nucor",
    "aes",
    "axon",
    "corning",
    "gen",
    "nrg",
    "waste",
    "republic",
    "dow",
}


# Short names that the news uses and the list does not have, and short names that mean other things.
ALSO = {
    "MU": "Micron",
    "XOM": "Exxon|Exxon Mobil",
    "KO": "Coca-Cola|Coke",
    "DAL": "Delta Air|Delta Airlines",
    "C": "Citi|Citibank",
    "GOOGL": "Google|YouTube|Waymo",
    "META": "Facebook|Instagram|WhatsApp",
    "AMZN": "AWS",
    "UPS": "UPS",
    "GE": "GE",
    "GM": "GM",
    "F": "Ford Motor Co",
    "JPM": "JPMorgan|JP Morgan",
    "BAC": "BofA",
    "AMD": "AMD",
    "GS": "Goldman",
    "FCX": "Freeport",
    "NVDA": "NVIDIA",
    "OXY": "Occidental",
    "UAL": "United Airlines",
    "LUV": "Southwest Airlines",
    "MCD": "McDonald's",
    "JNJ": "J&J",
    "PFE": "Pfizer",
    "UNH": "UnitedHealthcare",
    "DIS": "Disney",
    "PG": "P&G",
    "BMY": "Bristol-Myers",
    "MRNA": "Moderna",
    "SLB": "SLB",
    "CF": "CF Industries",
    "MOS": "Mosaic Co",
    "AES": "AES Corp",
    "WBD": "Warner Bros|Warner Bros Discovery",
    "PSKY": "Paramount Skydance",
    "HPE": "HPE",
    "TSLA": "SolarCity",
    "GILD": "Gilead",
    "LLY": "Eli Lilly",
    "MRVL": "Marvell",
    "VLO": "Valero",
    "STX": "Seagate",
    "SMCI": "Super Micro",
    "NEM": "Newmont Mining",
    "EL": "Estee Lauder",
    "IFF": "IFF",
    "KHC": "Kraft",
    "WDC": "WDC",
    "CEG": "Constellation Energy",
    "LMT": "Lockheed",
    "NOC": "Northrop",
    "HII": "Huntington Ingalls",
    "AIG": "AIG",
    "TMUS": "T-Mobile",
    "HD": "Home Depot",
}
NOT_ALONE = {
    "Coherent",
    "Rocket",
    "Carnival",
    "Booking",
    "Williams",
    "Constellation",
    "Flex",
    "Tyler",
    "Lennox",
    "Hubbell",
    "Rollins",
    "Ferguson",
    "Roper",
    "Stryker",
    "Lilly",
    "Expeditors",
    "CoStar",
    "Apollo",
    "Insulet",
    "Danaher",
    "Vistra",
    "Meta",
    "F5",
    "Dell",
    "CME",
    "BXP",
}


def cities(source: Path, lower: set[str]) -> None:
    raw = json.loads(source.read_text(encoding="utf-8")).values()
    best: dict[str, list] = collections.defaultdict(list)
    for city in raw:
        best[city["name"]].append((city["population"], city["countrycode"]))
    rows = []
    for name, found in best.items():
        found.sort(reverse=True)
        people, code = found[0]
        others = [p for p, c in found[1:] if c != code]
        if people < 150_000 or (others and others[0] * 4 > people) or len(name) < 4:
            continue
        if name.lower() in lower or re.search(r"[^\w' .-]", name):
            continue
        rows.append((name, code, people))
    with (OUT / "cities.csv").open("w", encoding="utf-8", newline="") as f:
        out = csv.writer(f, lineterminator="\n")
        out.writerow(["name", "country", "people"])
        out.writerows(sorted(rows))


def lower_words(db: Path) -> set[str]:
    small, large = collections.Counter(), collections.Counter()
    con = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
    for (title,) in con.execute(
        "select title from document where json_extract(payload,'$.language')='en'"
        " or source != 'gdelt'"
    ):
        words = WORD.findall(title)[1:]
        long = [w for w in words if len(w) > 3]
        if len(long) < 4 or sum(w[0].islower() for w in long) < 0.55 * len(long):
            continue  # Every Word Has A Capital: it tells nothing
        for word in words:
            (small if word[0].islower() else large)[word.lower()] += 1
    keep = {w for w, n in small.items() if n >= 2 and n > 1.5 * large[w] and len(w) > 1}
    (OUT / "lower.txt").write_text("\n".join(sorted(keep)) + "\n", encoding="utf-8")
    return keep


def firms() -> None:
    raw = json.loads((ROOT / "dashboard" / "start.json").read_text(encoding="utf-8"))["companies"]
    rows = []
    for ticker, name, *_ in raw:
        full = re.sub(r"^The ", "", name.replace(".com", ""))
        short = SUFFIX.sub("", full).strip()
        names = {full, short} if short.lower() not in COMMON and len(short) > 2 else {full}
        names |= set(ALSO.get(ticker, "").split("|")) - {""}
        names -= NOT_ALONE - {"Meta", "Dell"}
        rows.append((ticker, "|".join(sorted(n for n in names if n.lower() not in COMMON))))
    with (OUT / "firms.csv").open("w", encoding="utf-8", newline="") as f:
        out = csv.writer(f, lineterminator="\n")
        out.writerow(["ticker", "names"])
        out.writerows(sorted(r for r in rows if r[1]))


def main() -> None:
    ask = argparse.ArgumentParser(description=__doc__)
    ask.add_argument("--db", type=Path, required=True)
    ask.add_argument("--cities", type=Path, required=True)
    args = ask.parse_args()
    OUT.mkdir(parents=True, exist_ok=True)
    cities(args.cities, lower_words(args.db))
    firms()


if __name__ == "__main__":
    main()
