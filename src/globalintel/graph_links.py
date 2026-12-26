"""Turns reviewed sentences into data/links.csv. Every quote is checked against the filing text.

    python -m globalintel.graph_links --texts TEXTS --filings FILES... --out data/links.csv

Nothing here decides whether a sentence states a link: a reader did, and the verdicts are in
study/graph/*. This module only finds the exact words again and refuses a link it cannot find.
Method: docs/graph.md.
"""

from __future__ import annotations

import argparse
import csv
import gzip
import json
import re
from pathlib import Path

from globalintel.exposures import ZENODO as ARCHIVE

ROOT = Path(__file__).parents[2]
STUDY = ROOT / "study" / "graph"
NEWER = STUDY / "round2"  # reports filed from October 2025 on, read in December 2026
COLUMNS = ["from", "to", "kind", "link", "confidence", "share", "as_of", "published_at", "quote",
           "source_url", "publisher", "accession", "reader", "status", "newest_report"]
READER = "rule found it, one reader (Claude) accepted it"
LONGEST = 420

# Name of a country as filings write it. Used to check that a quote names the country.
COUNTRIES = {
    "CN": r"China|PRC|Shanghai|Guangzhou", "TW": "Taiwan", "MX": "Mexico", "CA": r"Canad|Ontario",
    "JP": "Japan", "DE": "German", "GB": r"United Kingdom|U\.K\.|\bUK\b|England|Scotland|Wales",
    "IE": "Ireland|Irish", "FR": "France", "IT": "Ital", "ES": "Spain", "NL": "Netherlands",
    "BE": "Belgium", "CH": "Switzerland", "AT": "Austria", "SE": "Sweden", "DK": "Denmark",
    "FI": "Finland", "NO": "Norway", "PL": "Poland", "CZ": "Czech", "HU": "Hungary",
    "RO": "Romania", "PT": "Portugal", "TR": "Turkey|Türkiye", "RU": "Russia", "IL": "Israel",
    "SA": "Saudi Arabia", "AE": r"United Arab Emirates|UAE", "QA": "Qatar", "KW": "Kuwait",
    "EG": "Egypt", "OM": "Oman", "IN": "India", "BD": "Bangladesh", "LK": "Sri Lanka",
    "VN": "Vietnam", "TH": "Thailand", "MY": "Malaysia", "SG": "Singapore", "ID": "Indonesia",
    "PH": "Philippines", "KH": "Cambodia", "KR": "Korea", "AU": "Australia", "NZ": "New Zealand",
    "BR": "Bra[sz]il", "AR": "Argentin", "CL": "Chile", "PE": "Peru", "CO": "Colombia",
    "CR": "Costa Rica", "DO": "Dominican Republic", "ZA": "South Africa", "NG": "Nigeria",
    "KZ": "Kazakhstan", "GH": "Ghana", "SR": "Suriname", "TT": "Trinidad", "PR": "Puerto Rico",
    "HN": "Honduras", "SK": "Slovakia", "SI": "Slovenia", "BG": "Bulgaria", "RS": "Serbia",
    "LT": "Lithuania", "MA": "Morocco", "UA": "Ukraine", "HK": "Hong Kong",
}
# Words that name a commodity. The quote must hold one of them.
COMMODITIES = {
    "copper": r"copper",
    "steel": r"(?<!stainless )steel|stainless steel",
    "aluminium": r"alumin[iu]u?m",
    "natural_gas": r"natural gas",
    "crude_oil": r"crude oil|petroleum(?!-based)|\boil prices",
    "diesel_and_fuel": (
        r"diesel|jet fuel|gasoline|fuel oil|marine fuel|fuel (?:costs|prices|expense)"),
    "electricity": r"electricity",
    "coal": r"\bcoal\b",
    "uranium": r"uranium",
    "lithium": r"lithium(?!-ion)",
    "cobalt": r"cobalt",
    "nickel": r"nickel",
    "rare_earths": r"rare[- ]earth",
    "helium": r"helium",
    "titanium": r"titanium(?! dioxide)",
    "titanium_dioxide": r"titanium dioxide|TiO2",
    "gold": r"\bgold\b",
    "silver": r"\bsilver\b",
    "palladium": r"palladium",
    "platinum": r"platinum",
    "zinc": r"\bzinc\b",
    "tungsten": r"tungsten",
    "gallium_germanium": r"gallium|germanium|indium phosphide",
    "silicon": r"polysilicon|silicon wafers|raw wafers",
    "tantalum": r"tantalum",
    "neon_and_gases": r"\bneon\b|xenon|krypton",
    "cocoa": r"cocoa",
    "sugar": r"\bsugar\b",
    "wheat": r"\bwheat\b|\bflour\b",
    "corn": r"\bcorn\b",
    "soybeans": r"soybean",
    "coffee": r"coffee beans|green coffee|\bcoffee\b",
    "dairy": r"\bdairy\b|\bcheese\b|\bmilk\b|\bbutter\b",
    "beef": r"\bbeef\b|\bcattle\b",
    "pork": r"\bpork\b|\bhogs?\b",
    "poultry": r"chicken|poultry|\bturkey\b",
    "cotton": r"\bcotton\b",
    "vegetable_oils": r"vegetable oils?|palm oil|edible oils?",
    "pulp_and_paper": r"\bpulp\b|paperboard|corrugate|recycled fiber|wood fiber",
    "lumber": r"lumber|\btimber\b",
    "resins_and_plastics": r"\bresins?\b|polyethylene|polypropylene|\bPET\b|plastics?",
    "rubber": r"\brubber\b",
    "cement": r"\bcement\b",
    "ammonia_fertiliser": r"ammonia|fertilizer",
    "phosphate_potash": r"phosphate|potash",
    "ethylene_petrochemicals": r"ethylene\b|petrochemical|petroleum-based|benzene|propylene",
    "semiconductors": r"semiconductors?|integrated circuits|memory chips|\bDRAM\b|microcontroller",
    "glass": r"\bglass\b",
    "leather": r"leather",
    "tobacco_leaf": r"tobacco leaf|leaf tobacco",
    "potatoes": r"potatoes",
    "oats": r"\boats\b",
    "nuts": r"peanuts|almonds|\bnuts\b",
    "hydrogen": r"\bhydrogen\b",
    "iodine_bromine": r"bromine|iodine",
    "lead": r"\blead\b(?= ?[,)]|,? (?:and|acid))",
}
# A named unit that belongs to a member. The parent's own annual report says so.
PARENTS = {"McLane": "BRK.B", "Accredo": "CI"}
SAY = {"d": "confirmed_direct", "i": "confirmed_indirect"}


