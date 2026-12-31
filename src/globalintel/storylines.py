"""Puts the events that belong to one running matter under one storyline. See docs/news.md.

Document, story, event, storyline: a storyline is "US and Cuba: military conflict", an event is one
thing in it, such as the closing of the airspace. Fixed rules and counts decide, no AI service:

1. A dispute is two countries that events of force name together. It is found from the news itself.
2. An event belongs to a dispute if its stories name both sides, or name one side that is in the
   news for nothing else.
3. Trade between two countries is a storyline of its own.
4. What is left is joined only where words, countries and subject agree.
"""

from __future__ import annotations

import math
import re
from collections import Counter
from datetime import timedelta

from . import event_rules as rules
from . import events_auto as auto
from . import places
from .events_group import Core, Event, Story, core, dot, independent, profile, utc

FORCE = {"conflict", "infrastructure_attack", "shipping"}
# Matters that a dispute can hold. A tariff or a trade deal belongs to the trade between two countries.
IN_DISPUTE = FORCE | {"diplomacy", "sanctions", "politics", "economic_policy", "resource_disruption",
                      "export_control", "regulation"}
ONE_SIDE = FORCE | {"diplomacy", "sanctions"}    # here one side of a dispute is enough
TRADE = {"tariff", "trade_agreement", "export_control"}
BESIDE = {"regulation", "resource_disruption", "sanctions"}
NAMED = 0.25        # part of an event's stories that must name a side
NAMED_TRADE = 0.5   # the same for trade, where a third country is often only mentioned
HEAVY = 20.0        # publishers that a dispute needs, each counted by the part that names both sides
OWNED = 0.55        # a country is known for one dispute if so many of its events are in it
ALIKE_TOPIC, ALIKE_KIND, ALIKE = 0.14, 0.24, 0.36   # likeness of words that joins the rest
SHOWN = 14          # developments listed for one storyline
REPEAT = 0.42       # two headlines this alike tell one development
SHORT = {"US": "US", "GB": "UK", "EU": "EU", "AE": "UAE", "CD": "Congo", "PS": "Palestinians"}


def measures_of(inside: list[dict]) -> set[str]:
    """The measures that a storyline is about, from its events. One of many events that points to a
    measure is not enough: an article on coal made the war in Ukraine carry the oil price of Hormuz."""
    named = Counter(e["impact_id"] for e in inside if e.get("impact_id"))
    return {key for key, n in named.items() if n > 1 or n * 10 >= len(inside)}


def name(code: str) -> str:
    return SHORT.get(code) or auto.country_name(code)


def named(event: Event) -> dict[str, float]:
    """The part of an event's stories that names each country."""
    count: Counter = Counter()
    for story in event.stories:
        count.update(set(story.first.countries or story.first.lead_countries[:3]))
    return {c: n / len(event.stories) for c, n in count.items()}


def both(share: dict[str, float], least: float) -> list[tuple[str, str]]:
    held = sorted(c for c, part in share.items() if part >= least)
    return [(a, b) for n, a in enumerate(held) for b in held[n + 1:]]


def disputes(events: list[dict], shares: dict[str, dict[str, float]]) -> dict[tuple[str, str], float]:
    """Pairs of countries that events of force name together, with the weight of the reports."""
    weight: Counter = Counter()
    for event in events:
        if event["category"] in FORCE:
            share = shares[event["event_id"]]
            for pair in both(share, NAMED):
                weight[pair] += event["independent_sources"] * min(share[c] for c in pair)
    return {pair: w for pair, w in weight.items() if w >= HEAVY}


def known_for(events: list[dict], shares: dict, fights: dict) -> dict[str, tuple[str, str]]:
    """Countries that are in the news for one dispute, such as Cuba. The US never is."""
    seen, within = Counter(), Counter()
    for event in events:
        share = shares[event["event_id"]]
        for country in (c for c, part in share.items() if part >= NAMED_TRADE):
            seen[country] += 1
            for pair in fights:
                if country in pair and all(share.get(c, 0) >= NAMED for c in pair):
                    within[country, pair] += 1
    best: dict = {}
    for (country, pair), n in sorted(within.items(), key=lambda p: (-p[1], p[0])):
        if n >= 2 and n >= OWNED * seen[country]:
            best.setdefault(country, pair)
    return best


