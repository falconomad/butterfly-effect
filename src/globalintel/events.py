"""World and policy events with their history, from news metadata and official documents.

    python -m globalintel.events collect --data DIR [--hours 24] [--days 14 --every 60]
    python -m globalintel.events build   --data DIR [--window 14] [--restart]

collect fills DATA/engine.db. build groups the documents and writes DATA/site/events.json, in the
form of docs/contracts.md. The method, its limits and its measured quality are in docs/news.md.
"""

from __future__ import annotations

import argparse
import csv
import json
import os
import re
from collections import Counter
from datetime import UTC, datetime, timedelta
from pathlib import Path

from . import event_rules as rules
from . import places
from .events_collect import collect, index
from .events_group import Event, Grouper, Item, Story, Weights, independent, tokens, utc, words
from .events_official import ofac_items, register_items
from .sources.feeds import BY_SOURCE
from .store import Store, utcnow

DATA = Path("/home/user/kgi-data/live")
WINDOW = 14                      # days of documents that a build reads
CENTRAL_BANK_ACT = re.compile(  # which posts of the Fed and the ECB are more than routine
    r"monetary policy|\brates?\b|minutes|FOMC|capital|stability|appoint|digital euro|emergency"
    r"|liquidity|supervis|wage|projection|balance sheet|purchase", re.IGNORECASE)
PAPERWORK = re.compile(          # official pages that are not news, by the word before the colon
    (r"^(?:guidance|statutory guidance|transparency data|corporate report|foi release|form|policy paper"
    r"|independent report|research and analysis|accredited official statistics|official statistics"
    r"|decision|closed consultation|impact assessment|map|manual|promotional material|notice"
    r"|national statistics|standard|detailed guide|trade with|overseas business risk|travel advice"
    r"|.{0,40}: (?:information|list of|guidance)|daily news|.*\bmedia advisory\b)\b"), re.IGNORECASE)


# ----------------------------------------------------------------------------------------- reading


def _news_item(row) -> Item | None:
    data = json.loads(row["payload"])
    english = data["language"] == "en"
    # The rules may have improved since the page was collected, so they are applied again.
    kind = rules.category(row["title"], "eng" if english else data["language"])
    if not kind or (english and rules.NOT_NEWS.search(row["title"])):
        return None
    return Item(
        source=row["source"], key=row["source_key"], url=row["url"], title=row["title"],
        language=data["language"], published=utc(row["published_at"]), seen=utc(data["seen"]),
        received=row["received_at"], day_only=False, publisher=data["domain"],
        voice=rules.publisher_group(data["domain"]), category=kind, official=False,
        commentary=bool(english and rules.COMMENTARY.search(row["title"])), countries=data["title_countries"],
        lead_countries=data["lead_countries"], people=data["people"],
        organisations=data["organisations"], names=data["names"],
        concepts=rules.concepts(row["title"], "eng") if english else set(data["concepts"]),
        copies=data.get("copies", []), sketch=set(data["sketch"]), place=data["place"],
        actors=data.get("actors", []), cameo=data.get("cameo", []))


def _feed_item(row) -> Item | None:
    feed, data = BY_SOURCE[row["source"]], json.loads(row["payload"])
    title, language = row["title"], feed.language
    if PAPERWORK.search(title):
        return None
    code = "eng" if language == "en" else language
    kind = rules.category(title, code) or (
        rules.category(data["description"], code) if language == "en" and not feed.reports else None)
    if feed.name in ("fed", "ecb"):
        if not kind and not CENTRAL_BANK_ACT.search(title):
            return None
        kind = "regulation" if re.search(r"enforcement|bank(?:ing)? regul|capital req", title, re.IGNORECASE
                                         ) else "central_bank"
    if not kind or (language == "en" and rules.NOT_NEWS.search(title)):
        return None
    named = places.in_title(title) if language == "en" else []
    if feed.country and feed.country not in named:
        named.append(feed.country)
    published = utc(row["published_at"])
    return Item(
        source=row["source"], key=row["source_key"], url=row["url"], title=title, language=language,
        published=published, seen=max(published, min(utc(row["received_at"]), published)),
        received=row["received_at"], day_only=False, publisher=feed.publisher,
        voice=f"official:{feed.name.split('_')[0]}", category=kind, official=not feed.reports,
        countries=named, lead_countries=places.in_title(data["description"])
        if language == "en" else [], concepts=rules.concepts(title, code),
        commentary=bool(re.match(r"(?:\w+ ){1,4}\w*: (?:Interview|Speech)", title)),
        description=data["description"])


def _official_item(data: dict) -> Item:
    published = utc(data["published_at"])
    return Item(
        source=data["source"], key=data["source_key"], url=data["url"], title=data["title"],
        language="en", published=published, seen=published, received=data["seen"],
        day_only=len(data["published_at"]) == 10, publisher=data["publisher"], voice="official:us",
        category=data["category"], official=True,
        countries=list(dict.fromkeys(data["countries"] + places.in_title(data["title"]))),
        names=data["names"], concepts=rules.concepts(data["title"], "eng"),
        composed=data.get("composed", False), size=data.get("size", 0), stage=data.get("stage", ""),
        description=data.get("description", ""))


