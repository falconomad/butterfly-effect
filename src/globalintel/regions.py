"""Names of world regions as filings write them, and which region lies in which.

A label such as "Europe, Middle East & Africa" becomes the name EMEA. Every region is a set of small
parts, so that a question for the Caribbean can be answered by "Latin America" and the other way
round. The parts follow the UN list of regions (M49). A company can draw its borders differently:
the note of the row in data/region_sales.csv then has the words of the filing.
"""

from __future__ import annotations

import re
from functools import cache

from globalintel import places
from globalintel.graph_links import COUNTRIES

# Part -> the countries in it.
PARTS = {
    "usa": "US PR", "canada": "CA", "mexico": "MX",
    "central_america": "BZ CR GT HN NI PA SV",
    "caribbean": "AG AI AW BB BM BS CU CW DM DO GD GP HT JM KN KY LC MQ SX TC TT VC VG VI",
    "south_america": "AR BO BR CL CO EC GF GY PE PY SR UY VE",
    "north_west_europe": "AT BE CH DE DK FI FR GB IE IS LU NL NO SE",
    "south_europe": "CY ES GR IT MT PT",
    "east_europe": "AL BA BG BY CZ EE HR HU LT LV MD ME MK PL RO RS RU SI SK UA XK",
    "central_asia": "AM AZ GE KG KZ TJ TM UZ",
    "middle_east": "AE BH IL IQ IR JO KW LB OM PS QA SA SY TR YE",
    "north_africa": "DZ EG LY MA SD TN",
    "south_of_sahara": "AO BF BI BJ BW CD CF CG CI CM DJ ER ET GA GH GM GN KE LR LS MG ML MW MZ NA NE "
                       "NG RW SL SN SO SS TD TG TZ UG ZA ZM ZW",
    "china": "CN HK MO", "taiwan": "TW", "japan": "JP", "korea": "KR KP",
    "south_east_asia": "BN ID KH LA MM MY PH SG TH TL VN",
    "south_asia": "AF BD BT IN LK MV NP PK",
    "oceania": "AU FJ NZ PG SB",
}
HOME = {c: part for part, codes in PARTS.items() for c in codes.split()}
_EUROPE = "north_west_europe south_europe east_europe"
_AFRICA = "north_africa south_of_sahara"
_ASIA = "china taiwan japan korea south_east_asia south_asia"
_LATIN = "mexico central_america caribbean south_america"

# Name -> (words in a filing, parts). The first name with the same parts is the one that we write.
WORDS = {
    "United States": (r"(?:Inside (?:the )?)?U\.? ?S\.?(?: ?A\.?)?|United States(?: of America)?|Inside (?:the )?United States|Domestic|USA", "usa"),
    "North America": (r"North America[n]?|N\. America", "usa canada"),
    "North America with Caribbean": (r"(?!)", "usa canada mexico caribbean"),
    "US and Canada": (r"Domestic \(U\.S\. (?:and|&) Canada\)", "usa canada"),
    "Latin America": (r"(?:South and )?Latin America[n]?|LATAM|LAR", _LATIN),
    "Central America": (r"Central America", "central_america"),
    "South America": (r"South America[n]?", "south_america"),
    "Caribbean": (r"Caribbean", "caribbean"),
    "Americas": (r"(?:The )?Americas?|North and South America|Western Hemisphere", f"usa canada {_LATIN}"),
    "Alaska": (r"Alaska", "usa"),
    "Atlantic": (r"Atlantic|Transatlantic", f"{_EUROPE} middle_east {_AFRICA} south_asia"),
    "Western Europe": (r"Western Europe", "north_west_europe south_europe"),
    "Eastern Europe": (r"(?:Central (?:and|&) )?Eastern Europe|CEE", "east_europe"),
    "Mediterranean": (r"Mediterranean", "south_europe"),
    "Nordics": (r"Nordics?|Scandinavia", "north_west_europe"),
    "Europe": (r"(?:Continental |Pan-)?Europe(?:an)?(?: Union)?(?: \(?EU\)?)?", _EUROPE),
    "CIS": (r"CIS|Commonwealth of Independent States|Eurasia", "central_asia east_europe"),
    "Middle East": (r"Mid(?:dle)?[- ]?East(?:ern)?", "middle_east"),
    "North Africa": (r"North Africa", "north_africa"),
    "Africa": (r"Africa[n]?", _AFRICA),
    "Middle East and Africa": (r"MEA", f"middle_east {_AFRICA}"),
    "Asia, Middle East and Africa": (r"AMEA", f"{_ASIA} oceania middle_east {_AFRICA}"),
    "South and Southeast Asia": (r"SSEA", "south_asia south_east_asia"),
    "Japan and Oceania": (r"JANZ", "japan oceania"),
    "MENA": (r"MENA", "middle_east north_africa"),
    "EMEA": (r"EMEA|EAME|EMEAR|EURMEA", f"{_EUROPE} middle_east {_AFRICA}"),
    "EMEA and India": (r"EMEIA|EMEAI|IMEA", f"{_EUROPE} middle_east {_AFRICA} south_asia"),
    "EMENA": (r"EMENA", f"{_EUROPE} middle_east north_africa"),
    "Greater China": (r"Greater China", "china taiwan"),
    "Southeast Asia": (r"South[- ]?east Asia|ASEAN", "south_east_asia"),
    "South Asia": (r"South Asia", "south_asia"),
    "North Asia": (r"North(?:east)? Asia", "china taiwan japan korea"),
    "Asia Pacific": (r"Asia[- /–]*Pac(?:ific)?|APAC|APJC?|AP|JAPA|APEC|AsiaPac|Asia Pacific Region",
                     f"{_ASIA} oceania"),
    "Asia": (r"(?:Greater )?Asia[n]?|Far East", _ASIA),
    "Pacific": (r"Pacific(?: Rim)?|Transpacific", f"{_ASIA} oceania"),
    "Oceania": (r"Oceania|Australasia|ANZ|Australia/New Zealand", "oceania"),
}
# Several words together that have a name of their own.
JOINED = {
    frozenset(["Europe", "Middle East", "Africa"]): "EMEA",
    frozenset(["EMEA", "South Asia"]): "EMEA and India",
    frozenset(["Asia", "Pacific"]): "Asia Pacific",
    frozenset(["Asia", "Oceania"]): "Asia Pacific",
    frozenset(["Middle East", "North Africa"]): "MENA",
}
LANDS = {code: words.split("|")[0] for code, words in COUNTRIES.items()} | {
    "United States": "US", "CA": "Canada", "GB": "UK", "DE": "Germany", "IT": "Italy", "BR": "Brazil",
    "AE": "UAE", "AR": "Argentina", "KR": "South Korea"}
