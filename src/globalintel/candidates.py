"""China-directed US trade and technology actions, picked from the Federal Register by rule.

The rule is deliberately wide. A reader then labels each document as tightening, easing or
neither (see study/). This file never sees a stock price.
"""

from __future__ import annotations

import json
import re
from datetime import UTC, date, datetime

from .store import Store

CHINA = re.compile(r"China|Chinese|Hong Kong|Huawei|\bPRC\b", re.IGNORECASE)
OTHER_TOPICS = re.compile(
    r"Special 301|WTO|World Trade Organization|Services? Tax|Deferred Enforced|Procedures for Access"
    r"|Public Briefing|Notorious|Signals Intelligence|Students and Researchers", re.IGNORECASE)
TRADE = re.compile(
    r"Section 301|301 |Tariff|Import|Export|Trade|Technology|Investment|Investor|Military"
    r"|Applications|TikTok|WeChat|Normalization|Semiconductor|Acquisition", re.IGNORECASE)
FOREIGN_ADVERSARY = re.compile(  # measures aimed at China whose titles do not name it
    r"Information and Communications Technology and Services|TikTok|WeChat|ByteDance"
    r"|Countries of Concern", re.IGNORECASE)
AGENCIES = {
    "industry-and-security-bureau": "export_control",
    "trade-representative-office-of-united-states": "tariff",
    "foreign-assets-control-office": "sanctions",
}


def first_official_at(row: dict) -> str | None:
    """UTC minute at which the document first went on public inspection.

    The Office of the Federal Register appends the upload time to the address of the early copy.
    It is the first OFFICIAL time. A press release or a speech can be earlier.
    """
    match = re.search(r"\?(\d{9,10})$", row.get("public_inspection_pdf_url") or "")
    return datetime.fromtimestamp(int(match[1]), UTC).isoformat() if match else None


def family(row: dict) -> str | None:
    """Which kind of China-directed action this document may be, or None."""
    title, text = row["title"], f"{row['title']} {row.get('abstract') or ''}"
    if OTHER_TOPICS.search(title):
        return None
    if row["type"] == "Presidential Document":
        continuing = title.startswith("Continuation of the National Emergency")
        named = (CHINA.search(title) and TRADE.search(title)) or FOREIGN_ADVERSARY.search(title)
        return "presidential" if named and not continuing else None
    slugs = {agency.get("slug") for agency in row["agencies"]}
    for slug, name in AGENCIES.items():
        if slug in slugs:
            if name == "export_control":
                found = row["type"] in ("Rule", "Proposed Rule") and (
                    CHINA.search(text) or re.search("Connected Vehicles", title)
                )
            else:
                found = CHINA.search(title)
            return name if found else None
    return None


def find(store: Store, start: date, end: date) -> list[dict]:
    rows = []
    for record in store.latest("federal_register"):
        if not start.isoformat() <= record["published_at"] <= end.isoformat():
            continue
        row = json.loads(record["payload"])
        kind = family(row)
        if kind:
            rows.append({
                "document": row["document_number"], "family": kind,
                "published": row["publication_date"], "signed": row["signing_date"],
                "effective": row["effective_on"], "first_official_at": first_official_at(row),
                "action": row["action"], "title": row["title"], "abstract": row["abstract"],
                "url": row["html_url"],
            })
    return rows
