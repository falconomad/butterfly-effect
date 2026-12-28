"""Which industries a kind of event touches, besides the companies that work in the place itself.

`region_share` answers how much of a company lies in a region, from data/region_sales.csv,
data/country_sales.csv and data/us_sales.csv. `paths` reads data/industry_paths.csv: general rules
with a source and an exact quote each. Nothing here is measured from prices. See
docs/exposure-regions.md.
"""

from __future__ import annotations

import argparse
import csv
import gzip
import re
from dataclasses import dataclass
from functools import cache
from pathlib import Path

from globalintel import regions
from globalintel.reader.frame import KINDS

DATA = Path(__file__).resolve().parents[2] / "data"
RULES = DATA / "industry_paths.csv"
COLUMNS = ["id", "kinds", "condition", "industry", "tickers", "sign", "needs_region_share", "size_basis",
           "speed", "evidence", "source_url", "source_title", "publisher", "accession", "quote",
           "source_url_2", "accession_2", "quote_2", "finding", "opened_on", "note"]
SIZES = {
    "region_share": "Share of sales or capacity in the region",
    "government_share": "Share of sales to government, data/government_sales.csv",
    "fuel_cost": "Fuel bill over sales, data/fuel_costs.csv",
    "none": "The source names the direction only",
}
EVIDENCE = {
    "happened": "The source says that this took place",
    "could": "The company names it as a risk. It does not say that it took place",
    "study": "An official or academic study measured it",
}
SPEEDS = ("days", "months", "years")

# Places where a war or a storm meets cruise and beach travel. Our list, by hand: it only opens the
# rule. How much a company feels comes from its own share of the region.
TOURIST_SEA = frozenset(regions.PARTS["caribbean"].split()) | frozenset(
    ["MX", "BZ", "HN", "CR", "PA", "CO", "VE", "GR", "TR", "CY", "IL", "EG", "LB", "SY", "JO", "SA", "YE", "ES", "IT", "HR", "MT", "FR", "ME", "AL", "TN", "MA", "DZ", "LY", "AE", "OM", "IR"])
# NATO, other states with a US defence treaty, and Ukraine, Israel and Taiwan, which buy US arms.
US_AND_ALLIES = frozenset(
    ["US", "CA", "GB", "FR", "DE", "IT", "ES", "PT", "BE", "NL", "LU", "DK", "NO", "IS", "PL", "CZ", "SK", "HU", "RO", "BG", "SI", "HR", "AL", "ME", "MK", "GR", "TR", "EE", "LV", "LT", "FI", "SE", "JP", "KR", "AU", "PH", "NZ", "UA", "IL", "TW", "EU"])
OIL_ROUTES = frozenset({"hormuz", "bab_el_mandeb", "suez"})
TRADE_ROUTES = frozenset({"bab_el_mandeb", "suez", "panama", "hormuz", "malacca", "taiwan_strait"})
OIL_SITES = frozenset({"refinery", "oil_field", "pipeline"})
OIL = frozenset({"crude_oil", "diesel_and_fuel"})
CHIPS = frozenset({"semiconductors"})
STORM = re.compile(r"\b(?:hurricanes?|tropical storms?|typhoons?|cyclones?|tornado(?:e?s)?)\b", re.IGNORECASE)
WILDFIRE = re.compile(r"\b(?:wild|bush|forest )fires?\b", re.IGNORECASE)
ANIMALS = re.compile(r"\b(?:avian|bird flu|swine fever|foot[- ]and[- ]mouth|bovine|BSE|screwworm|"
                     r"livestock|cattle|poultry|flocks?|herds?|pigs?|hogs?)\b", re.IGNORECASE)
AIRSPACE = re.compile(r"\b(?:airspaces?|no[- ]fly zones?|overfl(?:y|ight)\w*)\b", re.IGNORECASE)
CHIP_WORDS = re.compile(r"\b(?:chips?|chipmak\w+|semiconductors?|lithography)\b", re.IGNORECASE)
RATE_UP = re.compile(r"\b(?:rais(?:e|es|ed|ing)|hik(?:e|es|ed|ing)|increas(?:e|es|ed|ing)|lift(?:s|ed)?)\b",
                     re.IGNORECASE)


@dataclass(frozen=True)
class Event:
    """The part of a reader's Frame that the rules look at, and the words of the headline."""

    kind: str
    place: tuple[str, ...] = ()
    actor: tuple[str, ...] = ()
    target: tuple[str, ...] = ()
    goods: tuple[str, ...] = ()
    route: str = ""
    site: str = ""
    words: str = ""

    @property
    def where(self) -> tuple[str, ...]:
        """The place. Without one, the side that it is done to."""
        return self.place or self.target


