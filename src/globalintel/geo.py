"""Where things are: countries, regions, seas, straits, and what an event at one place touches.

    from globalintel import geo
    geo.near("CU", "attack")        # Straits of Florida, Caribbean Sea, Jamaica, Caribbean ...
    geo.locate("Drones hit Jazan")  # the place, its country and where it stands in the text
    geo.region_members("Nordics"), geo.routes_near("IR"), geo.distance("CU", "US")

Tables: data/geo. The rule for the strength, the sources and the limits: docs/geography.md.
A code is always ISO 3166 with two letters, and XK for Kosovo.
"""

from __future__ import annotations

import csv
import math
import re
import unicodedata
from collections import defaultdict
from functools import cache
from itertools import pairwise
from pathlib import Path
from typing import NamedTuple

from . import places

TABLES = Path(__file__).resolve().parents[2] / "data" / "geo"
FLOOR = 0.1  # a direct neighbour counts at least as if a tenth of its people lived in reach
SEA_NEIGHBOUR = 400  # km over water, up to which we call two countries neighbours
LEAST = 0.02  # weaker effects are left out


class Near(NamedTuple):
    what: str        # a country code (country, airspace) or a name (sea, route, region)
    kind: str        # country, airspace, sea, route, region
    strength: float  # 0 to 1
    why: str


class Route(NamedTuple):
    name: str
    km: int          # from the nearest point of the country to the middle of the route
    how: str         # shore: it lies there. exit: ships of its sea must pass. close: only near
    flows: tuple[dict, ...]


class Place(NamedTuple):
    name: str        # as in our table
    country: str     # code, empty for seas and regions
    kind: str        # country, city, province, port, oil_field ..., sea, route, region
    area: str        # state or province, if known
    lat: float | None
    lon: float | None
    start: int       # where it stands in the text
    end: int
    sure: bool       # False: the name has another common meaning, and nothing in the text decides


def table(name: str) -> list[dict]:
    with (TABLES / f"{name}.csv").open(encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f))


def fold(text: str) -> str:
    """Without accents, and with the same length, so that positions stay true."""
    out = []
    for letter in text:
        plain = {"ø": "o", "Ø": "O", "ł": "l", "Ł": "L", "ı": "i", "’": "'", "‘": "'"}.get(letter)
        out.append(plain or unicodedata.normalize("NFKD", letter)[0])
    return "".join(out)


@cache
def countries() -> dict[str, dict]:
    return {r["iso2"]: r for r in table("countries")}


def country(code: str) -> dict:
    try:
        return countries()[code]
    except KeyError:
        raise ValueError(f"no country with the code {code!r}") from None


# ---------------------------------------------------------------- regions


@cache
def _regions() -> dict[str, tuple[str, ...]]:
    """Members of each region. "@X" is a part of the UN list and "-X" takes a country out."""
    inside = defaultdict(list)
    for code, row in countries().items():
        inside[row["region"]].append(code)
        inside[row["subregion"]].append(code)
    out = {}
    for row in table("regions"):
        members: set[str] = set()
        for word in re.findall(r"[@-]?[A-Z][A-Za-z-]*(?: (?:and )?[A-Z][a-z][A-Za-z-]*)*",
                               row["members"]):
            if word[0] == "@":
                members |= set(inside[word[1:]])
            elif word[0] == "-":
                members.discard(word[1:])
            else:
                members.add(word)
        out[row["name"]] = tuple(sorted(members))
    return out


@cache
def _region_names() -> dict[str, str]:
    names = {}
    for row in table("regions"):
        for name in [row["name"], *filter(None, row["also_called"].split("|"))]:
            names[_key(name)] = row["name"]
    return names


def region_members(name: str) -> list[str]:
    """Country codes of a region under any of its usual names: "LATAM", "the Gulf states"."""
    key = _key(re.sub(r"^the\s+", "", name.strip(), flags=re.IGNORECASE))
    if key not in _region_names():
        raise ValueError(f"no region called {name!r}")
    return list(_regions()[_region_names()[key]])


def regions_of(code: str) -> list[str]:
    """The regions that hold a country, the smallest first."""
    country(code)
    return sorted((n for n, m in _regions().items() if code in m),
                  key=lambda n: (len(_regions()[n]), n))


