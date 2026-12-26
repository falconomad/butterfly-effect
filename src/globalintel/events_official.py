"""US official documents already in the store, turned into items that events.py can group.

The Federal Register and the White House give a title. OFAC gives one row per name, so the rows of one
day and one program become one item whose title only counts them.
"""

from __future__ import annotations

import json
import re
import sqlite3
from collections import Counter, defaultdict

from .candidates import first_official_at
from .event_rules import clean
from .timeline import BIS, OFAC_SOURCES, SHARED_TITLE, USTR, scope

OFAC = "foreign-assets-control-office"
PROGRAMS = [  # start of the program code, words for the title, country
    ("IRAN", "Iran", "IR"), ("IFSR", "Iran", "IR"), ("CAATSA - IRAN", "Iran", "IR"),
    ("HRIT-IR", "Iran", "IR"), ("NPWMD", "weapons proliferation", None),
    ("RUSSIA", "Russia", "RU"), ("UKRAINE", "Ukraine and Russia", "RU"),
    ("CAATSA - RUSSIA", "Russia", "RU"), ("PEESA", "Russia", "RU"), ("CUBA", "Cuba", "CU"),
    ("VENEZUELA", "Venezuela", "VE"), ("DPRK", "North Korea", "KP"), ("BELARUS", "Belarus", "BY"),
    ("BURMA", "Myanmar", "MM"), ("SYRIA", "Syria", "SY"), ("PAARSSR", "Syria", "SY"),
    ("NICARAGUA", "Nicaragua", "NI"), ("DARFUR", "Sudan", "SD"), ("SUDAN", "Sudan", "SD"),
    ("SOUTH SUDAN", "South Sudan", "SS"), ("SOMALIA", "Somalia", "SO"), ("YEMEN", "Yemen", "YE"),
    ("LEBANON", "Lebanon", "LB"), ("LIBYA", "Libya", "LY"), ("IRAQ", "Iraq", "IQ"),
    ("MALI", "Mali", "ML"), ("DRCONGO", "DR Congo", "CD"), ("CAR", "Central African Republic", "CF"),
    ("ETHIOPIA", "Ethiopia", "ET"), ("BALKANS", "Western Balkans", None), ("HONG KONG", "Hong Kong",
     "HK"), ("HK", "Hong Kong", "HK"), ("CMIC", "Chinese military companies", "CN"),
    ("SDNT", "drug trafficking", None), ("ILLICIT-DRUGS", "drug trafficking", None),
    ("CYBER", "cyber crime", None), ("GLOMAG", "human rights and corruption", None),
    ("TCO", "organised crime", None), ("ELECTION", "election interference", None),
    ("SDGT", "terrorism", None), ("FTO", "terrorism", None), ("ICC", "International Criminal Court",
     None)]
ACTION = {"add": "added", "remove": "removed", "change": "changed"}
PRESIDENT = [("export_control", re.compile(r"Export Control|Advanced (?:Computing|Artificial)", re.IGNORECASE)),
             ("sanctions", re.compile(r"National Emergency With Respect|Blocking (?:Property|Certain)"
                                      r"|Sanction|Threats? to the United States by", re.IGNORECASE)),
             ("tariff", re.compile(r"Adjust(?:ing)? (?:\w+ )?Imports|Tariff|Duties|Import", re.IGNORECASE)),
             ("trade_agreement", re.compile(r"\bTrade (?:Agreement|Deal)|Reciprocal Trade", re.IGNORECASE)),
             ("diplomacy", re.compile(r"\bPeace\b.*(?:Accord|Declaration)|Treaty", re.IGNORECASE)),
             ("resource_disruption", re.compile(r"Critical Mineral|\bOil\b|Energy|Petroleum", re.IGNORECASE)),
             ("economic_policy", re.compile(r"\bAmerican Workers|Offshoring|\bTax\b|Onshoring", re.IGNORECASE))]