CONDITIONS = {
    "always": lambda e: True,
    "tourist_sea": lambda e: bool(TOURIST_SEA & set(e.where)),
    "us_or_ally": lambda e: bool(US_AND_ALLIES & {*e.actor, *e.target, *e.place}),
    "us": lambda e: "US" in e.where,
    "us_acts": lambda e: "US" in e.actor,
    "airspace": lambda e: e.route == "airspace" or bool(AIRSPACE.search(e.words)),
    "oil_route": lambda e: e.route in OIL_ROUTES,
    "trade_route": lambda e: e.route in TRADE_ROUTES,
    "oil_site": lambda e: e.site in OIL_SITES or bool(OIL & set(e.goods)),
    "storm": lambda e: bool(STORM.search(e.words)),
    "wildfire": lambda e: bool(WILDFIRE.search(e.words)),
    "people": lambda e: not ANIMALS.search(e.words),
    "animals": lambda e: bool(ANIMALS.search(e.words)),
    "steel": lambda e: "steel" in e.goods,
    "chips": lambda e: bool(CHIPS & set(e.goods)) or bool(CHIP_WORDS.search(e.words)),
    "rate_up": lambda e: "US" in {*e.actor, *e.place} and bool(RATE_UP.search(e.words)),
}


@dataclass(frozen=True)
class Share:
    """How much of a company lies in a region. The true share is between `low` and `high`."""

    low: float
    high: float
    fit: str       # exact: the filing gives this region. wider: only a larger one. inner: only pieces
    what: str      # sales or capacity or assets
    region: str    # the region as the row names it
    year: str
    accession: str
    quote: str
    note: str

    @property
    def tight(self) -> bool:
        """False when the row is so large that `high` tells little: it holds the US, or all but it."""
        return self.fit == "exact" or (
            self.fit == "wider" and "usa" not in _parts(self.region) and len(_parts(self.region)) < 9)


@dataclass(frozen=True)
class Touch:
    """One company that a rule touches."""

    rule: dict
    ticker: str
    sign: int
    share: Share | None


def _read(name: str) -> list[dict]:
    with (DATA / name).open(encoding="utf-8", newline="") as file:
        return list(csv.DictReader(file))


@dataclass(frozen=True)
class _Row:
    name: str
    parts: frozenset
    share: float
    what: str
    year: str
    accession: str
    quote: str
    note: str


@cache
def _book() -> dict[str, list[_Row]]:
    """Ticker -> every region and country that its filings give a share for."""
    book: dict[str, list[_Row]] = {}

    def add(ticker: str, name: str, share: str, what: str, year: str, acc: str, quote: str, note: str):
        row = _Row(name, _parts(name), float(share), what, year, acc, quote, note)
        book.setdefault(ticker, []).append(row)

    for r in _read("region_sales.csv"):
        add(r["ticker"], r["region"], r["share"], r["what"], r["year"], r["accession"], r["quote"], r["note"])
    for r in _read("country_sales.csv"):
        add(r["ticker"], r["country"], r["share"], "sales", r["fiscal_year"], r["source"], r["quote"],
            r["measured_by"])
    for r in _read("us_sales.csv"):
        if r["basis"] == "filing" and r["us_share"]:
            add(r["ticker"], "US", r["us_share"], "sales", r["fiscal_year"], r["source"], r["quote"],
                r["measured_by"])
    return book


def _parts(name: str) -> frozenset:
    if name == "Outside North America":
        return frozenset(regions.PARTS) - {"usa", "canada"}
    return regions.parts(name)


def _taken(name: str) -> frozenset:
    """The parts of what a name leaves out: "Europe without UK" does not answer for the UK."""
    _, _, less = name.partition(" without ")
    return frozenset().union(*(_parts(word) for word in less.split(" and "))) if less else frozenset()


def _ask(region: str) -> tuple[str, frozenset]:
    """A country code, or "" for a region, and the parts that it covers."""
    if region in ("United States", "USA"):
        region = "US"
    if len(region) == 2 and region.isupper():
        return region, regions.of_country(region)
    name = region if region == "Outside North America" else regions.name_of(region)
    if len(name) == 2:
        return name, regions.of_country(name)
    return "", _parts(name) if name else frozenset()


def _code(name: str) -> str:
    return "US" if name == "United States" else name if regions.is_country(name) else ""