_CODES = {name: code for code, name in LANDS.items() if len(code) == 2} | {"US": "US"}
_NAMES = [(name, re.compile(words, re.IGNORECASE)) for name, (words, _) in WORDS.items()]
_LANDS = [(code, re.compile(rf"(?:Mainland |South )?(?:{words})\w*(?: Republic)?|{code}", re.IGNORECASE))
          for code, words in COUNTRIES.items()]
ABROAD = re.compile(
    r"(?:other |total |all )*(?:foreign|international|non-?\s?U\.?\s?S\.?(?: ?A\.?)?|non-?domestic|"
    r"outside (?:of )?(?:the )?(?:U\.?S\.?A?\.?|United States)(?: of America)?|"
    r"ex-?U\.?S\.?)(?: \(?(?:non-U\.S\.|outside (?:the )?(?:U\.S\.|United States))\)?)?", re.IGNORECASE)
ELSEWHERE = re.compile(
    r"(?:all )?(?:the )?(?:rest of (?:the )?world|ROW|other (?:foreign |international |non-U\.S\. )?"
    r"(?:countries|regions?|areas?|markets|locations|geographies|geographic (?:areas?|regions?)|"
    r"foreign|international|non-U\.S\.|geographical (?:areas?|regions?)|jurisdictions)"
    r"|international,? other|foreign,? other|remaining countries|elsewhere)"
    r"(?: \(?(?:non-U\.S\.|international|outside (?:the )?(?:U\.S\.|United States))\)?)?",
    re.IGNORECASE)
REST = re.compile(r"others?|all others?", re.IGNORECASE)
_EXTRA = re.compile(
    r"\((?:\d+|[a-z]|i{1,3})\)|\[\d+\]|[*†‡§]+|(?<=[A-Za-z.)]) ?[¹²³⁴\d]$|:$|"
    r"\b(?:net sales|net revenues?|revenues?|sales|segments?|regions?|operations|total|subtotal|"
    r"customers?|countries|area|markets?|commercial|consolidated|third[- ]party|external)\b",
    re.IGNORECASE)


_MARKS = re.compile(r"\((?:\d+|[a-z])\)|\[\d+\]|[*†‡§\u200b]+|(?<=[a-z.)])[¹²³⁴\d]$|:$|^Total ")
_WITHOUT = re.compile(r",? ?\(?\b(?:excluding|except(?: for)?|excl\.?|ex-|less|other than|without)\b ?",
                      re.IGNORECASE)
_SPLIT = re.compile(r"\s*(?:,|/|&|\band\b|\bthe\b|\+| [-–] )\s*", re.IGNORECASE)