def load(store: Store, since: datetime) -> list[Item]:
    """The documents of the window that are on our subjects, in the order in which they appeared."""
    day = since.date().isoformat()
    items = [_official_item(d) for d in ofac_items(store.db, day) + register_items(store.db, day)]
    marks = ",".join("?" * (len(BY_SOURCE) + 1))
    rows = store.db.execute(
        f"SELECT * FROM document d WHERE source IN ({marks}) AND published_at >= ? AND version ="
        " (SELECT max(version) FROM document WHERE source=d.source AND source_key=d.source_key)",
        ("gdelt", *BY_SOURCE, day))
    for row in rows:
        item = _news_item(row) if row["source"] == "gdelt" else _feed_item(row)
        if item:
            items.append(item)
    return sorted(items, key=lambda i: i.order)


def group(items: list[Item], known: dict[tuple[str, str], str] | None = None) -> Grouper:
    """Group the documents. Those that an earlier run placed stay in their event."""
    known = known or {}
    unique = {(i.language, i.title.lower()): i for i in items}
    grouper = Grouper(Weights([tokens(i) for i in unique.values()]))
    for item in items:
        if item.id in known:
            grouper.put(item, known[item.id])
    for item in items:
        if item.id not in known:
            grouper.add(item)
    return grouper


# -------------------------------------------------------------------- what one event looks like


UNCLEAR = re.compile(  # headlines that are cut off or that do not say what happened
    r"^(?:World|News|Politics|Business|Video|Update|Opinion|Explainer|News Wrap|The Latest)\s?:"
    r"|^Statement (?:by|of)\b|\b(?:deadly|the|a|of|and|to|in|for|with|over|as|by)$|\.\.\.$|\u2026$"
    r"|\bArticles$|^\W*:|\bWar,? Day\b|\blive updates?\b|\?$", re.IGNORECASE)


def _title_score(story: Story, others: list[Story], weights: Weights, last: datetime) -> float:
    """How well a headline stands for its event: close to the others, readable, not too old."""
    item = story.first
    middle = sum(sum(v * o.vector.get(t, 0) for t, v in story.vector.items()) for o in others)
    score = middle / max(1, len(others))
    score += 0.10 * (rules.publisher_kind(item.publisher) == "established newsroom")
    score += 0.10 * item.official
    score -= 0.25 * item.commentary + 0.10 * item.title.isupper() + 0.10 * ("!" in item.title)
    score -= 0.08 * bool(re.match(r"[\"'\[(]|urgent|breaking|watch|live", item.title, re.IGNORECASE))
    score -= 0.10 * ("|" in item.title or "::" in item.title or item.title.endswith("..."))
    score -= 0.30 * bool(UNCLEAR.search(item.title))
    score -= 0.10 * (len(item.title) > 130 or len(item.title) < 30)
    return score - 0.03 * max(0.0, (last - item.seen) / timedelta(days=1))


def best_title(event: Event, weights: Weights) -> tuple[Item, Item]:
    """The headline that stands for the event, in English if there is one, and the first item."""
    english = [s for s in event.stories if s.first.language == "en"]
    pool = english or event.stories
    others, last = pool[:60], event.last
    best = max(pool[-80:], key=lambda s: (_title_score(s, others, weights, last), s.first.key))
    return best.first, event.items[0]


def source(item: Item) -> dict:
    stamp = item.published.date().isoformat() if item.day_only else item.published.isoformat()
    return {"url": item.url, "publisher": item.publisher, "title": item.title,
            "published_at": stamp, "retrieved_at": item.received, "official": item.official,
            "language": item.language}


_COUNT = r"(\d[\d,]*|two|three|four|five|six|seven|eight|nine|ten|dozens|hundreds|thousands)"
_WHO = (r"(?:(?:more|other|\w+ian|\w+ese)\s)?(?:people|persons|soldiers|troops|civilians|workers"
        r"|miners|children|dead|killed|others|migrants|passengers|police\w*|\w+ians?|fighters)?")
DEAD = [re.compile(p, re.IGNORECASE) for p in (
    (rf"\b(?:kills?|killed|killing|claims?|claimed)\s(?:at least|over|more than|some|nearly|about|up to"
    rf"|around)?\s?{_COUNT}\b(?!\s?(?:drones?|missiles?|%|per|km|years?))"),
    rf"\b{_COUNT}\s{_WHO}\s?(?:were |are |feared |reported |confirmed )?(?:killed|dead|die[ds]?)\b",
    rf"\b(?:death toll|deaths|toll)\b[^.;:|]{{0,45}}?\b{_COUNT}\b",
    rf"\b{_COUNT}\s(?:\w+\s)?deaths?\b")]
_WORDS = {w: n for n, w in enumerate(
    ["two", "three", "four", "five", "six", "seven", "eight", "nine", "ten"], 2)} | {
    "dozens": 24, "hundreds": 200, "thousands": 2000}
MAGNITUDE = re.compile(r"\b(?:magnitude[- ]|M)?([6-9]\.\d)[- ]?(?:magnitude|earthquake|quake)?\b")


def deaths(title: str) -> int | None:
    """The number of dead that an English headline states, or None."""
    for rule in DEAD:
        if found := rule.search(title):
            word = found[1].lower()
            number = _WORDS.get(word) or int(word.replace(",", "") or 0)
            if 0 < number < 5_000_000 and number not in range(2000, 2031):
                return number
    return None