def region_share(ticker: str, region: str, what: tuple[str, ...] = ("sales", "capacity")) -> Share | None:
    """The share of a company in a region or country (name or ISO code). None when nothing is known.

    A country that shares its part of the world with others is answered by that part or by a larger
    region. That is an upper limit, so `fit` is "wider" and `low` is 0 or the sum of the pieces.
    """
    code, asked = _ask(region)
    if not asked:
        return None
    alone = not code or len(regions.PARTS[next(iter(asked))].split()) == 1
    rows = [r for r in _book().get(ticker, ()) if r.what in what and r.parts]
    order = {w: i for i, w in enumerate(what)}
    exact, wider, inner = [], [], []
    for r in rows:
        land = _code(r.name)
        if code and land:
            if land == code:
                exact.append(r)
            elif code == "CN" and land in ("HK", "MO"):
                inner.append(r)
        elif land:
            if r.parts <= asked:
                inner.append(r)
        elif r.parts == asked and alone and not r.name.startswith("Other "):
            exact.append(r)
        elif r.parts >= asked and not _taken(r.name) & asked and not r.name.startswith("Other "):
            wider.append(r)
        elif r.parts < asked and not code:
            inner.append(r)
    if exact:
        r = min(exact, key=lambda x: (order[x.what], -int(x.year or 0)))
        return Share(r.share, r.share, "exact", r.what, r.name, r.year, r.accession, r.quote, r.note)
    top = min(wider, key=lambda x: (len(x.parts), order[x.what], x.share), default=None)
    pieces = _apart([r for r in inner if top is None or r.what == top.what])
    low = round(sum(r.share for r in pieces), 4)
    if top:
        return Share(min(low, top.share), top.share, "wider", top.what, top.name, top.year, top.accession,
                     top.quote, top.note)
    if pieces:
        r = pieces[0]
        return Share(low, 1.0, "inner", r.what, " + ".join(p.name for p in pieces), r.year, r.accession,
                     " … ".join(p.quote for p in pieces), r.note)
    return None


def _apart(rows: list[_Row]) -> list[_Row]:
    """Pieces of one measure that do not overlap, largest first."""
    kept: list[_Row] = []
    for r in sorted(rows, key=lambda x: -x.share):
        same = [k for k in kept if k.parts & r.parts and not (_code(k.name) and _code(r.name))]
        if not same and all(k.name != r.name and k.what == r.what for k in kept):
            kept.append(r)
    return kept


@cache
def rules() -> tuple[dict, ...]:
    with RULES.open(encoding="utf-8", newline="") as file:
        return tuple(csv.DictReader(file))


@cache
def _industries() -> dict[str, list[str]]:
    found: dict[str, list[str]] = {}
    for r in _read("sub_industries.csv"):
        found.setdefault(r["sub_industry"], []).append(r["ticker"])
    return found


def members(rule: dict) -> list[str]:
    """The tickers of a rule: those that it names, or else the whole sub-industry."""
    if rule["tickers"]:
        return rule["tickers"].split()
    return [t for name in rule["industry"].split("; ") for t in _industries()[name]]


def paths(kind: str, place: tuple[str, ...] = (), actor: tuple[str, ...] = (),
          target: tuple[str, ...] = (), goods: tuple[str, ...] = (), route: str = "", site: str = "",
          words: str = "", unknown: bool = False) -> list[Touch]:
    """The companies that an event touches through their industry.

    Arguments are the fields of a Frame, `words` is the headline. A rule that needs a share in the
    region leaves out companies whose filings give none; `unknown=True` returns them with share None.
    The caller decides about the state: a denied or old event should not come here.
    """
    if kind not in KINDS:
        raise ValueError(f"unknown kind: {kind}")
    event = Event(kind, tuple(place), tuple(actor), tuple(target), tuple(goods), route, site, words)
    found = []
    for rule in rules():
        if kind not in rule["kinds"].split():
            continue
        if not all(CONDITIONS[c](event) for c in rule["condition"].split()):
            continue
        for ticker in members(rule):
            share = None
            if rule["needs_region_share"] == "yes":
                shares = [s for s in (region_share(ticker, c) for c in event.where) if s]
                share = max(shares, key=lambda s: s.high, default=None)
                if share is None and not unknown:
                    continue
            found.append(Touch(rule, ticker, 1 if rule["sign"] == "+" else -1, share))
    return found


def problems(graph: Path) -> list[str]:
    """Quotes of filings that are not in the local text letter for letter."""
    held = {}
    for name, folder in (("texts.csv", "text"), ("texts_new.csv", "text_new")):
        with (graph / name).open(encoding="utf-8", newline="") as file:
            held |= {r["accession"]: graph / folder / f"{r['acc']}.txt.gz" for r in csv.DictReader(file)}
    wrong = []
    for rule in rules():
        for end in ("", "_2"):
            if acc := rule[f"accession{end}"]:
                with gzip.open(held[acc], "rt", encoding="utf-8") as file:
                    text = file.read()
                if rule[f"quote{end}"] not in text:
                    wrong.append(f"{rule['id']}: quote{end} is not in {acc}")
    return wrong


def main() -> None:
    parser = argparse.ArgumentParser(description="Check the quotes of data/industry_paths.csv")
    parser.add_argument("--graph", type=Path, required=True, help="folder with the filing texts")
    wrong = problems(parser.parse_args().graph)
    print("\n".join([*wrong, f"{len(rules())} rules, wrong quotes: {len(wrong)}"]))


if __name__ == "__main__":
    main()