def clean(label: str) -> str:
    """The label without footnote marks and words such as "Total" and "segment"."""
    text = label.replace("\u200b", "").replace("\xa0", " ")
    for _ in range(2):
        text = _EXTRA.sub(" ", text.strip())
    text = re.sub(r"\((?:\W?[A-Z][A-Za-z&]{1,6}\W?|\*)\)?", " ", text)  # ("EMEA")
    text = re.sub(r",? (?:and|&) (?:all )?others?$|(?<=[a-z]) [a-d]$", "", text.strip(' "'),
                  flags=re.IGNORECASE)
    text = re.sub(r"^(\w.*) other$", r"Other \1", text, flags=re.IGNORECASE)
    text = re.sub(r"\s+", " ", text).strip(" -–—:,")
    return re.sub(r"^(?:in|to|from) (?:the )?", "", text, flags=re.IGNORECASE)


def _word(text: str) -> str:
    text = re.sub(r"^(?:the|in|to|rest of|other|remaining) ", "", text.strip(), flags=re.IGNORECASE)
    for name, pattern in _NAMES:
        if pattern.fullmatch(text):
            return name
    for code, pattern in _LANDS:
        if pattern.fullmatch(text):
            return code
    # Other countries, by the list that reads headlines. Nothing else may stand in the label.
    if not re.fullmatch(r"[A-Z][\w' -]{3,28}", text) or text.isupper():
        return ""
    codes = places.in_title(text)
    return codes[0] if len(codes) == 1 and not places.without(text).strip(" .") else ""


def _joined(names: list[str]) -> str:
    """One name for regions that stand together in a label. Countries get their full name."""
    unique = list(dict.fromkeys(LANDS.get(n, n) for n in names))
    if frozenset(unique) in JOINED:
        return JOINED[frozenset(unique)]
    for group, name in (({"Europe", "Middle East", "Africa"}, "EMEA"),
                        ({"Asia", "Pacific"}, "Asia Pacific")):
        if group < set(unique):
            unique = [name, *(n for n in unique if n not in group)]
    return " and ".join(unique)


def _list(text: str) -> list[str]:
    pieces = [p for p in _SPLIT.split(text) if p.strip()]
    names = [_word(p) for p in pieces]
    return names if names and all(names) else []


@cache
def name_of(label: str) -> str:
    """The region that a table label names, "" when it is not one. A country gives its code."""
    text = clean(label)
    if not text or len(text) > 90:
        return ""
    text = re.sub(r"^(China|PRC|Mainland China),? \(?(?:including|and) Hong Kong\)?.*", r"\1", text)
    if ELSEWHERE.fullmatch(_MARKS.sub("", label).strip()) or ELSEWHERE.fullmatch(text):
        return "Rest of world"
    if ABROAD.fullmatch(text):
        return "Outside the US"
    base, *less = _WITHOUT.split(text, maxsplit=1)
    base = re.sub(r"\s*\(\W?[A-Z]{2,6}\W?\)?\s*$", "", base).strip()
    other = bool(re.match(r"(?:all )?(?:rest of|other|remaining) ", base, re.IGNORECASE))
    whole = _word(base) or _joined(_list(base))
    if not whole:
        return ""
    if less:
        taken = _list(less[0].strip(" )"))
        if not taken:
            return ""
        whole += " without " + " and ".join(LANDS.get(n, n) for n in taken)
    return ("Other " if other and not is_country(whole) else "") + whole


def is_country(name: str) -> bool:
    return len(name) == 2 or name == "United States"


def parts(name: str) -> frozenset[str]:
    """The parts of a region name that `name_of` gave. Empty for "Rest of world"."""
    name = name.removeprefix("Other ")
    if name == "Rest of world":
        return frozenset()
    if name == "Outside the US":
        return frozenset(PARTS) - {"usa"}
    name, _, less = name.partition(" without ")

    def of(words: str) -> set[str]:
        found: set[str] = set()
        for word in words.split(" and "):
            found |= set(WORDS[word][1].split()) if word in WORDS else {_part_of(word)}
        return found - {""}

    # A part goes only when it is gone as a whole: Europe without Germany keeps north_west_europe.
    gone = {p for p in of(less) if less in WORDS or len(PARTS[p].split()) == 1 or p == "china"}
    return frozenset(of(name) - gone)


def _part_of(country: str) -> str:
    return HOME.get(country) or HOME.get(_CODES.get(country, ""), "")


def of_country(code: str) -> frozenset[str]:
    """The part that a country (ISO code) lies in."""
    return frozenset({HOME[code]} if code in HOME else ())