def key_of(event: dict, share: dict[str, float], fights: dict, known: dict) -> tuple | None:
    """The storyline that the countries and the category of an event point to."""
    kind = event["category"]
    if kind in IN_DISPUTE:
        found = [(min(share[c] for c in pair) * fights[pair] ** 0.25, pair)
                 for pair in both(share, NAMED) if pair in fights]
        if found:
            return "dispute", max(found)[1]
        most = max(share, key=lambda c: (share[c], c), default=None)
        if kind in ONE_SIDE and most in known and share[most] >= NAMED_TRADE:
            return "dispute", known[most]
    if kind in TRADE:
        pairs = both(share, NAMED_TRADE)
        if len(pairs) == 1:     # with three countries it is not clear whose trade it is
            return "trade", pairs[0]
    return None


def near(a: Core, b: Core, alike: float) -> bool:
    """Whether two events without a key are one matter."""
    if not a.lead or not b.lead or a.lead not in b.countries or b.lead not in a.countries:
        return False
    if a.topics & b.topics:
        return alike >= ALIKE_TOPIC
    apart = a.topics and b.topics
    if apart and a.category == b.category == "disaster":    # a flood and an epidemic in one country
        return False
    return alike >= (ALIKE_KIND if a.category == b.category and not apart else ALIKE)


def group(events: list[dict], found: dict[str, Event]) -> list[tuple[tuple | None, list[dict]]]:
    """The storylines, as (key, events). An event alone is a storyline of one."""
    events = sorted(events, key=lambda e: (-e["independent_sources"], e["event_id"]))
    shares = {e["event_id"]: named(found[e["event_id"]]) for e in events}
    shape = {e["event_id"]: profile(found[e["event_id"]]) for e in events}
    cores = {e["event_id"]: core(found[e["event_id"]]) for e in events}
    fights = disputes(events, shares)
    known = known_for(events, shares, fights)
    lines: list[tuple[tuple | None, list[dict]]] = []
    by_key: dict[tuple, list[dict]] = {}
    rest = []
    for event in events:
        key = key_of(event, shares[event["event_id"]], fights, known)
        if not key:
            rest.append(event)
        elif key in by_key:
            by_key[key].append(event)
        else:
            by_key[key] = [event]
            lines.append((key, by_key[key]))
    for event in rest[:]:       # a law or a raw material can be part of a trade matter that exists
        pairs = both(shares[event["event_id"]], NAMED_TRADE)
        if event["category"] in BESIDE and len(pairs) == 1 and ("trade", pairs[0]) in by_key:
            by_key["trade", pairs[0]].append(event)
            rest.remove(event)
    for event in rest:      # compared with the largest events of a storyline, so that chains cannot grow
        mine, best = event["event_id"], (0.0, None)
        for _, line in lines:
            for other in line[:3]:
                alike = dot(shape[mine], shape[other["event_id"]])
                if alike > best[0] and near(cores[mine], cores[other["event_id"]], alike):
                    best = alike, line
        if best[1] is None:
            lines.append((None, [event]))
        else:
            best[1].append(event)
    return lines


# ----------------------------------------------------------------------- name and developments


def _c(rule: str) -> re.Pattern:
    return re.compile(rf"\b(?:{rule})\b", re.IGNORECASE)


# The part of a storyline that a headline belongs to. The first rule that fits counts.
PARTS = [
    ("Protests and opinion", _c(
        r"protest(?:s|ers|ing|ed)?|rall(?:y|ies|ied) (?:against|to|held|for|in)|demonstrat\w+|march(?:es|ed)? against"
        r"|denounc\w+|refuse to|farce|bay of pigs|hands off|no (?:u\.?s\.? )?war|opinion|editorial|poll")),
    ("Politics at home", _c(
        r"war powers|impeach\w*|democrats?|republicans?|senat(?:e|ors?)|congress(?:ional|man|woman)?"
        r"|lawmakers?|parliament|testify|testifies|bipartisan|gop|resolution on")),
    ("Talks and diplomacy", _c(
        r"talks?|negotiat\w+|diploma\w+|ambassadors?|embass\w+|envoys?|un|u\.n\.|united nations"
        r"|security council|summit|ceasefire|truce|mediat\w+|evacuat\w+|foreign ministers?|dialogue"
        r"|condemns?|condemned|peace")),
    ("Sanctions and trade", _c(
        r"sanction\w*|tariffs?|embargo|blockade|frozen assets|exports?|imports?|trade")),
    ("Business and travel", _c(
        r"oil|gas|crude|prices?|flights?|airlines?|airspace|faa|shipping|tankers?|ports?|cruises?"
        r"|stocks?|markets?|travel|econom\w+|energy|fuel|power grid|blackouts?")),
]
BY_CATEGORY = {
    "conflict": "Military", "infrastructure_attack": "Military", "shipping": "Business and travel",
    "diplomacy": "Talks and diplomacy", "sanctions": "Sanctions and trade", "politics": "Politics at home",
    "election": "Politics at home", "tariff": "Sanctions and trade", "trade_agreement": "Sanctions and trade",
    "export_control": "Sanctions and trade", "resource_disruption": "Business and travel",
    "disaster": "What happened", "technology": "Technology"}