def verdicts(path: Path) -> dict[int, str]:
    """Number of the sentence -> verdict. A mark right after the number is kept in front."""
    rows = (re.match(r"(\d+)([i?]*)\s*(.*)", line) for line in path.read_text().splitlines())
    return {int(r[1]): f"{r[2]} {r[3]}".strip() for r in rows if r}


def window(text: str, at: int, longest: int = LONGEST) -> str:
    """The part of a long sentence around `at`, cut at spaces: still the exact words."""
    if len(text) <= longest:
        return text
    start = max(0, min(at - longest // 2, len(text) - longest))
    end = min(len(text), start + longest)
    if start:
        start = text.find(" ", start) + 1
    if end < len(text):
        end = text.rfind(" ", start, end)
    return text[start:end]


def find_name(text: str, name: str, spelled: str, labels: list) -> int:
    """Where the partner is named in the sentence, or -1."""
    if spelled:
        return text.find(spelled)
    for label, at in labels:
        if label == name:
            return at
    return text.find(name)


STATED_SHARE = re.compile(
    r"(?:accounted for|represented|comprised|constituted|were|was|percentage of) "
    r"(?:approximately |about |an estimated )?([\d.]+) ?(?:%|percent)[^.]{0,120}?"
    r"(?:sales|revenues?|rent|NOI|ABR)\b", re.IGNORECASE)


def told_share(text: str) -> str:
    """The share of sales when the sentence gives it for one customer in plain words."""
    found = STATED_SHARE.search(text)
    if not found or re.search(r"segment revenue|industry group|Operating segment", found[0]):
        return ""
    return str(round(float(found[1]) / 100, 4))


def partner_links(row: dict, verdict: str) -> list[dict]:
    kind, *targets = verdict.split()
    sure = "medium" if kind.endswith("?") else "high"
    kind = kind.rstrip("?")
    how = "confirmed_indirect" if kind.startswith("indirect_") else "confirmed_direct"
    out, labels = [], json.loads(row["labels"])
    for target in targets:
        name, _, spelled = target.partition("=")
        spelled, _, share = spelled.partition("@") if spelled else ("", "", "")
        if "@" in name:
            name, _, share = name.partition("@")
        name, spelled = name.replace("_", " "), spelled.replace("_", " ")
        out.append({"to": PARENTS.get(name, name), "kind": kind.removeprefix("indirect_"),
                    "link": how, "confidence": sure,
                    "share": share or (told_share(row["text"]) if kind == "customer"
                                       and len(targets) == 1 else ""),
                    "at": find_name(row["text"], name, spelled, labels)})
    return out


def commodity_links(row: dict, verdict: str) -> list[dict]:
    out = []
    for part in verdict.split(";") if verdict != "-" else []:
        verb, names, sure = part.split()
        for name in names.split(","):
            found = re.search(COMMODITIES[name], row["text"], re.IGNORECASE)
            out.append({"to": f"commodity:{name}", "kind": f"{verb}_commodity",
                        "link": "confirmed_indirect" if sure == "low" else "confirmed_direct",
                        "confidence": sure, "at": found.start() if found else -1})
    return out


def plant_links(row: dict, verdict: str) -> list[dict]:
    words = verdict.split()
    flags = words.pop(0) if words and not re.fullmatch("[A-Z]{2}", words[0]) else ""
    out = []
    for code in words or json.loads(row["labels"]):
        found = re.search(COUNTRIES[code], row["text"])
        out.append({"to": f"country:{code}", "kind": "plant_in", "at": found.start() if found else -1,
                    "link": SAY["i" if "i" in flags else "d"],
                    "confidence": "medium" if "?" in flags else "high"})
    return out


class Texts:
    """Filing text by ticker, one block per line."""

    def __init__(self, folder: Path, filings: dict[str, dict]) -> None:
        self.folder, self.filings, self.held = folder, filings, ("", [])

    def lines(self, ticker: str) -> list[str]:
        if self.held[0] != ticker:
            path = self.folder / f"{self.filings[ticker]['acc']}.txt.gz"
            self.held = (ticker, gzip.decompress(path.read_bytes()).decode().split("\n"))
        return self.held[1]

    def holds(self, ticker: str, quote: str) -> bool:
        """Every part of the quote is in one block of the filing, letter for letter."""
        return all(any(part in line for line in self.lines(ticker))
                   for part in quote.split(" … "))


def heading(lines: list[str], at: int) -> str:
    """The sentence above a table that says what its rows are."""
    says = re.compile(r"[^.|]*(?:customers?|wholesalers?|distributors?|tenants?|suppliers)\b[^.|]*", re.IGNORECASE)
    for line in reversed(lines[max(0, at - 14):at]):
        if (found := says.search(line)) and " | " not in line and len(found[0]) > 30:
            return found[0].strip()
    return ""


def source_of(filing: dict) -> dict:
    return {"as_of": filing["fiscal_year_end"], "published_at": filing["filed"],
            "source_url": filing["read_at"], "accession": filing["accession"],
            "publisher": f"{filing['filer'].title()}, annual report ({filing['form']})"}


def reviewed(texts: Texts, refused: list, study: Path = STUDY) -> list[dict]:
    rows = {}
    with gzip.open(study / "candidates.csv.gz", "rt", encoding="utf-8", newline="") as file:
        for r in csv.DictReader(file):
            rows[r["list"], int(r["n"])] = r
    out = []
    for name, file, make in (("partner", "partner_accepts.txt", partner_links),
                             ("commodity", "commodity_verdicts.txt", commodity_links),
                             ("plant", "plant_accepts.txt", plant_links)):
        for n, verdict in verdicts(study / file).items():
            row = rows[name, n]
            for link in make(row, verdict):
                at, text = link.pop("at"), row["text"]
                quote = window(text, max(at, 0)).replace(" ⟂ ", " … ")
                if row["heading"]:
                    head = heading(texts.lines(row["ticker"]), int(row["line"]))
                    quote = f"{head} … {quote}" if head else quote
                if at < 0 or not texts.holds(row["ticker"], quote):
                    refused.append((name, n, row["ticker"], link["to"], at))
                    continue
                out.append({"from": row["ticker"], **link, "quote": quote, "share": link.get("share", ""),
                            **source_of(texts.filings[row["ticker"]]), "reader": READER})
    return out


def extra(texts: Texts, refused: list, study: Path = STUDY) -> list[dict]:
    out = []
    for line in (study / "extra_links.tsv").read_text(encoding="utf-8").splitlines():
        if line.startswith("#"):
            continue
        ticker, kind, to, how, sure, patterns, *given = line.split("\t")
        lines, parts, start = texts.lines(ticker), [], 0
        for pattern in patterns.split(" || "):
            hits = ((i, re.search(pattern, s)) for i, s in enumerate(lines) if i >= start)
            start, found = next(((i, m) for i, m in hits if m), (0, None))
            parts.append(found[0] if found else None)
        if None in parts:
            refused.append(("extra", ticker, to, patterns[:60]))
            continue
        share = given[0].strip("-") if given else ""  # "-": a share that we do not take
        if kind == "customer" and not given:
            told = re.search(r"([\d.]+) ?(?:\| )?(?:%|percent)", parts[-1])
            share = str(round(float(told[1]) / 100, 4)) if told else ""
            if ticker in ("O", "PLD"):  # the table gives percent without the sign
                share = str(round(float(parts[-1].split(" | ")[1 if ticker == "PLD" else 2]) / 100, 4))
        out.append({"from": ticker, "to": to, "kind": kind, "link": SAY[how], "confidence": sure,
                    "share": share, "quote": " … ".join(parts),
                    **source_of(texts.filings[ticker]), "reader": READER})
    return out


def best(rows: list[dict]) -> list[dict]:
    """One row per from, to and kind: the direct and surer one."""
    order = {"high": 0, "medium": 1, "low": 2}
    kept: dict[tuple, dict] = {}
    for r in sorted(rows, key=lambda r: (r.get("status") == "not named again",
                                         not r["accession"], not r["share"],
                                         order[r["confidence"]], r["link"] != "confirmed_direct",
                                         len(r["quote"]))):
        kept.setdefault((r["from"], r["to"], r["kind"]), r)
    return sorted(kept.values(), key=lambda r: (r["from"], r["kind"], r["to"]))


def compare(old: list[dict], new: list[dict], reports: dict[str, dict],
            over: dict[tuple, str] | None = None) -> tuple[list, list]:
    """The links to use now, and the older rows that a newer one replaced.

    An older link that we did not find again stays, with the status `not named again` and the end
    of the year of the newest report. That is weak evidence of an end: we may have missed it.
    """
    now = {(r["from"], r["to"], r["kind"]) for r in new}
    kept, replaced = [r | {"status": "current", "newest_report": ""} for r in new], []
    for r in old:
        report = reports.get(r["from"], {}).get("fiscal_year_end", "")
        if (r["from"], r["to"], r["kind"]) in now:
            replaced.append(r | {"status": "replaced", "newest_report": report})
        elif (r["from"], r["to"], r["kind"]) in (over or {}):
            words = over[r["from"], r["to"], r["kind"]]
            replaced.append(r | {"status": f"ended: {words}", "newest_report": report})
        elif report > r["as_of"]:
            kept.append(r | {"status": "not named again", "newest_report": report})
        else:
            kept.append(r | {"status": "current", "newest_report": ""})
    return kept, replaced


def ended(study: Path, texts: Texts) -> dict[tuple, str]:
    """Links that the newest report says have ended, with the words that say so."""
    out = {}
    for line in (study / "ended.tsv").read_text(encoding="utf-8").splitlines():
        if not line.startswith("#"):
            ticker, kind, to, quote = line.split("\t")
            if not texts.holds(ticker, quote):
                raise SystemExit(f"ended.tsv: the words for {ticker} {to} are not in the report")
            out[ticker, to, kind] = quote
    return out


def read_csv(path: Path) -> list[dict]:
    opener = gzip.open if path.suffix == ".gz" else open
    with opener(path, "rt", encoding="utf-8", newline="") as file:
        return list(csv.DictReader(file))


def sales_links(geo: Path, members: set[str]) -> list[dict]:
    """Sales by single country from the MetricsHour table of the companies' own tagged figures."""
    rows = [r for r in read_csv(geo) if r["line_type"] == "revenue" and r["ticker"] in members]
    latest: dict[str, int] = {}
    for r in rows:
        latest[r["ticker"]] = max(latest.get(r["ticker"], 0), int(r["fiscal_year"]))
    out = []
    for r in rows:
        codes = r["iso_codes"].split()
        if int(r["fiscal_year"]) != latest[r["ticker"]] or not codes or codes == ["US"]:
            continue
        if len(codes) > 1 and codes != ["CN", "HK"]:
            continue
        share = float(r["pct"]) / 100 if r["pct"] else None
        if share is None or not 0 < share <= 1 or float(r["amount"]) <= 0:
            continue
        out.append({"from": r["ticker"], "to": f"country:{codes[0]}", "kind": "sells_in",
                    "link": "confirmed_direct", "confidence": "high", "share": round(share, 4),
                    "as_of": r["period_end"], "published_at": r["filed_at"],
                    "quote": f"{r['label']},{r['amount']},{r['pct']}",
                    "source_url": "https://zenodo.org/records/25561454",
                    "publisher": "MetricsHour, figures the company tagged in its annual report",
                    "accession": r["accession"], "reader": "dataset row, read by code"})
    return out


def country_links(stated: Path, reports: dict[str, dict], names: set[str],
                  ends: dict[str, str]) -> list[dict]:
    """Sales by country from data/country_sales.csv: read in the newest annual report."""
    out = []
    for r in read_csv(stated):
        report = reports.get(r["ticker"], {})
        if r["ticker"] not in names or not 0 < float(r["share"]) <= 1:
            continue
        ours = r["source"] == report.get("accession")
        where = source_of(report) if ours else {
            "as_of": ends.get(r["source"], r["fiscal_year"]), "published_at": ""}
        if not ours or "; tagged country:" in r["quote"]:  # the text we hold does not print it
            where |= {"accession": r["source"], "source_url": "https://zenodo.org/records/25561454",
                      "publisher": "MetricsHour, figures the company tagged in its annual report"}
        out.append({"from": r["ticker"], "to": f"country:{r['country']}", "kind": "sells_in",
                    "link": "confirmed_direct", "confidence": "high", "share": r["share"], **where,
                    "quote": r["quote"], "reader": "data/country_sales.csv"})
    return out


def china_links(table: Path, have: set[str], members: set[str]) -> list[dict]:
    """China sales from our own earlier work, for companies the newer tables leave out."""
    import pandas

    out = []
    held = pandas.read_parquet(table)
    held = held[(held["class"] == "measured") & (held.fiscal_year_end.astype(str) >= "2023")]
    for r in held.sort_values("accepted_at").drop_duplicates("ticker", keep="last").itertuples():
        if r.ticker in members - have:
            out.append({"from": r.ticker, "to": "country:CN", "kind": "sells_in",
                        "link": "confirmed_direct",
                        "confidence": "high" if r.agreement == "confirmed" else "medium",
                        "share": round(float(r.china_share), 4), "as_of": str(r.fiscal_year_end)[:10],
                        "published_at": str(r.accepted_at)[:10], "quote": str(r.quote),
                        "source_url": f"https://zenodo.org/records/{ARCHIVE[int(str(r.accepted_at)[:4])]}", "accession": r.accession,
                        "publisher": f"{r.company.title()}, annual report ({r.form})",
                        "reader": "docs/exposures.md, extracted by rules"})
    return out


def write(path: Path, rows: list[dict]) -> None:
    with path.open("w", encoding="utf-8", newline="") as file:
        writer = csv.DictWriter(file, COLUMNS, lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)


def main() -> None:
    kgi = Path("/home/user/kgi-data")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data", type=Path, default=kgi, help="folder with graph/ and exposures/")
    parser.add_argument("--out", type=Path, default=ROOT / "data" / "links.csv")
    args = parser.parse_args()
    graph, members = args.data / "graph", args.data / "impact" / "members.csv"
    names = {r["Symbol"] for r in read_csv(members)}
    filings = {r["ticker"]: r for r in read_csv(graph / "texts.csv")}
    refused: list = []
    texts = Texts(graph / "text", filings)
    before = best(reviewed(texts, refused) + extra(texts, refused))
    reports = {r["ticker"]: r for r in read_csv(graph / "texts_new.csv")}
    texts = Texts(graph / "text_new", reports)
    rows, replaced = compare(before, best(reviewed(texts, refused, NEWER)
                                          + extra(texts, refused, NEWER)), reports,
                             ended(NEWER, texts))
    sales = sales_links(graph / "inputs" / "geo.csv.gz", names)
    newer = country_links(ROOT / "data" / "country_sales.csv", reports, names, {
        r["accession"]: r["period_end"] for r in read_csv(graph / "inputs" / "geo.csv.gz")
        if r["line_type"] == "revenue" and r["ticker"] in names})
    held = {(r["from"], r["to"]) for r in newer}
    sales = newer + [r for r in sales if (r["from"], r["to"]) not in held]
    have = {r["from"] for r in sales if r["to"] == "country:CN"}
    older = china_links(args.data / "exposures" / "exposures.parquet", have, names)
    if (ROOT / "data" / "link_checks.csv").exists():
        rows += [r | {"status": "current", "newest_report": ""}
                 for r in read_csv(ROOT / "data" / "link_checks.csv")]
    sales = [r | {"status": "current", "newest_report": ""} for r in sales]
    sales += [r | {"status": "older report", "newest_report": ""} for r in older]
    rows = best(rows + sales)
    write(args.out, rows)
    write(args.out.with_name("links_history.csv"), replaced)
    again = sum(r["status"] == "not named again" for r in rows)
    print(f"{len(rows)} links, {again} not named again, {len(replaced)} replaced or ended, "
          f"{len(refused)} refused")
    for r in refused:
        print("refused:", *r)


if __name__ == "__main__":
    main()