# Starting points of two dimensions, by category. They are our judgement, written down once.
BASE = {  # category: (severity, economic significance)
    "conflict": (0.45, 0.25), "infrastructure_attack": (0.50, 0.50), "shipping": (0.40, 0.55),
    "resource_disruption": (0.35, 0.50), "sanctions": (0.40, 0.45), "tariff": (0.40, 0.55),
    "export_control": (0.40, 0.60), "trade_agreement": (0.25, 0.50), "central_bank": (0.25, 0.55),
    "economic_policy": (0.25, 0.40), "macro_data": (0.15, 0.40), "politics": (0.35, 0.25),
    "election": (0.25, 0.25), "diplomacy": (0.20, 0.20), "regulation": (0.20, 0.30),
    "disaster": (0.30, 0.15), "corporate": (0.20, 0.35)}
GRAVE = re.compile(
    r"\b(?:invasion|invade[sd]?|nuclear|martial law|coup|state of emergency|collaps\w+|blockade"
    r"|war|massive|closed|shut(?:s|down)?|default|famine|assassinat\w+|devastat\w+)\b", re.IGNORECASE)
SUPPLY = re.compile(
    r"\b(?:oil|crude|gas|LNG|refiner\w+|pipelines?|tankers?|Hormuz|Suez|Red Sea|Panama Canal|chips?"
    r"|semiconductors?|rare[- ]earths?|critical minerals?|wheat|grain|fertili[sz]er|copper|uranium"
    r"|ports?|power grid|blackout|steel|cars?|autos?)\b", re.IGNORECASE)
MONEY = re.compile(r"\b(?:billion|trillion|bn)\b", re.IGNORECASE)
LARGEST = ("US", "CN", "EU", "DE", "JP", "IN", "GB", "FR", "IT", "CA", "BR", "RU", "KR", "MX", "AU",
           "ES", "SA", "TW", "NL", "TR")  # the twenty largest economies, with the EU