CLEAR = _c(r"security council|diplomats?|embass\w+|peace talks|flights?|airlines?|faa")    # beside "strikes"
HIT = _c(r"strikes?|struck|bomb\w*|missiles?|drones?|airstrikes?|attack(?:s|ed)?|troops|warships?|killed|kills")
SAYS = (r"says?|said|warns?|warned|vows?|vowed|rejects?|rejected|calls?|offers?|offered|denies|denied"
        r"|condemns?|condemned|urges?|tells?|told|cuts?|threatens?|threatened|declares?|declared|accuses?"
        r"|accused|demands?|refuses?|responds?|claims?|claimed|defends?|defended|insists?|announces?"
        r"|announced|confirms?|confirmed|agrees?|agreed|orders?|ordered|bans?|banned|mobili[sz]es?|retaliates?"
        r"|questions|discuss(?:es|ing)?|slams?|open to|suspends?|closes?|criticises|criticizes")
MATTER = {      # what two countries are in the news for, by the topic that most reports share
    "attacks on ships": "attacks on ships", "strait": "shipping", "airspace": "airspace incident",
    "missiles and drones": "missiles and drones", "sanctions": "sanctions"}


def part_of(title: str, category: str) -> str:
    """Which side of a storyline a headline shows: the fighting, talks, politics, and so on."""
    if category in FORCE and HIT.search(title) and not PARTS[0][1].search(title) and not (
            PARTS[1][1].search(title) or CLEAR.search(title)):
        return "Military" if category != "shipping" else "Business and travel"
    return next((label for label, rule in PARTS if rule.search(title)),
                BY_CATEGORY.get(category, "Economy"))


def speaker(title: str) -> str | None:
    """The country that acts or answers in a headline, if it opens the headline and a verb follows."""
    first = places.in_title(title)[:1]
    if not first:
        return None
    found = places.NAMES[first[0]].search(title)
    if not found or found.start() > 12:
        return None
    after = title[found.end():]
    if re.match(r"[-\s]Americans?\b", after):      # people of that origin, not the country
        return None
    return first[0] if re.match(rf"(?:['\u2019]s)?(?:\s[\w'\u2019.-]+){{0,3}}?\s(?:{SAYS})\b", after,
                                re.IGNORECASE) else None


def title_of(key: tuple | None, line: list[dict], found: dict[str, Event]) -> str:
    """A short plain name. Two countries and what is between them, else the best headline."""
    if not key or len(line) == 1:
        return line[0]["title"]
    kind, pair = key
    talk: Counter = Counter()       # the side that starts is not stated: the order is by reports
    for event in line:
        share = named(found[event["event_id"]])
        for country in pair:
            talk[country] += share.get(country, 0) * event["independent_sources"]
    one, two = sorted(pair, key=lambda c: (-talk[c], c))
    if kind == "trade":
        return f"{name(one)} and {name(two)}: trade"
    force = [e for e in line if e["category"] in FORCE]
    big = max(force or line, key=lambda e: e["independent_sources"])
    topics = core(found[big["event_id"]]).topics
    # the attack that made it a dispute can be too old to be listed: then it is called what is left of it
    if not force or len({e["category"] for e in line}) < 3 and len(line) < WAR_EVENTS:
        what = next((MATTER[t] for t in MATTER if t in topics), "tensions")
    else:
        what = "military conflict" if len(line) >= WAR_EVENTS else "conflict"
    return f"{name(one)} and {name(two)}: {what}"


WAR_EVENTS = 12      # so many events of one dispute are more than an incident