def program(codes: list[str]) -> tuple[str, str | None]:
    """The program in words, and its country. A country program comes before a topic program."""
    found = [(words, country) for code in codes for start, words, country in PROGRAMS
             if code.upper().startswith(start)]
    return next((f for f in found if f[1]), found[0] if found else ("other", None))


def _rows(db: sqlite3.Connection, sources: tuple[str, ...], since: str) -> list[sqlite3.Row]:
    marks = ",".join("?" * len(sources))
    return db.execute(
        f"SELECT * FROM document d WHERE source IN ({marks}) AND published_at >= ? AND version ="
        " (SELECT max(version) FROM document WHERE source=d.source AND source_key=d.source_key)"
        " ORDER BY published_at, source, source_key", (*sources, since)).fetchall()


def ofac_items(db: sqlite3.Connection, since: str) -> list[dict]:
    groups: dict[tuple, list] = defaultdict(list)
    for row in _rows(db, OFAC_SOURCES, since):
        data = json.loads(row["payload"])
        if data["action"] not in ("add", "remove"):
            continue
        codes = [p["name"] if isinstance(p, dict) else p for p in data.get("programs") or []]
        words, country = program(codes)
        groups[row["published_at"][:10], words, country].append((row, data, codes))
    items = []
    for (day, words, country), members in groups.items():
        count = Counter(data["action"] for _, data, _ in members)
        what = " and ".join(f"{count[a]} name{'s' if count[a] > 1 else ''} {ACTION[a]}"
                            for a in ("add", "remove") if count[a])
        rows = [row for row, _, _ in members]
        items.append({
            "source": "ofac_day", "source_key": f"{day}/{words}", "url": rows[0]["url"],
            "title": f"US Treasury sanctions list: {what}, {words} program",
            "published_at": day, "seen": rows[0]["received_at"],
            "publisher": "US Treasury, Office of Foreign Assets Control", "category": "sanctions",
            "countries": ["US", *([country] if country else [])], "composed": True,
            "names": [n for _, data, _ in members[:40] for n in _names(data)][:12],
            "size": sum(count.values()), "stage": "lifted" if not count["add"] else "imposed"})
    return items


def _names(data: dict) -> list[str]:
    for name in data.get("names") or []:
        if isinstance(name, str):
            return [name]
        if name.get("primary") and name.get("forms"):
            return [name["forms"][0]["name"]]
    return []


def register_items(db: sqlite3.Connection, since: str) -> list[dict]:
    """Federal Register documents and White House posts that belong to one of our categories."""
    items = []
    for row in _rows(db, ("federal_register", "white_house"), since):
        data, title = json.loads(row["payload"]), clean(row["title"])
        if title.isupper():
            title = title.title().replace("Of ", "of ").replace("The ", "the ").replace(
                "Into ", "into ").replace("From ", "from ")
            title = title[0].upper() + title[1:]
        published, publisher = row["published_at"], "The White House"
        if row["source"] == "white_house":
            kind = next((name for name, rule in PRESIDENT if rule.search(title)), None)
        else:
            slugs = {agency.get("slug") for agency in data["agencies"]}
            if "Information Collection" in title or OFAC in slugs:  # OFAC days are counted above
                continue
            published = first_official_at(data) or published
            if data["type"] == "Presidential Document":
                kind = next((name for name, rule in PRESIDENT if rule.search(title)), None)
                publisher = "Federal Register, Executive Office of the President"
            elif BIS in slugs:
                kind = {"tariff": "tariff"}.get(scope(data), "export_control")
                publisher = "Federal Register, Bureau of Industry and Security"
            elif USTR in slugs:
                kind, publisher = "tariff", "Federal Register, US Trade Representative"
            else:
                kind = None
        if kind:
            items.append({
                "source": row["source"], "source_key": row["source_key"], "url": row["url"],
                "title": title, "published_at": published, "seen": row["received_at"],
                "publisher": publisher, "category": kind, "countries": ["US"], "names": [],
                "composed": bool(SHARED_TITLE.search(title)),
                "description": clean(data.get("abstract") or "")[:400]})
    return items