def severity(category: str, titles: list[str], items: list[Item]) -> float:
    """How bad the reported facts are. Deaths and magnitudes count by their size."""
    level = BASE[category][0]
    if titles and sum(bool(GRAVE.search(t)) for t in titles) >= max(1, len(titles) / 4):
        level += 0.15
    counts = sorted(n for t in titles if (n := deaths(t)))
    if counts:
        middle = counts[len(counts) // 2]
        level = max(level, min(1.0, 0.25 + 0.2 * len(str(middle)) + 0.02 * int(str(middle)[0])))
    if category == "disaster" and any("quake" in t.lower() for t in titles):
        sizes = [float(m[1]) for t in titles if (m := MAGNITUDE.search(t))]
        if sizes:
            level = max(level, min(1.0, (max(sizes) - 4.5) / 3.5))
    if category == "sanctions" and (size := max((i.size for i in items), default=0)):
        level = max(level, min(0.7, 0.3 + 0.1 * len(str(size)) + 0.002 * size))
    return round(min(1.0, level), 2)


def economic(category: str, titles: list[str], countries: list[str]) -> float:
    """How directly the subject touches trade, energy, money or a large economy."""
    level, many = BASE[category][1], max(1, len(titles) / 4)
    if sum(bool(SUPPLY.search(t)) for t in titles) >= many:
        level += 0.20
    if sum(bool(MONEY.search(t)) for t in titles) >= many:
        level += 0.05
    big = [c for c in countries[:3] if c in LARGEST]
    level += min(0.15, sum(0.10 if LARGEST.index(c) < 5 else 0.05 for c in big))
    return round(min(1.0, level if big else level - 0.10), 2)


def tension(item: Item) -> float | None:
    """1: the headline or act raises tension. 0: it lowers it. None: neither."""
    up, down = bool(rules.UP.search(item.title)), bool(rules.DOWN.search(item.title))
    if item.language == "en" and up != down:
        return float(up)
    roots = [code[:2] for code in item.cameo[:1]]
    if roots and item.language != "en":
        if roots[0] in ("15", "17", "18", "19", "20"):
            return 1.0
        if roots[0] in ("05", "06", "08"):
            return 0.0
    return None


def _mean(values: list[float]) -> float | None:
    return sum(values) / len(values) if values else None


def history(event: Event, now: datetime) -> tuple[list[dict], int]:
    """What each story added, by comparing its headline with everything that came before it."""
    entries: list[dict] = []
    known: set[str] = set()
    numbers: set[str] = set()
    stories = sorted(event.stories, key=lambda s: (s.first.published, s.first.order))
    official = False
    repeats = sum(len(s.items) - 1 + sum(len(i.copies) for i in s.items) for s in stories)
    dead = 0
    confirmed = False
    before: list[Story] = []
    for story in stories:
        item = story.first
        bag = set(words(item.title, item.language))
        fresh = bag - known
        share = len(fresh) / max(1, len(bag))
        count = (deaths(item.title) or 0) if item.language == "en" else 0
        kind = why = None
        same_language = any(s.first.language == item.language for s in before)
        if not before:
            kind, why = "new_event", "first document that we have on it"
        elif item.official and not official:
            kind, why = "official_confirmation", "first document from an official source"
        elif item.commentary:
            pass
        elif item.language == "en" and rules.CONTRADICTION.search(item.title):
            kind, why = "contradiction", "the headline denies or disputes"
        elif item.language == "en" and rules.REVERSAL.search(item.title) and share >= 0.3:
            kind, why = "reversal", "the headline says that something is lifted, dropped or resumed"
        elif count and dead and count >= 1.2 * dead:
            kind, why = "material_change", f"the number of dead rises from {dead} to {count}"
        elif item.official:
            kind, why = "new_evidence", "another official document"
        elif item.language == "en" and same_language and share >= 0.45 and len(fresh) >= 3:
            kind, why = "new_development", f"{round(100 * share)}% of its words are new here"
        elif not confirmed and independent([*before, story]) >= 2:
            kind, why = "new_evidence", "a second independent publisher reports it"
        if not confirmed and independent([*before[:12], story]) >= 2:
            confirmed = True
        official |= item.official
        dead = max(dead, count)
        known |= bag
        numbers |= {w for w in bag if w[0] == "#"}
        before.append(story)
        if kind:
            entries.append({"at": source(item)["published_at"], "kind": kind, "title": item.title,
                            "why": why, "share_new": round(share, 2), "sources": [source(item)]})
        else:
            repeats += 1
    return entries, repeats


KEEP_KINDS = {"new_event", "official_confirmation", "reversal", "contradiction", "material_change"}


def shorten(entries: list[dict], limit: int = 10) -> list[dict]:
    """The first entry, the special kinds, then per day the entry with most new words, then the
    latest ones, at most limit in all."""
    if len(entries) <= limit:
        return entries
    special = [e for e in entries[1:] if e["kind"] in KEEP_KINDS][-(limit - 5):]
    kept = {id(entries[0]), id(entries[-1]), *map(id, special)}
    days: dict[str, dict] = {}
    for entry in entries[1:]:
        day = entry["at"][:10]
        if day not in days or entry["share_new"] > days[day]["share_new"]:
            days[day] = entry
    for entry in [*[days[d] for d in sorted(days, reverse=True)], *reversed(entries)]:
        if len(kept) < limit:
            kept.add(id(entry))
    return [e for e in entries if id(e) in kept]


def _status(entries: list[dict], items: list[Item], category: str, now: datetime) -> tuple[str, dict]:
    """The status and the escalation level, with the numbers behind them."""
    last = max(utc(e["at"]) for e in entries)
    recent = [t for i in items if last - i.published <= timedelta(hours=24)
              and (t := tension(i)) is not None]
    older = [t for i in items if last - i.published > timedelta(hours=24)
             and (t := tension(i)) is not None]
    level = _mean(recent) if len(recent) >= 3 else None
    past = _mean(older) if len(older) >= 3 else None
    if now - last > timedelta(days=4):
        state = "dormant"
    elif sum(bool(rules.ENDED.search(i.title)) for i in items[-8:]) >= 2:
        state = "resolved"
    elif entries[-1]["kind"] == "reversal" and category in (
            "sanctions", "tariff", "export_control", "regulation", "economic_policy"):
        state = "reversed"
    elif level is not None and past is not None and level - past >= 0.15 and level > 0.5:
        state = "escalating"
    elif level is not None and past is not None and past - level >= 0.15:
        state = "de-escalating"
    elif now - utc(entries[0]["at"]) <= timedelta(hours=24):
        state = "new"
    else:
        state = "developing"
    return state, {"level": level, "before": past, "signals": len(recent)}


def _credibility(event: Event, voices: int, official: bool, disputed: bool) -> float:
    if official:
        return 0.95
    level = [0.2, 0.35, 0.6, 0.7, 0.75, 0.8][min(voices, 5)]
    kinds = Counter(rules.publisher_kind(i.publisher) for i in event.items)
    if kinds["established newsroom"]:
        level += 0.1
    if set(kinds) <= {"state media", "aggregator"}:
        level = min(level, 0.4)
    return round(min(level, 0.45) if disputed else level, 2)


def _names(items: list[Item], field: str, limit: int) -> list[str]:
    """Names in the first lines of at least two pages. English pages first: their names are exact."""
    english = [i for i in items if i.language == "en"]
    pool = english if len(english) >= 2 else items
    count = Counter(n.title() if n.islower() else n for i in pool for n in getattr(i, field))
    need = max(2, len(pool) // 8)
    bad = r"^(?:Read|Advertis|Photo|Image|Getty|Associated Press|Reuters|News|Share|Follow)|\bPress\b"
    return [n for n, c in count.most_common(limit * 3)
            if c >= need and len(n) > 3 and not re.search(bad, n)][:limit]


IMPACT = {  # events whose numbers per company are already in shocks/, by words of the headline
    "hormuz-oil-shock-2026": re.compile(r"\bHormuz\b", re.IGNORECASE),
    "match-act-2026": re.compile(r"\bMATCH Act\b"),
    "section-232-trucks-buses": re.compile(r"\btariffs? on .{0,20}(?:trucks|buses)\b", re.IGNORECASE),
    "section-232-steel-aluminum-50": re.compile(r"\btariffs? on .{0,20}(?:steel|alumin)", re.IGNORECASE)}
SKIP_COMPANY = re.compile(  # company names that are everyday words in a headline
    r"^(?:target|gap|visa|ball|fox|match|block|news|key|best|ford|dover|loews|progressive|southern"
    r"|public|state street|international|universal|everest|nasdaq|cboe|cme|s&p|travelers|allstate"
    r"|principal|equity|global|general|american|united|first|dominion|republic|waters|aes|eqt|iron"
    r"|republic services|news corp|fair isaac|pool|live nation|regions|citizens|discover|welltower"
    r"|crown|sun|corning|cooper|hess|leidos|jacobs|carrier|trade desk|stanley|assurant|globe|corpay)$",
    re.IGNORECASE)


_LEGAL = re.compile(  # legal endings, which headlines leave out
    r",? (?:Inc|Corp|Corporation|Company|Co|plc|Ltd|N\.?V|Group|Holdings|Incorporated|Platforms"
    r"|& Co)\b\.?.*$", re.IGNORECASE)


def company_names(data: Path) -> dict[str, str]:
    """Name in a headline -> ticker, from the company file of this project if it is there."""
    site, members = data / "site" / "companies.json", data.parent / "impact" / "members.csv"
    pairs: list[tuple[str, str]] = []
    try:
        raw = json.loads(site.read_text(encoding="utf-8")).get("companies", [])
        pairs = [(c["ticker"], c["name"]) for c in raw if c.get("ticker") and c.get("name")]
    except (OSError, ValueError, AttributeError, TypeError, KeyError):
        pass
    if not pairs and members.exists():
        with members.open(encoding="utf-8", newline="") as file:
            pairs = [(row["Symbol"], row["Security"]) for row in csv.DictReader(file)]
    found: dict[str, str] = {}
    for ticker, name in pairs:
        short = re.sub(_LEGAL, "", re.sub(r"\s*\(.*", "", name)).strip(" ,").removeprefix("The ")
        if len(short) >= 4 and not SKIP_COMPANY.match(short):
            found.setdefault(short, ticker)
    return found


def describe(event: Event, weights: Weights, now: datetime, companies: re.Pattern | None,
             tickers: dict[str, str]) -> dict:
    items = sorted(event.items, key=lambda i: (i.published, i.order))
    chosen, _ = best_title(event, weights)
    voices = independent(event.stories)
    votes = Counter()
    for story in event.stories:
        votes[story.first.category] += 3 if story.first.official else 1
    category = max(votes, key=lambda c: (votes[c], c == chosen.category, c))
    english = [s.first.title for s in event.stories if s.first.language == "en"]
    count = Counter(c for s in event.stories
                    for c in (s.first.countries or s.first.lead_countries[:3]))
    need = max(1, sum(1 for s in event.stories if s.first.countries or s.first.lead_countries) * 0.2)
    countries = [c for c, n in count.most_common(6) if n >= need]
    official = any(i.official for i in items)
    entries, repeats = history(event, now)
    denies = sum(e["kind"] == "contradiction" for e in entries) >= max(1, len(event.stories) / 10)
    verification = ("official" if official else "disputed" if denies and voices > 1
                    else "corroborated" if voices >= 2 else "single_source")
    status, signals = _status(entries, items, category, now)
    latest = max(utc(e["at"]) for e in entries)
    languages = [name for name, _ in Counter(i.language for i in items).most_common()]
    hedged = _mean([float(bool(rules.HEDGE.search(t))) for t in english]) or 0.0
    counts = [n for t in english[-12:] if (n := deaths(t))]
    unsure = (0.15 + 0.10 * (not official) + 0.30 * (voices < 2 and not official) + 0.30 * hedged
              + 0.15 * (verification == "disputed")
              + 0.10 * bool(counts and max(counts) > 1.5 * min(counts)))
    days = max(0.0, (now - latest) / timedelta(days=1))
    newest = max((e for e in entries if latest - utc(e["at"]) <= timedelta(hours=24)),
                 key=lambda e: 1.0 if e["kind"] == "new_event" else e["share_new"])
    fresh = 1.0 if newest["kind"] == "new_event" else newest["share_new"]
    places_named = Counter(i.place for i in items if i.place)
    names = {}
    for title in english:
        for match in companies.finditer(title) if companies else ():
            names[tickers[match[0]]] = names.get(tickers[match[0]], 0) + 1
    kinds = Counter(rules.publisher_kind(i.publisher) for i in items if not i.official)
    sources = _pick_sources(event, items, chosen)
    text = english or [chosen.title]
    return {
        "event_id": event.id, "title": chosen.title, "title_language": chosen.language,
        "category": category, "summary": _summary(items, chosen, voices, languages, entries, repeats),
        "evidence_class": "fact" if official else "reported",
        "countries": countries, "actors": _names(items, "people", 6),
        "organisations": _names(items, "organisations", 6),
        "companies": sorted(t for t, n in names.items() if n >= max(1, len(english) / 5))[:8],
        "location": _short_place(places_named.most_common(1)[0][0]) if places_named else None,
        "first_seen": min(i.seen for i in items).isoformat(),
        "first_public": source(items[0])["published_at"],
        "latest_development": latest.isoformat(),
        "verification": verification, "status": status,
        "dimensions": {
            "severity": severity(category, text, items),
            "novelty": round(fresh * 0.5 ** days, 2),
            "escalation": None if signals["level"] is None else round(signals["level"], 2),
            "credibility": _credibility(event, voices, official, verification == "disputed"),
            "uncertainty": round(min(1.0, unsure), 2),
            "economic_significance": economic(category, text, countries)},
        "history": shorten(entries), "history_total": len(entries), "repeats": repeats,
        "independent_sources": voices, "documents": len(items), "languages": languages[:20],
        "publisher_kinds": dict(kinds), "related": [],
        "impact_id": next((k for k, rule in IMPACT.items()
                           if sum(bool(rule.search(t)) for t in text) * 2 >= len(text)), None),
        "sources": sources}


def _short_place(name: str) -> str:
    """City and country. The region between them is often misspelt in the source."""
    parts = [p.strip() for p in name.split(",")]
    return ", ".join(dict.fromkeys([parts[0], parts[-1]]))


def _pick_sources(event: Event, items: list[Item], chosen: Item, limit: int = 8) -> list[dict]:
    """The first report, the one the title is from, official ones, then different publishers."""
    ranked = [items[0], chosen, *[i for i in items if i.official]]
    ranked += sorted((s.first for s in event.stories), key=lambda i: (
        rules.publisher_kind(i.publisher) != "established newsroom", i.language != "en", i.order))
    found, voices = {}, set()
    for item in ranked:
        if len(found) < limit and item.url not in found and (
                item.voice not in voices or item is chosen or item.official):
            found[item.url] = source(item)
            voices.add(item.voice)
    return list(found.values())


def _day(moment: datetime) -> str:
    return f"{moment.day} {moment:%B %Y}"


def _summary(items: list[Item], chosen: Item, voices: int, languages: list[str],
             entries: list[dict], repeats: int) -> str:
    """Only what the metadata shows: who reports it, since when, and how it was confirmed."""
    first = items[0]
    official = list(dict.fromkeys(i.publisher for i in items if i.official))
    parts = []
    if official:
        parts.append(f"Published by {' and '.join(official[:2])}.")
    press = [i for i in items if not i.official]
    if press:
        many = f"{voices} independent publishers" if voices > 1 else "one independent publisher"
        said = f"Reported by {many}" if voices else "Reported by news sites that reprint others"
        parts.append(f"{said} in {len(languages)} language{'s' if len(languages) > 1 else ''}.")
    parts.append(f"First seen on {_day(first.published)}, from {first.publisher}.")
    later = [e for e in entries[1:] if e["title"] != chosen.title]
    if later:
        last = later[-1]
        verb = {"official_confirmation": "Official source", "reversal": "Latest change",
                "contradiction": "Disputed"}.get(last["kind"], "Latest")
        parts.append(f"{verb}: \"{last['title']}\" ({last['sources'][0]['publisher']}, "
                     f"{_day(utc(last['at']))}).")
    if chosen.language != "en":
        parts.append("We found no English headline, so the title is in the original language.")
    if first.description and official and first.official:
        parts.append(f"The source says: \"{first.description[:220].rsplit(' ', 1)[0]}\"")
    return " ".join(parts)


# ------------------------------------------------------------------------------------- choosing

PLACES = {"conflict": 28, "disaster": 10, "election": 8, "politics": 12, "diplomacy": 12,
          "macro_data": 12, "corporate": 6, "regulation": 10}  # all other categories: 16


NATIONAL_VOTE = re.compile(
    r"\b(?:president\w*|parliament\w*|general|snap|referendum|mid-?terms?|wins?|won|results?|coalition"
    r"|prime minister|chancellor|postpone\w*|reschedul\w*|annul\w*|fraud|run-?off|exit poll)\b", re.IGNORECASE)


LOCAL = re.compile(  # city and state matters, consumer rules and campaign talk
    r"\b(?:alderm[ae]n|city council|mayor|municipal\w*|parish|HC|High Court|borough|county|sheriff"
    r"|hopeful|unauthori[sz]ed colonies|demolish\w*|digital payments?|bad loans?|litigation funders"
    r"|customers|workers declare|farmers|cooking gas|ex-ambassador|former diplomat|citizenship"
    r"|governor(?:ship|'s race)|state (?:assembly|senate|budget)|school|bilateral relations|christmas greetings|student loans?|flow-through|announces closing"
    r"|oversubscribed|TV blackout|puppies|reduce your risk|appealing a|correspondence|visa overstay\w*"
    r"|magic quadrant|best hope|republican leader|coffee chain)\b",
    re.IGNORECASE)


def worth_showing(event: dict) -> bool:
    """The bar for the site. Article counts are not used, only whether anybody confirms it."""
    size = event["dimensions"]
    if event["verification"] == "single_source" or LOCAL.search(event["title"]):
        return False
    if event["title_language"] == "en" and event["verification"] != "official" and (
            rules.COMMENTARY.search(event["title"]) or rules.NOT_NEWS.search(event["title"])):
        return False  # opinion, forecasts and reports on the day's market prices
    if event["verification"] != "official" and event["independent_sources"] < 3 and not (
            event["title_language"] == "en" and event["publisher_kinds"].get("established newsroom")):
        return False  # two small sites are too thin: a third one or an established newsroom is needed
    if event["category"] == "corporate":
        return bool(event["companies"])
    if event["category"] == "election" and event["verification"] != "official":
        return bool(event["countries"]) and bool(NATIONAL_VOTE.search(event["title"]))
    if event["category"] == "disaster":
        return size["severity"] >= 0.65
    if event["category"] in ("politics", "election", "diplomacy", "regulation", "economic_policy"):
        return bool(event["countries"])
    return True


def profile(event: Event) -> dict[str, float]:
    """The words of an event: the sum of its stories' vectors, with length one."""
    total: Counter = Counter()
    for story in event.stories[:20] + event.stories[20:][-20:]:
        total.update(story.vector)
    size = sum(v * v for v in total.values()) ** 0.5 or 1.0
    return {t: v / size for t, v in total.items()}


def _one_subject(a: dict, b: dict, shape: dict[str, dict[str, float]]) -> float:
    """1 or more: the two events are so alike that only one of them is shown."""
    left, right = shape[a["event_id"]], shape[b["event_id"]]
    value = _alike(left, right) / ONE_SUBJECT
    gap = abs(utc(a["latest_development"]) - utc(b["latest_development"]))
    if a["title_language"] != b["title_language"] and a["category"] == b["category"] and (
            gap <= timedelta(days=3)):
        two = [{t: v for t, v in x.items() if t[0] != "t"} for x in (left, right)]
        size = [sum(v * v for v in x.values()) ** 0.5 or 1.0 for x in two]
        value = max(value, _alike(*two) / (size[0] * size[1]) / ONE_FOREIGN)
    return value


def _alike(a: dict[str, float], b: dict[str, float]) -> float:
    small, large = sorted((a, b), key=len)
    return sum(v * large[t] for t, v in small.items() if t in large)


ONE_SUBJECT = 0.45      # two events this alike are not both shown
ONE_FOREIGN = 0.62      # the same for two languages, by countries, concepts and names only
RELATED = 0.20          # two shown events this alike are linked


def _rank(event: dict) -> float:
    """The order in which events of one category get a place. It is not shown to readers."""
    size = event["dimensions"]
    return (size["economic_significance"] + size["severity"] + size["credibility"]
            + 0.3 * size["novelty"] - 0.5 * (event["status"] == "dormant")
            - 0.2 * (event["title_language"] != "en"))


def choose(events: list[dict], grouper: Grouper) -> list[dict]:
    """A fixed number of places per category, so that a loud subject cannot push out the others.

    An event that is much like one already chosen gets no place. It is named in the chosen one
    under "also", so nothing disappears without a trace.
    """
    rows = [e for e in events if worth_showing(e)]
    shape = {e["event_id"]: profile(grouper.events[e["event_id"]]) for e in rows}
    # Of two like events, show the one with an English headline, then the better confirmed one.
    rows.sort(key=lambda e: (e["title_language"] != "en", -e["independent_sources"], e["event_id"]))
    single: list[dict] = []
    by_country: dict[str, list[dict]] = {}
    for event in rows:
        others = {k["event_id"]: k for c in event["countries"][:4] for k in by_country.get(c, [])}
        near = max(((_one_subject(event, k, shape), i) for i, k in others.items()), default=(0.0, ""))
        if near[0] >= 1:
            others[near[1]].setdefault("also", []).append(
                {"event_id": event["event_id"], "title": event["title"],
                 "url": event["sources"][0]["url"]})
            continue
        single.append(event)
        for country in event["countries"][:4]:
            by_country.setdefault(country, []).append(event)
    single.sort(key=lambda e: (-_rank(e), e["event_id"]))
    used: Counter = Counter()
    kept: list[dict] = []
    for event in single:
        if used[event["category"]] < PLACES.get(event["category"], 16):
            used[event["category"]] += 1
            kept.append(event)
    for event in kept:
        mine, found = shape[event["event_id"]], []
        for other in kept:
            if other is not event and set(event["countries"][:3]) & set(other["countries"][:3]):
                value = _alike(mine, shape[other["event_id"]])
                if value >= RELATED:
                    found.append((value, other["event_id"]))
        event["related"] = [k for _, k in sorted(found, reverse=True)[:3]]
        event["also"] = event.get("also", [])[:5]
    return sorted(kept, key=lambda e: e["latest_development"], reverse=True)


# -------------------------------------------------------------------------------- edits by people


def attach_edit(data: Path, event_id: str, author: str, *, title: str | None = None,
                summary: str | None = None, category: str | None = None,
                impact_id: str | None = None, at: str | None = None) -> dict:
    """Record a better title, summary or category for an event, by a person or an AI.

    The file DATA/event_edits.json keeps every edit in a list per event. Nothing is replaced: the
    newest edit is shown, and the automatic text stays in the event under "original".
    """
    if not re.fullmatch(r"ev-\d{8}-[0-9a-f]{10}", event_id):
        raise ValueError(f"not an event id: {event_id}")
    if not author.strip():
        raise ValueError("an edit needs an author")
    if category is not None and category not in BASE:
        raise ValueError(f"unknown category: {category}")
    change = {k: v.strip() for k, v in (("title", title), ("summary", summary),
              ("category", category), ("impact_id", impact_id)) if v and v.strip()}
    if not change:
        raise ValueError("an edit needs a title, a summary, a category or an impact_id")
    edit = {"at": at or utcnow(), "author": author.strip(), **change}
    path = Path(data) / "event_edits.json"
    edits = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
    edits.setdefault(event_id, []).append(edit)
    _write(path, edits)
    return edit


def apply_edits(event: dict, edits: dict, aliases: dict[str, str] | None = None) -> dict:
    """Show the newest edited fields. The automatic ones move to "original"."""
    ids = [event["event_id"], *[old for old, new in (aliases or {}).items()
                                if new == event["event_id"]]]
    found = sorted((e for i in ids for e in edits.get(i, [])), key=lambda e: e["at"])
    if not found:
        return event
    fields = {k: e[k] for e in found for k in ("title", "summary", "category", "impact_id") if k in e}
    event["original"] = {k: event[k] for k in fields}
    event.update(fields)
    if "title" in fields:
        event["title_language"] = "en"
    event["edited"] = {"by": found[-1]["author"], "at": found[-1]["at"], "edits": len(found)}
    return event


def _write(path: Path, value) -> None:
    """Write to a second file and then swap, so that a reader never sees half a file."""
    path.parent.mkdir(parents=True, exist_ok=True)
    part = path.with_suffix(f".{os.getpid()}.part")
    part.write_text(json.dumps(value, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    part.replace(path)


# --------------------------------------------------------------------------------------- building


def build(data: Path, *, window: int = WINDOW, restart: bool = False,
          now: datetime | None = None) -> dict:
    data, now = Path(data), now or datetime.now(UTC)
    store, db = Store(data / "engine.db"), index(data)
    items = load(store, now - timedelta(days=window))
    if restart:
        with db:
            db.execute("DELETE FROM member")
            db.execute("DELETE FROM merged")
    known = {(s, k): e for s, k, e in db.execute("SELECT source, source_key, event_id FROM member")}
    aliases = dict(db.execute("SELECT old_id, event_id FROM merged"))

    def final(event_id: str) -> str:
        while event_id in aliases:
            event_id = aliases[event_id]
        return event_id

    grouper = group(items, {k: final(e) for k, e in known.items()})
    merged = []
    for _ in range(4):
        found = grouper.merge()
        merged += found
        if not found:
            break
    aliases |= dict(merged)
    stamp = utcnow()
    with db:
        db.executemany("INSERT OR IGNORE INTO member VALUES (?,?,?,?)", [
            (*key, event_id, stamp) for key, event_id in grouper.member.items() if key not in known])
        db.executemany("INSERT OR IGNORE INTO merged VALUES (?,?,?)",
                       [(old, new, stamp) for old, new in merged])
    tickers = company_names(data)
    pattern = re.compile(rf"\b(?:{'|'.join(re.escape(n) for n in sorted(tickers, key=len)[::-1])})\b"
                         ) if tickers else None
    every = [describe(e, grouper.weights, now, pattern, tickers) for e in grouper.events.values()]
    path = data / "event_edits.json"
    edits = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
    every = [apply_edits(e, edits, {o: final(o) for o in aliases}) for e in every]
    kept = choose(every, grouper)
    result = {
        "generated_at": now.isoformat(timespec="seconds"), "window_days": window,
        "credit": "News metadata: The GDELT Project, https://www.gdeltproject.org",
        "coverage": _coverage(db, items, every, kept), "events": kept}
    _write(data / "site" / "events.json", result)
    return result


def _coverage(db, items: list[Item], every: list[dict], kept: list[dict]) -> dict:
    """What the file is based on, so that a reader can see the gaps."""
    read = [name for (name,) in db.execute("SELECT name FROM slot WHERE state='read'")]
    days: dict[str, Counter] = {}
    for name in read:
        days.setdefault(f"{name[:4]}-{name[4:6]}-{name[6:8]}", Counter())[name.split("/")[1]] += 1
    first = min((i.seen for i in items), default=None)
    return {
        "documents": len(items), "official_documents": sum(i.official for i in items),
        "events_found": len(every), "events_shown": len(kept),
        "languages": len({i.language for i in items}),
        "oldest_document": first.isoformat() if first else None,
        "gdelt_files_read_per_day": {
            d: dict(c) for d, c in sorted(days.items()) if first and d >= first.date().isoformat()},
        "gdelt_files_per_full_day": {"english": 96, "translated": 96}}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("command", choices=["collect", "build"])
    parser.add_argument("--data", type=Path, default=DATA)
    parser.add_argument("--hours", type=int, default=None,
                        help="collect: read every file since then (default: 30, or since the last run)")
    parser.add_argument("--days", type=int, default=0, help="collect: also go back this many days")
    parser.add_argument("--every", type=int, default=60, help="collect: minutes between older files")
    parser.add_argument("--window", type=int, default=WINDOW, help="build: days of documents to read")
    parser.add_argument("--restart", action="store_true", help="build: forget earlier grouping")
    args = parser.parse_args()
    if args.command == "collect":
        report = collect(args.data, hours=args.hours, days=args.days, every=args.every)
        print(json.dumps(report, indent=1))
        failed = [k for k, v in report["feeds"].items() if v.startswith("FAILED")]
        if "error" in report["gdelt"] or not report["gdelt"]["files_read"]:
            failed.append("gdelt")
        if failed:
            raise SystemExit(f"failed: {', '.join(failed)}")
    else:
        result = build(args.data, window=args.window, restart=args.restart)
        print(json.dumps(result["coverage"], indent=1))


if __name__ == "__main__":
    main()