def _points(story: Story, event: dict, middle: dict[str, float]) -> float:
    title = story.first.title
    score = 0.35 * math.log2(1 + len(story.voices)) + dot(story.vector, middle)
    score += auto.title_points(story.first, event["category"], event["countries"])
    score -= 0.5 * bool(rules.COMMENTARY.search(title) or rules.NOT_NEWS.search(title))
    score -= 0.3 * story.first.commentary + 0.3 * title.isupper()
    score -= 0.6 * bool(rules.MASKED.search(title))
    score -= 0.3 * (title.endswith(("...", "\u2026", "?")) or not 30 <= len(title) <= 130)
    return score + 0.15 * (rules.publisher_kind(story.first.publisher) == "established newsroom")


def on_matter(title: str, category: str, key: tuple | None, known: dict) -> bool:
    """Whether a headline is about the storyline itself: both countries, or enough of a sign of them."""
    if not key:
        return True
    kind, pair = key
    here = set(pair) & set(places.in_title(title))
    if kind == "trade":
        return len(here) == 2
    # In a dispute one side is enough if it is known for it, or if the event is one of force.
    return len(here) == 2 or any(known.get(c) == pair for c in here) or bool(here and category in FORCE)


def developments(line: list[dict], found: dict[str, Event], limit: int = SHOWN,
                 key: tuple | None = None, known: dict | None = None) -> list[dict]:
    """What happened in a storyline, newest first, without repeats: one headline for each thing."""
    pool, last = [], max(utc(e["latest_development"]) for e in line)
    for event in line:
        whole = found[event["event_id"]]
        middle = profile(whole)
        stories = [s for s in whole.stories if s.first.language == "en"
                   and s.first.url.startswith(("https://", "http://"))]
        ranked = sorted(((_points(s, event, middle), s.first.key, s) for s in stories), reverse=True,
                        key=lambda p: (p[0], p[1]))[:40]
        pool += [(score + 0.6 * (n == 0) + 0.4 * (last - story.first.published <= timedelta(days=1)), key, story, event)
                 for n, (score, key, story) in enumerate(ranked)]
    if len(line) > 1:
        close = [p for p in pool if on_matter(p[2].first.title, p[3]["category"], key, known or {})]
        pool = close if len(close) >= 3 else pool
    pool.sort(key=lambda p: (-p[0], p[1]))
    kept: list[tuple[Story, dict]] = []
    days: Counter = Counter()
    for _, _, story, event in pool:
        day = story.first.published.date()
        if len(kept) == limit:
            break
        if days[day] >= max(3, limit // 2) or any(
                dot(story.vector, other.vector) >= REPEAT for other, _ in kept):
            continue
        days[day] += 1
        kept.append((story, event))
    rows = []
    for story, event in kept:
        item = story.first
        title = auto.tidy(item.title)
        rows.append({"at": item.published.isoformat(), "title": title, "publisher": item.publisher,
                     "url": item.url, "part": part_of(title, event["category"]),
                     "speaker": speaker(title), "event_id": event["event_id"],
                     "sources": len(story.voices)})
    return sorted(rows, key=lambda r: (r["at"], r["title"]), reverse=True)


def build(events: list[dict], found: dict[str, Event]) -> list[dict]:
    """The storylines of the events that are shown, the one with the latest news first."""
    out = []
    shared = {e["event_id"]: named(found[e["event_id"]]) for e in events}
    known = known_for(events, shared, disputes(events, shared))
    for key, line in group(events, found):
        first = min(line, key=lambda e: (e["first_seen"], e["event_id"]))
        shares: Counter = Counter()
        for event in line:
            for country, part in named(found[event["event_id"]]).items():
                shares[country] += part * event["independent_sources"]
        top = max(shares.values(), default=0)
        out.append({
            "storyline_id": f"line-{key[0]}-{'-'.join(key[1]).lower()}" if key and len(line) > 1
            else first["event_id"].replace("ev-", "line-", 1),
            "title": title_of(key, line, found), "kind": key[0] if key else "topic",
            "countries": [c for c, n in sorted(shares.items(), key=lambda p: (-p[1], p[0]))
                          if n >= NAMED * top][:4],
            "first_seen": first["first_seen"],
            "latest_development": max(line, key=lambda e: utc(e["latest_development"]))[
                "latest_development"],
            "independent_sources": line[0]["independent_sources"] if len(line) == 1 else independent(
                [s for e in line for s in found[e["event_id"]].stories]),
            "events": [e["event_id"] for e in line],
            "developments": developments(line, found, key=key, known=known)})
    return sorted(out, key=lambda s: (s["latest_development"], s["storyline_id"]), reverse=True)
