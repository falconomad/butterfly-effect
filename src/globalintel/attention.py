"""How the world's press follows a story: how fast, how widely, how long, and with which companies.

These numbers measure attention, not damage. They never enter a score. A publisher counts once, however
many pages it prints, and every number says what it was counted from. See docs/attention.md.
"""

from __future__ import annotations

import csv
import gzip
import io
import math
from collections import Counter, defaultdict
from datetime import datetime, timedelta
from functools import cache
from itertools import pairwise
from pathlib import Path

HOME = Path(__file__).resolve().parents[2] / "data" / "publisher_countries.csv.gz"
DAY = timedelta(days=1)
FEW = 5         # with fewer publishers in two days a speed would be noise
HALF_LIFE = 2   # days without news after which a story counts half as alive
OWN = {"uk": "GB", "eu": "", "com": "", "org": "", "net": "", "info": "", "tv": "", "io": "",
       "co": "", "me": "", "ai": "", "fm": "", "cc": "", "ws": "", "la": ""}  # endings that tell nothing


@cache
def homes() -> dict[str, str]:
    with gzip.open(HOME) as file:
        return {r["domain"]: r["country"] for r in csv.DictReader(io.TextIOWrapper(file, "utf-8"))}


def home(domain: str) -> str:
    """The country of a news site: from the list of GDELT, or from the end of its address, or ""."""
    if found := homes().get(domain):
        return found
    end = domain.rpartition(".")[2]
    return OWN.get(end, end.upper() if len(end) == 2 else "")


def measure(items: list, now: datetime) -> dict | None:
    """items: the news pages of one story, each with voice, publisher, seen and copies."""
    pages = [i for i in items if not i.official]
    if not pages:
        return None
    first: dict[str, datetime] = {}
    days: dict[str, set[str]] = defaultdict(set)
    places: Counter[str] = Counter()
    for item in sorted(pages, key=lambda i: i.seen):
        first.setdefault(item.voice, item.seen)
        days[item.voice].add(item.seen.date().isoformat())
    for site in {s for i in pages for s in (i.publisher, *i.copies)}:
        if land := home(site):
            places[land] += 1
    last = max(i.seen for i in pages)
    active = {d for held in days.values() for d in held}
    today = {i.voice for i in pages if now - i.seen <= DAY}
    before = {i.voice for i in pages if DAY < now - i.seen <= 2 * DAY}
    begun, end = min(i.seen for i in pages), last
    length = (end.date() - begun.date()).days + 1
    listed = sorted(datetime.fromisoformat(d) for d in active)
    gap = max(((b - a).days - 1 for a, b in pairwise(listed)), default=0)
    known = sum(places.values())
    return {
        "speed": speed(len(today), len(before)),
        "publishers_last_day": len(today), "publishers_day_before": len(before),
        "spread": spread(places), "countries_of_publishers": len(places),
        "home_unknown": len({s for i in pages for s in (i.publisher, *i.copies)}) - known,
        "top_countries": sorted(places, key=lambda c: (-places[c], c))[:5],
        "days_with_reports": len(active), "days_since_start": length, "longest_gap": gap,
        "alive": round(100 * len(active) / length * 0.5 ** (max(0.0, (now - last) / DAY) / HALF_LIFE)),
    }


def speed(now: int, before: int) -> int | None:
    """0 to 100. 50: as many publishers as the day before. Each doubling adds 20, each halving takes
    20 away. None: too few publishers to tell."""
    if now + before < FEW:
        return None
    return round(min(100, max(0, 50 + 20 * math.log2((now + 1) / (before + 1)))))


def spread(places: Counter) -> int | None:
    """0 to 100. 0: all publishers are from one country. It grows with the number of countries that
    share the reports evenly (the inverse of the sum of squared shares): 2 are 23, 20 are 100."""
    total = sum(places.values())
    if total < FEW:
        return None
    even = 1 / sum((n / total) ** 2 for n in places.values())
    return round(min(100, 100 * math.log(even) / math.log(20)))


def together(events: list[dict]) -> list[dict]:
    """Pairs of companies that headlines of the same story name. This is no proof of a business
    relation, and it is never used as one."""
    pairs: dict[tuple[str, str], list[dict]] = defaultdict(list)
    for event in events:
        named = event.get("companies", [])
        for n, a in enumerate(named):
            for b in named[n + 1:]:
                pairs[tuple(sorted((a, b)))].append(event)
    return [{"companies": list(pair), "stories": len(held),
             "publishers": sum(e["independent_sources"] for e in held),
             "event_ids": [e["event_id"] for e in held][:5]}
            for pair, held in sorted(pairs.items(), key=lambda x: (-len(x[1]), x[0]))]


LEVELS = {1: "confirmed by an official source", 2: "reported by several independent publishers",
          3: "reported by one publisher", 4: "claimed or disputed, not confirmed",
          5: "a possible step that our engine derives, not a report"}


def evidence(event: dict) -> int:
    """How well a story is proven, 1 is best. 5 is for what our own rules derive (chains.py)."""
    told = event["verification"]
    if told == "official":
        return 1
    if told == "disputed" or event["dimensions"]["credibility"] <= 0.4:
        return 4
    return 2 if told == "corroborated" else 3