# ---------------------------------------------------------------- distances


@cache
def _distances() -> dict[tuple[str, str], int]:
    return {(r["a"], r["b"]): int(r["km"]) for r in table("distances")}


def distance(a: str, b: str) -> int:
    """Kilometres between the nearest points of two countries."""
    country(a), country(b)
    return 0 if a == b else _distances()[min(a, b), max(a, b)]


def between(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """Kilometres between two points."""
    p1, p2, turn = math.radians(lat1), math.radians(lat2), math.radians(lon2 - lon1)
    half = math.sin((p2 - p1) / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(turn / 2) ** 2
    return 2 * 6371 * math.asin(min(1, math.sqrt(half)))


def capital_distance(a: str, b: str) -> int:
    """Kilometres between two capitals. A country without one counts from its middle."""
    a, b = country(a), country(b)
    return round(between(*(float(x[k]) for x in (a, b) for k in ("lat", "lon"))))


@cache
def _parts() -> dict[str, dict[str, dict[int, float]]]:
    out: dict = defaultdict(dict)
    for r in table("parts"):
        out[r["country"]][r["other"]] = {200: float(r["part_200"]), 500: float(r["part_500"])}
    return dict(out)


@cache
def _sea_parts() -> dict[str, dict[str, dict[int, float]]]:
    out: dict = defaultdict(dict)
    for r in table("sea_parts"):
        out[r["country"]][r["sea"]] = {200: float(r["part_200"]), 500: float(r["part_500"])}
    return dict(out)


def neighbours(code: str) -> dict[str, str]:
    """Direct neighbours: "land" with a common border, "sea" on a common sea within 400 km."""
    row = country(code)
    out = {other: "land" for other in row["land_neighbours"].split()}
    shore = set(_sea_parts().get(code, ()))
    for other in _parts().get(code, {}):
        if other not in out and distance(code, other) <= SEA_NEIGHBOUR \
                and shore & set(_sea_parts().get(other, ())):
            out[other] = "sea"
    return out


# ---------------------------------------------------------------- straits and ports


@cache
def _routes() -> dict[str, dict]:
    return {r["name"]: r | {"countries": r["countries"].split(),
                            "exit_of": [s for s in r["exit_of"].split("|") if s]}
            for r in table("routes")}


@cache
def _route_km() -> dict[str, dict[str, int]]:
    out: dict = defaultdict(dict)
    for r in table("route_km"):
        out[r["country"]][r["route"]] = int(r["km"])
    return dict(out)


@cache
def _flows() -> dict[str, tuple[dict, ...]]:
    out = defaultdict(list)
    for r in table("flows"):
        out[r["place"]].append({k: float(v) if v and k in ("amount", "share") else v or None
                                for k, v in r.items() if k != "place"})
    return {k: tuple(v) for k, v in out.items()}


def flows(name: str) -> tuple[dict, ...]:
    """What passes a strait, a canal or a sea, with amount, share, period, publisher and url."""
    return _flows().get(name, ())


def routes_near(code: str) -> list[Route]:
    """Straits, canals and groups of ports that matter for the ships of a country, or that an
    event there can reach: on its shore, the exit of its sea, or within 500 km of a coast."""
    country(code)
    seas, out = _sea_parts().get(code, {}), []
    for name, row in _routes().items():
        gap = _route_km().get(code, {}).get(name)
        if code in row["countries"]:
            how = "shore"
        elif seas.keys() & {*row["exit_of"], row["in_sea"]}:
            how = "exit" if row["exit_of"] else "close"
        elif gap is not None and seas:
            how = "close"
        else:
            continue
        away = min(between(float(country(code)["lat"]), float(country(code)["lon"]),
                           float(row["lat"]), float(row["lon"])), 20_000)
        out.append(Route(name, gap if gap is not None else round(away), how, flows(name)))
    return sorted(out, key=lambda r: (("shore", "exit", "close").index(r.how), r.km))


@cache
def _ports_near() -> dict[str, list[tuple[str, str, int]]]:
    out = defaultdict(list)
    for r in table("ports_near"):
        out[r["country"]].append((r["port"], r["port_country"], int(r["km"])))
    return {k: sorted(v, key=lambda x: x[2]) for k, v in out.items()}


def ports_near(code: str, km: int = 500) -> list[tuple[str, str, int]]:
    """(port, country, km) of the ports of other countries within up to 500 km, nearest first."""
    country(code)
    return [p for p in _ports_near().get(code, []) if p[2] <= km]


# ---------------------------------------------------------------- what an event touches


@cache
def _reach() -> dict[str, dict]:
    return {r["kind"]: {k: v if k == "why" else float(v) for k, v in r.items() if k != "kind"}
            for r in table("reach")}


def near(code: str, kind: str = "attack", size: float = 1.0) -> list[Near]:
    """What an event at a place touches around it, strongest first. The place itself is left out,
    but its airspace is in the list.

    strength = size x weight of the kind of event x the part that lies in its reach."""
    row = country(code)
    if kind not in _reach():
        raise ValueError(f"no kind of event called {kind!r}")
    if not 0 <= size <= 1:
        raise ValueError("size goes from 0 to 1")
    rule, name = _reach()[kind], row["name"]
    reach = int(rule["reach_km"])
    out, part = [], {}
    if reach:
        direct = neighbours(code)
        for other, shares in _parts().get(code, {}).items():
            in_reach = max(shares[reach], FLOOR if other in direct else 0)
            if not in_reach:
                continue
            part[other] = in_reach
            how = {"land": f"borders {name}", "sea": f"lies {distance(code, other)} km over the sea"
                   }.get(direct.get(other), f"lies {distance(code, other)} km from {name}")
            why = (f"{country(other)['name']} {how}; "
                   f"{shares[reach]:.0%} of its city people within {reach} km")
            out.append(Near(other, "country", rule["country"] * in_reach, why))
            out.append(Near(other, "airspace", rule["airspace"] * in_reach, why))
        out.append(Near(code, "airspace", rule["airspace"], rule["why"]))
        seas = {sea: shares[reach] for sea, shares in _sea_parts().get(code, {}).items()}
        out += [Near(sea, "sea", rule["sea"] * share,
                     f"{share:.0%} of it within {reach} km of {name}")
                for sea, share in seas.items()]
        out += _touched_routes(code, seas, reach, rule["sea"])
    for region, members in _regions().items():
        if code in members and len(members) > 1:
            money = {m: max(1.0, float(countries()[m]["gdp_musd"])) for m in members}
            hit = money[code] + sum(money[m] * rule["country"] * share
                                    for m, share in part.items() if m in money)
            share = hit / sum(money.values())
            out.append(Near(region, "region", share,
                            f"{share:.0%} of the economy of the region is touched"))
    out = [n._replace(strength=round(min(1.0, size * n.strength), 3)) for n in out]
    return sorted((n for n in out if n.strength >= LEAST),
                  key=lambda n: (-n.strength, n.kind, n.what))


def _touched_routes(code: str, seas: dict[str, float], reach: int, weight: float) -> list[Near]:
    if not seas:
        return []
    ways = defaultdict(int)
    for row in _routes().values():
        for sea in row["exit_of"]:
            ways[sea] += 1
    out = []
    for name, row in _routes().items():
        found = [(0.0, "")]
        if code in row["countries"] and row["kind"] != "ports":
            found.append((1.0, "it lies on the shore"))
        gap = _route_km().get(code, {}).get(name)
        if gap is not None and gap < reach:
            found.append((1 - gap / reach, f"{gap} km away"))
        found += [(seas[s] / ways[s], f"a way out of the {s}") for s in row["exit_of"] if s in seas]
        if row["in_sea"] in seas:
            found.append((seas[row["in_sea"]], f"they lie on the {row['in_sea']}"))
        share, why = max(found)
        out.append(Near(name, "route", weight * share, why))
    return out


# ---------------------------------------------------------------- places in a text

# Matches of places.py that name a person, a party or an office, and not a place.
_NOT_PLACES = re.compile(
    r"Taliban|Milei|Lukashenko|Lula|Carney|Xi Jinping|PBOC|M23|Macron|[EÉ]lys[eé]e|Merz|Bundesbank"
    r"|Mahama|Orb[aá]n|Modi|RBI|Rupee|IRGC|IDF|Netanyahu|Eisenkot|Meloni|BOJ|Takaichi|Ruto"
    r"|Kim Jong Un|Hezbollah|Sheinbaum|Boko Haram|Tinubu|Hamas|Marcos|Tusk|Kremlin|Putin|Gazprom"
    r"|Rosneft|Aramco|Vu[cč]i[cć]|Fico|Al[- ]Shabaab|Ramaphosa|RSF|SNB|Erdo[gğ]an|Zelensk\w+"
    r"|Downing Street|Starmer|White House|Trump|Pentagon|Hegseth|Rubio|Vance|Federal Reserve"
    r"|the Fed|Fed|Maduro|Houthis?|ECB|von der Leyen|European (?:Commission|Council|Parliament)")
# Names of firms, papers, clubs and dishes that hold a place.
_NAMED_AFTER = re.compile(
    r"\s+(?:Scientific|Airlines|University|College|Times|Post|Herald|Tribune|Globe|Journal|Gazette"
    r"|Chronicle|Observer|Hilton|Stock Exchange|Declaration|Accords?|Agreement|Protocol|Convention"
    r"|Eagles|Cowboys|Celtics|Bruins|Bulls|Bears|Cubs|Lakers|Dodgers|Clippers|Rams|Chargers"
    r"|Knicks|Yankees|Mets|Giants|Jets|Rangers|Rockets|Texans|Astros|Mavericks|Stars|Suns"
    r"|Heat|Dolphins|Marlins|Hawks|Falcons|Braves|Nuggets|Broncos|Rockies|Pistons|Lions|Tigers"
    r"|Pacers|Colts|Bucks|Brewers|Packers|Timberwolves|Vikings|Twins|Pelicans|Saints|Magic"
    r"|Buccaneers|Rays|Lightning|76ers|Phillies|Flyers|Steelers|Pirates|Penguins|Kings|Spurs"
    r"|Raptors|Maple Leafs|Blue Jays|Jazz|Wizards|Commanders|Nationals|Capitals|Seahawks|Mariners"
    r"|Kraken|Titans|Predators|Panthers|Hornets|Ravens|Orioles|Browns|Cavaliers|Guardians|Bengals"
    r"|Reds|Chiefs|Royals|Cardinals|Blues|Raiders|Canucks|Oilers|Flames|Canadiens|Senators"
    r"|FC|United FC|City FC|Saint-Germain|Marathon|Fashion Week|Film Festival)\b")
_IN_PLACE = re.compile(r"\b(?:in|near|at|outside|around|off|across|towards?|city of|port of"
                       r"|province of|town of|state of)\s+(?:the\s+)?$", re.IGNORECASE)
_FROM_TO = re.compile(r"\b(?:from|to|over|on|between|with|against|and|for|of)\s+$", re.IGNORECASE)
_TITLES = re.compile(r"\b(?:Mr|Mrs|Ms|Dr|Sir|Judge|Justice|Ambassador|Chairman|Al|Sen|Senator|Rep"
                     r"|Gov|President|Prime "
                     r"Minister|Minister|CEO|Coach|Captain|Actor|Actress|Singer|Star|Prince"
                     r"|Princess|King|Queen|Pope|Saint)\.?\s+$")
_PLANT = re.compile(r"\bnuclear|\breactors?\b|\bpower (?:plant|station)|\bIAEA\b", re.IGNORECASE)
_BIRD = re.compile(
    r"\bTurkeys\b|\bTurkey (?:prices?|farm\w*|flocks?|dinners?|breasts?|sandwich\w*|day|meat|legs?"
    r"|recall\w*|products?|producers?|hunt\w*|burgers?|bacon|pardon\w*|trot|costs?|suppl(?:y|ies)|"
    r"recipes?)\b|\b(?:Butterball|Hormel|Thanksgiving|Christmas|ground|roast(?:ed)?|frozen|whole"
    r"|wild|smoked|cold|deli|pounds of|poultry|chicken) (?:and |or )?turkey\b"
    r"|\bpardons? (?:\w+ )?turkey\b", re.IGNORECASE)
_STATE_OF_GEORGIA = re.compile(
    r"\bAtlanta|Savannah|Augusta|Fulton|Kemp\b|Raffensperger|Ossoff|Warnock|Senate|GOP\b|Democrat"
    r"|Republican|governor|gubernatorial|primary|runoff|county|sheriff|Bulldogs|Georgia (?:Power"
    r"|Tech|Southern|State|Pacific|voters?|lawmakers?|man|woman|Supreme Court|House|grand jury"
    r"|plant|school)|Hyundai|Rivian|Trump|Stacey Abrams|Marjorie|Vogtle|Medicaid|FEMA",
    re.IGNORECASE)
_COUNTRY_OF_GEORGIA = re.compile(
    r"\bTbilisi|Batumi|Ossetia|Abkhazia|Georgian|Caucasus|Kobakhidze|Kavelashvili|Zourabichvili"
    r"|Ivanishvili|Saakashvili|Russia|Moscow|Armenia|Azerbaijan|\bEU\b|European|Black Sea|NATO"
    r"|Turkey|Turkiye|Ukrain|Moldova|Iran|Kremlin|foreign (?:minister|agents?)|visa-free",
    re.IGNORECASE)
_JORDAN_LAND = re.compile(
    r"\bAmman|Aqaba|King Abdullah|Queen Rania|Hashemite|Israel|Syria|Iraq|Iran|Saudi|Egypt|Gaza"
    r"|West Bank|Palestin|Lebanon|Middle East|Arab|refugees?|airspace|kingdom|Jordan (?:River"
    r"|Valley|says?|closes?|intercepts?|shoots?|condemns?|reopens?|and (?:Egypt|Israel|Syria"
    r"|Iraq|Saudi|Lebanon))", re.IGNORECASE)
_JORDAN_MAN = re.compile(
    r"\b(?:Michael|Jim|Vernon|DeAndre|Air|Montell|Neil|Barbara|Eddie|Congressman|Rep\.?|Chairman)"
    r" Jordan|Jordan (?:Peterson|Spieth|Love|Henderson|Pickford|Bardella|Ayew|Poole|Chiles|Belfort"
    r"|Burroughs|Peele|Clarkson|Hawkins|Binnington|Davis|Addison|Mailata|brand|sneakers?|shoes?)"
    r"|\bNBA\b|Nike|Bulls|House Judiciary", re.IGNORECASE)
_TOKEN = re.compile(r"[A-Za-z]+(?:'(?!s\b)[A-Za-z]+)*")
_GAP = re.compile(r"[\s.'/-]{1,3}")
# Small places whose name nearly always means something else, found in 37,000 headlines.
_NEVER = frozenset({
    "brits", "centre", "como", "david", "ende", "george", "jewish", "karas", "kota", "logan",
    "mercedes", "nacional", "nord", "norte", "olympia", "patra", "paul", "sabha", "serang",
    "somali", "vladimir", "north east", "north west", "south east", "south west", "la union",
    "el banco", "kalyan", "smith's", "harper", "franca", "pala"})
_SHORT = {"EU", "GCC", "CEE", "ANZ"}
_HOUSE = {"Georgia", "Jordan", "Turkey"}  # they have rules of their own


def _key(name: str) -> tuple[str, ...]:
    return tuple(t.lower() for t in _TOKEN.findall(fold(name)))


@cache
def _names() -> tuple[dict[tuple, list[dict]], int]:
    """Every name that we know, with all its meanings, the most likely one first."""
    out: dict[tuple, list[dict]] = defaultdict(list)

    def add(name: str, rank: float, kind: str, code: str = "", **more) -> None:
        key = _key(name)
        if key:
            out[key].append({"name": more.pop("shown", name), "kind": kind, "country": code,
                             "area": "", "lat": None, "lon": None, "flag": "", "rank": rank} | more)

    def spot(row: dict) -> dict:
        return {"lat": float(row["lat"]), "lon": float(row["lon"])}

    for r in table("routes"):
        code = r["countries"] if " " not in r["countries"] else ""
        for name in filter(None, [r["name"], *r["also_called"].split("|")]):
            add(name, 9e9, "route", code, shown=r["name"], **spot(r))
    for r in table("seas"):
        for name in filter(None, [r["name"], *r["also_called"].split("|")]):
            add(name, 8e9, "sea", shown=r["name"], **spot(r))
    for r in table("regions"):
        for name in filter(None, [r["name"], *r["also_called"].split("|")]):
            add(name, 7e9, "region", shown=r["name"])
    for code, r in countries().items():
        for name in filter(None, [r["name"], *r["also_called"].split("|")]):
            add(name, 6e9, "country", code, shown=r["name"], **spot(r))
    for r in table("sites"):
        for name in filter(None, [r["name"], *r["also_called"].split("|")]):
            add(name, 5e9, r["kind"], r["country"], shown=r["name"], **spot(r))
    for r in table("places"):
        if " ".join(_key(r["name"])) in _NEVER:
            continue
        rank = float(r["size"]) * (20 if r["kind"] == "province" else 1)
        add(r["name"], rank, r["kind"], r["country"], area=r["area"], flag=r["flag"], **spot(r))
    for meanings in out.values():
        meanings.sort(key=lambda m: -m["rank"])
    return dict(out), max(map(len, out))


@cache
def _people() -> tuple[frozenset[str], frozenset[str]]:
    rows = table("person_names")
    return (frozenset(r["name"] for r in rows if r["kind"] == "first"),
            frozenset(r["name"] for r in rows if r["kind"] == "last"))


def _is_person(text: str, start: int, end: int) -> bool:
    """A first name before it, a family name after it, or a title of a person before it."""
    first, last = _people()
    if _IN_PLACE.search(text[:start]):
        return False
    before = re.search(r"([A-Z][a-z]+)\s+(?:[A-Z]\.\s+)?$", text[:start])
    after = re.match(r"\s+([A-Z][a-z]+)", text[end:])
    return bool(_TITLES.search(text[:start])
                or before and before[1] in first
                or after and after[1] in last and text[start:end] in first
                and not _names()[0].get((after[1].lower(),)))


def _choose(text: str, start: int, end: int, meanings: list[dict]) -> tuple[dict, bool] | None:
    """The meaning that the text supports, and if we are sure of it."""
    best = meanings[0]
    named = {m["country"] for m in meanings if m["country"]}
    if best["kind"] in ("route", "sea", "region", "country"):
        return best, True
    after = re.match(r",?\s+(?:in\s+|(?=[A-Z]))((?:[A-Z][A-Za-z.]*\s?){1,3})", text[end:])
    rest = text[:start] + " " + text[end:]
    hinted = []
    for m in meanings:
        hint = 0
        whole = countries().get(m["country"], {}).get("name", "")
        for where in filter(None, (m["area"] if m["kind"] != "province" else "", whole)):
            if after and after[1].startswith(where):
                hint = max(hint, 3)
            elif re.search(rf"\b{re.escape(where)}\b", rest):
                hint = max(hint, 2)
        if not hint and len(named) > 1 and m["country"] in places.NAMES \
                and places.NAMES[m["country"]].search(rest) and m["country"] != "US":
            hint = 1
        hinted.append((hint, m["rank"], m))
    hint, _, best = max(hinted, key=lambda h: h[:2])
    best = next(m for m in meanings if m["country"] == best["country"])  # its best known form
    if best["flag"] == "plant" and not _PLANT.search(text):
        return None
    if best["flag"] == "word" and not hint:
        if not _IN_PLACE.search(text[:start]) or re.match(r"\s+[A-Z]", text[end:]):
            return None
        return best, False
    if best["flag"] == "person" and _is_person(text, start, end) or \
            re.search(r"\b(?:[Aa]l-|Al )$", text[:start]) and best["rank"] < 1e9:
        return None
    if best["rank"] < 1e6 and not hint and re.search(r"[A-Z][a-z]+ $", text[:start]) \
            and not _IN_PLACE.search(text[:start]):
        return best, False  # it may be the last part of a name: Hardeep Singh Puri
    return best, bool(hint) or len(named) == 1 or best["rank"] >= 1e6


def _georgia(text: str) -> tuple[str, bool]:
    state, land = _STATE_OF_GEORGIA.search(text), _COUNTRY_OF_GEORGIA.search(text)
    return ("US", bool(state)) if state or not land else ("GE", True)


def _special(name: str, text: str, start: int, end: int) -> tuple[dict, bool] | None:
    meanings = _names()[0][_key(name)]
    of = {m["country"]: m for m in reversed(meanings)}
    if name == "Georgia":
        if _is_person(text, start, end):
            return None
        code, sure = _georgia(text)
        return of[code], sure
    if name == "Turkey":
        return None if _BIRD.search(text) else (of["TR"], True)
    land = _IN_PLACE.search(text[:start]) or _JORDAN_LAND.search(text)
    if _JORDAN_MAN.search(text) and not _IN_PLACE.search(text[:start]) or not land and (
            _is_person(text, start, end) or re.match(r"\s+[A-Z]", text[end:]) and not text.istitle()
            and sum(w[0].isupper() for w in text.split()) < 0.7 * len(text.split())):
        return None
    return of["JO"], bool(land or _FROM_TO.search(text[:start]))


def locate(text: str) -> list[Place]:
    """The places that an English text names, in its order. The longest name wins. A name with
    more than one meaning gets the one that the text supports, or the best known one."""
    names, longest = _names()
    plain = fold(text)
    if plain.isupper():
        plain = plain.title().replace("Us ", "US ").replace("Uk ", "UK ").replace("'S", "'s")
    tokens = list(_TOKEN.finditer(plain))
    found: list[Place] = []
    i = 0
    while i < len(tokens):
        start, step = tokens[i].start(), 1
        if tokens[i][0][0].isupper():
            for n in range(min(longest, len(tokens) - i), 0, -1):
                group = tokens[i:i + n]
                key = tuple(t[0].lower() for t in group)
                if key not in names or not all(
                        _GAP.fullmatch(plain[a.end():b.start()])
                        for a, b in pairwise(group)):
                    continue
                end = group[-1].end()
                word = plain[start:end]
                if n == 1 and word.isupper() and len(word) < 4 and word not in _SHORT:
                    continue  # letters that stand for something else: BAR, VAN
                if _NAMED_AFTER.match(plain[end:]) or \
                        plain[:start].endswith("Lake ") or \
                        re.match(r"\s?&|\s(?:Inc|Corp|Ltd|Co)\b", plain[end:]):
                    step = n  # Boston Scientific, New York Times
                    break
                house = word.capitalize()
                got = _special(house, plain, start, end) if house in _HOUSE else \
                    _choose(plain, start, end, names[key])
                step = n
                if got:
                    m, sure = got
                    found.append(Place(m["name"], m["country"], m["kind"], m["area"], m["lat"],
                                       m["lon"], start, end, sure))
                break
        i += step
    taken = [(p.start, p.end) for p in found]
    looked = places._NOT_A_COUNTRY.sub(lambda m: " " * len(m[0]), plain)
    looked = places._PAIR.sub(" ", looked)
    for m in places._ANY.finditer(looked):  # adjectives and short forms: Iranian, U.S., Dutch
        code = m.lastgroup[2:]
        if any(a < m.end() and m.start() < b for a, b in taken) or _NOT_PLACES.fullmatch(m[0]) \
                or m[0] in _HOUSE or _NAMED_AFTER.match(plain[m.end():]) or code == "EU" and \
                any(p.name == "European Union" for p in found):
            continue
        row = countries().get(code)
        found.append(Place(row["name"], code, "country", "", float(row["lat"]), float(row["lon"]),
                           m.start(), m.end(), True) if row else
                     Place("European Union", "", "region", "", None, None, m.start(), m.end(),
                           True))
    found.sort(key=lambda p: p.start)
    return _with_state(found, plain)


def _with_state(found: list[Place], text: str) -> list[Place]:
    """ "Paris, Texas" and "Lebanon, Ohio": a state behind the comma decides the country."""
    out: list[Place] = []
    for p in found:
        if out and p.kind == "province" and text[out[-1].end:p.start] == ", " and \
                out[-1].kind in ("city", "country", "port", "province") and \
                out[-1].country != p.country and p.country in ("US", "CA", "AU"):
            out[-1] = out[-1]._replace(country=p.country, kind="city", area=p.name, lat=p.lat,
                                       lon=p.lon, sure=True)
        out.append(p)
    return out
