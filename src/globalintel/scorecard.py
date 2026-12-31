"""One score per S&P 500 company from everything that is going on. Fixed rules, no AI model.

    uv run python -m globalintel.scorecard build --data DATA

Writes DATA/site/scorecards.json. docs/scorecard.md explains the score in plain words.

Every event that reaches a company is put into one unit: percent of a year's sales, for good or for
bad. Measures in force have figures from the engine. News has none, so it gets a rough one:
reach x weight x scope x STAKE. The two sums, good and bad, become magnitudes from 0 to 100, and
score = 50 + (good - bad) / 2. The score is a size. It is not a probability and no price forecast.
"""

from __future__ import annotations

import argparse
import csv
import json
import math
import re
from collections import defaultdict
from datetime import datetime
from pathlib import Path

from . import archive, geo, industry_paths, named, places, timing
from . import chains as chain_rules
from .health import DATA, stamp, utcnow
from .readings import FEW, LOCAL, WIDE

VERSION = "9"      # 9: sanctions over human rights are aimed at persons. 8: a limit on exports of a good reaches its users and makers. 7: technology is a subject; fines with a stated amount; sizes of coups, embargoes and trade deals from past trade. 6: every confirmed event is read. 5: a storyline counts once at each place. 4: sizes of wars from past trade
TABLES = Path(__file__).resolve().parents[2] / "data"
STAKE = 2.0        # percent of the reached business that news of full weight puts at stake: our guess
# The size of an effect against STAKE, from US trade with the country after 47 wars, 14 earthquakes,
# 35 coups, 15 broad sanctions and 16 trade agreements.
# A war cost 14% of the trade and so some 6% of the business there. The other two were about zero in
# the total of a country. What is left of them stands for losses that such a total hides: our judgement.
MEASURED = {"attack": 3.0, "clash": 3.0, "disaster": 0.25, "truce": 0.25,
            "coup": 3.0, "embargo": 3.0, "trade_deal": 0.5}
FADE = 0.5         # the next event of the same kind at the same place counts half of the one before
STATED = 0.05      # a material that a filing names, when no share is known
MAKER = 0.5        # part of a maker's sales that is the material, when no share is known
PARTNER = 0.3      # a named supplier in the country
SECOND = 0.3       # what is passed on to a direct customer or supplier, when no share is known
SECOND_FROM = 0.1  # percent of sales: smaller effects are not followed further
MARGIN = 0.4       # part of lost sales that is lost profit, when the accounts do not say
AGREE = 1 / 3      # part of the headlines on a story that must say the same before it counts
TURN = 2           # so many newer headlines that say the opposite turn the story around
FLOOR = 0.0005     # percent of sales: less is not listed
MOST_DRIVERS, MOST_NEXT = 25, 8
NAMED = "named company"
LIVE = {"new": 1.0, "escalating": 1.0, "developing": 0.8, "de-escalating": 0.5, "dormant": 0.3}
ENERGY = {"crude_oil": "crude oil and natural gas", "diesel_and_fuel": "refined fuels",
          "natural_gas": "piped natural gas", "electricity": "electricity", "coal": "coal"}

# What a kind of news does to a company that has business in the place.
AT_PLACE = {"conflict": "War or unrest where it does business",
            "infrastructure_attack": "Attacks on plants or networks where it does business",
            "disaster": "A disaster where it does business"}
WITH_US = {"sanctions": "Sanctions limit trade with a market or source",
           "export_control": "Export limits cut trade with a market or source",
           "tariff": "Duties make trade with a market or source dearer"}
EASED = {"trade_agreement": "Easier trade with a market or source"}
SHORT = {"resource_disruption", "infrastructure_attack", "shipping", "export_control"}


def _c(words: str) -> re.Pattern[str]:
    return re.compile(rf"\b(?:{words})\b", re.IGNORECASE)


# A headline counts only if it says that something happened. Plans, opinions and history do not.
HARM = _c(r"attack(?:s|ed)?|strikes?|struck|hits?|bomb\w*|shell(?:s|ed|ing)|invad\w+|invasion|war on"
          r"|kill(?:s|ed)?|explo(?:des?|ded|sions?)|blackouts?|outages?|blockades?|coup|clash\w*"
          r"|(?:earth)?quakes?|floods?|hurricane|typhoon|cyclone|wildfires?|eruption|tsunami"
          r"|state of emergency|mobili[sz]\w+|unrest|riots?|surpass\w*|dead|sinks?")
PLACED = _c(r"impos\w+|slaps?|hik\w+|rais\w+|take[s]? effect|in force|begins?|starts?|signs?|signed"
            r"|orders?|bans?|banned|tighten\w*|expand\w*|adds?|sanctions?|blacklist\w*|restrict\w*"
            r"|adopts?|approv\w+|triggers?")
# "Extended" is not here: what stays as it was changes nothing.
AGREED = _c(r"sign(?:s|ed)?|agree[sd]?|inks?|ratif\w+|approv\w+|take[s]? effect")
PEACE = _c(r"cease-?fires?|truce|peace (?:deal|agreement|accord)")
LOST = _c(r"halt(?:s|ed)?|shut(?:s|down)?|clos(?:es?|ed|ure)|suspend(?:s|ed)?|attack(?:s|ed)?|strikes?"
          r"|struck|hits?|bans?|banned|restrict(?:s|ed|ions?)|block(?:s|ed|ade)|shortages?"
          r"|collapse[sd]?|outages?|blackouts?|damage[sd]?|disrupt\w*|cuts? off|seiz\w+|sinks?"
          r"|prohibits?|falls? to|spill|ablaze|(?:curb|limit)s? (?:on )?exports?|export (?:bans?|curbs?|controls?|restrictions?|limits?)")
BACK = _c(r"reopen(?:s|ed)?|re-opens?|resum\w+|restor\w+|restarts?|lifts? (?:ban|curbs?|limits?)")
# Not certain, only words, about the past, or the opposite of the act.
NOT_SO = _c(r"to (?:sign|impose|ban|raise|hike|agree|begin|start|close|halt)|could|may|might|would|if|should|wants?|warn(?:s|ed)?|threat\w*|consider\w*|seek\w*|asks?"
            r"|talks?|plans?|eyes?|expect\w*|fears?|risks?|urges?|calls? for|propos\w+|lobby|likely"
            r"|analysis|opinion|study|anniversary|history|remembers?|genocid\w*|movie|film|book"
            r"|foil\w*|no|not|never|denies|denied|despite|avoid\w*|veto\w*|reject\w*|turns? down"
            r"|refund\w*|exempt\w*|delay\w*|unexplained|1[89]\d\d")
# Goods and costs that a rule of chains.py leads to.
LEADS_TO = {"effect:fuel_prices": ("crude_oil", "diesel_and_fuel"),
            "effect:airline_costs": (), "effect:lng_prices": ("natural_gas",),
            "effect:fertiliser_prices": ("ammonia_fertiliser",),
            "effect:food_prices": ("wheat", "corn", "soybeans", "vegetable_oils", "sugar"),
            "effect:lost_inputs": ("rare_earths", "gallium_germanium", "tungsten")}


def magnitude(pct: float) -> float:
    """The scale of the API: 0.1% of sales is 26, 1% is 50, 10% is 75."""
    return min(100.0, 25 * math.log10(1 + max(0.0, pct) / 0.01))


def score(up: float, down: float) -> int:
    return round(50 + (magnitude(up) - magnitude(down)) / 2)


def read(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}


def table(name: str) -> list[dict]:
    with (TABLES / name).open(encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f))


# ---------------------------------------------------------------- figures of measures


def from_figures(row: list, margin: float) -> dict | None:
    """Good and bad in percent of a year's sales, as [low, central, high] sizes. A gain and a cost
    from the same event are netted here, like an oil company that buys and sells dearer oil. The
    API shows both apart at /companies/TICKER/impact."""
    effect, lost = row[3], row[4]
    if not effect and not lost:
        return None
    net = [v or 0 for v in effect[1]] if effect else [0, 0, 0]
    gone = [(v or 0) * margin for v in lost[1]] if lost else [0, 0, 0]
    up = [max(0, v) for v in net]
    down = [max(0, -v) + g for v, g in zip(net, gone, strict=True)]
    # The low case of an event is not always the small one, so the ends are put in order.
    return {"up": [min(up), up[1], max(up)], "down": [min(down), down[1], max(down)]}


# ---------------------------------------------------------------- what a company depends on


class Firm:
    """Where a company does business and what it needs, as shares from 0 to 1 with the proof."""

    def __init__(self, raw: dict, links: list[dict], homes: dict[str, str]) -> None:
        self.ticker, self.name, self.sector = raw["ticker"], raw["name"], raw["sector"]
        books = raw.get("accounts") or {}
        sales, costs = books.get("revenue"), books.get("cost_of_sales")
        self.sales = sales
        self.margin = min(1.0, max(0.05, 1 - costs / sales)) if sales and costs else MARGIN
        self.places: dict[str, tuple[float, str, bool]] = {}
        self.sells: dict[str, tuple[float, str, bool]] = {}
        self.uses: dict[str, tuple[float, str, bool]] = {}
        self.makes: dict[str, tuple[float, str, bool]] = {}
        self.partners: list[tuple[str, str, float, bool]] = []
        for part in raw.get("sales_in") or []:
            self.keep(self.places, part["country"], part.get("share"), "it sells there", True)
            self.keep(self.sells, part["country"], part.get("share"), "it sells there", True)
        for part in raw.get("assets_in") or []:
            self.keep(self.places, part["country"], part.get("share"), "it has assets there", True)
        plants = raw.get("plants_in") or []
        for country in plants:  # the filing names the countries and gives no shares
            self.keep(self.places, country, 1 / (len(plants) + 2), "it has plants there", False)
        energy = (raw.get("energy") or {}).get("share_of_output") or {}
        for goods, name in ENERGY.items():
            if (energy.get(name) or 0) >= 0.01:
                self.keep(self.uses, goods, energy[name], "its industry buys it", True)
        for link in links:
            if link.get("status") == "not named again" or link["confidence"] == "low":
                continue
            own, to = link["from"] == self.ticker, link["to"]
            other = to if own else link["from"]
            if own and to.startswith("commodity:"):
                goods = to[10:]
                if link["kind"] == "makes_commodity":
                    self.keep(self.makes, goods, link.get("share") or MAKER, "it makes it",
                              bool(link.get("share")))
                elif goods not in self.uses:
                    self.keep(self.uses, goods, STATED, "it names it as an input", False)
            elif own and link["kind"] in ("supplier", "contract_manufacturer") and to in homes:
                self.keep(self.places, homes[to], PARTNER, f"{to} supplies it from there", False)
            elif link["kind"] in ("supplier", "contract_manufacturer", "customer"):
                # As its own supplier, or as the supplier of the one that wrote the report.
                buys = own == (link["kind"] != "customer")
                share = link.get("share") if not buys else None
                self.partners.append((other, "supplier" if buys else "customer",
                                      share or SECOND, bool(share)))
        self.places.pop("US", None)  # nearly all of them: it would tell nothing apart
        for goods in self.makes:
            self.uses.pop(goods, None)

    @staticmethod
    def keep(where: dict, key: str, share: float | None, why: str, known: bool) -> None:
        if share and share > where.get(key, (0,))[0]:
            where[key] = min(1.0, share), why, known


# ---------------------------------------------------------------- news


def weight(event: dict) -> float:
    size = event["dimensions"]
    return round((size.get("severity") or 0) * (size.get("credibility") or 0.5)
                 * LIVE.get(event["status"], 0.3), 4)


def goods_words() -> list[tuple[str, re.Pattern]]:
    return [(r["commodity"], re.compile(rf"\b(?:{r['words']})\b", re.IGNORECASE))
            for r in table("goods_words.csv")]


def goods_in(title: str, words: list[tuple[str, re.Pattern]]) -> list[str]:
    return [name for name, pattern in words if pattern.search(title)]


def meaning(event: dict, goods: list[str]) -> list[tuple[str, str, float, str]]:
    """(what is touched, which one, how much of the weight counts, why). Minus is bad for those
    who use it or do business there. Empty: the rules cannot tell.

    The rules are strict on purpose. Wrong news in a score is worse than news left out."""
    kind, title = event["category"], event["title"]
    if NOT_SO.search(title):
        return []
    named = places.in_title(title)
    lands = [c for c in event["countries"] if c in named]
    abroad, partners = [c for c in lands if c != "US"], "US" in lands
    wide = 1 if WIDE.search(title) else LOCAL
    trade = LOCAL if FEW.search(title) else 1
    out = []
    if kind in EASED:
        if partners and AGREED.search(title):
            out += [("place", c, trade, EASED[kind]) for c in abroad]
    elif PEACE.search(title) and AGREED.search(title):
        out += [("place", c, 1, "Fighting stops where it does business") for c in abroad]
    elif kind in AT_PLACE and HARM.search(title) and not BACK.search(title):
        # The first country is where it happens. The others are often only mentioned.
        out += [("place", c, -wide, AT_PLACE[kind]) for c in lands[:1] if c != "US"]
    elif kind in WITH_US and partners and PLACED.search(title):
        out += [("place", c, -trade, WITH_US[kind]) for c in abroad]
    # What the US does not sell abroad is not scarce for companies in the US.
    kept_home = kind == "export_control" and (named or event["countries"] or ["US"])[0] == "US"
    if kind in SHORT and goods and not kept_home and "price" not in title.lower():
        if BACK.search(title):
            out += [("goods", g, wide, "Supply comes back") for g in goods]
        elif LOST.search(title):
            out += [("goods", g, -wide, "Less supply") for g in goods]
    return out


def headlines(event: dict) -> list[str]:
    """The English headlines that we have on the story, oldest first."""
    seen = {}
    for entry in [*(event.get("history") or []), event]:
        for source in entry.get("sources") or []:
            if source.get("language") == "en" and source.get("title"):
                seen.setdefault(source["title"], source.get("published_at") or "")
    return sorted(seen, key=lambda title: (seen[title], title))


def reading(event: dict, words: list[tuple[str, re.Pattern]]) -> list[tuple[str, str, float, str]]:
    """What the story means, in the form of meaning(). All its headlines vote, so that a new wording
    of the title alone changes nothing. A real turn counts as soon as TURN headlines tell it.

    Where the reader (readings.py) has read the story, it decides about places, and it must agree
    that something happened to the goods. The word rules are the fallback for stories without it."""
    if told := event.get("reading"):
        found = [("market" if t.get("reaches") == "sellers" else "place", t["country"], t["sign"] * t["size"] * t["part"]
                  * MEASURED.get(t.get("like") or t["kind"], 1.0), t["why"]) for t in told["touches"] if t["part"]]
        if told["loss"]:
            old = reading({k: v for k, v in event.items() if k != "reading"}, words)
            found += [p for p in old if p[0] == "goods" and p[1] in told["loss"]]
        return found
    titles = headlines(event)
    if not titles:
        if event.get("title_from") == "data":
            return []  # "News on sanctions: ..." is a title of ours. It does not say what happened.
        titles = [event["title"]]
    votes: dict[tuple[str, str, bool], list[tuple[int, float, str]]] = defaultdict(list)
    for n, title in enumerate(titles):
        for what, which, sign, why in meaning(event | {"title": title}, goods_in(title, words)):
            votes[what, which, sign > 0].append((n, sign, why))
    out = []
    for (what, which, good), said in votes.items():
        against = votes.get((what, which, not good), [])
        turned = len(said) >= TURN and against and said[-TURN][0] > against[-1][0]
        overtaken = len(against) >= TURN and against[-TURN][0] > said[-1][0]
        enough = len(said) >= AGREE * len(titles) and len(said) > len(against)
        if turned or (enough and not overtaken):
            sizes = sorted(said, key=lambda vote: abs(vote[1]))
            _, sign, why = sizes[(len(sizes) - 1) // 2]  # the middle one, the smaller of two
            out.append((what, which, sign, why))
    return out


def label(event: dict, points: list, words: list[tuple[str, re.Pattern]]) -> str:
    """The title of the story, or its newest headline that tells what was counted."""
    if told := event.get("reading"):
        said = [t["headline"] for t in told["touches"] if t["part"]] + [
            title for goods, title in told["loss"].items() if ("goods", goods) in {p[:2] for p in points}]
        return said[0] if said else event["title"]
    counted = {(what, which, sign > 0) for what, which, sign, _ in points}
    for title in [event["title"], *reversed(headlines(event))]:
        told = meaning(event | {"title": title}, goods_in(title, words))
        if counted & {(what, which, sign > 0) for what, which, sign, _ in told}:
            return title
    return event["title"]


def reached(firm: Firm, what: str, which: str, sign: float) -> tuple[float, float, str, bool] | None:
    if what == "market" and which in firm.sells:  # only what it sells there
        share, why, known = firm.sells[which]
        return share, sign, why, known
    if what == "place" and which in firm.places:
        share, why, known = firm.places[which]
        return share, sign, why, known
    if what == "goods" and which in firm.makes:  # a maker elsewhere sells dearer
        share, why, known = firm.makes[which]
        return share, -sign, why, known
    if what == "goods" and which in firm.uses:
        share, why, known = firm.uses[which]
        return share, sign, why, known
    return None


def regional(event: dict, tickers: set[str]) -> tuple[dict, list[dict]]:
    """What a story means for industries that live from a region, such as cruise lines.

    First: ticker -> (share of the company, strength in the region, rule), where a filing gives the
    share of a region that the event reaches (geo.near). Second: the companies for which a source
    tells only the direction, or whose share is not known. Those never count in the score."""
    told = event.get("reading")
    if not told:
        return {}, []
    sized, only = {}, {}
    for touch in told["touches"]:
        kind, where = touch["kind"], touch["country"]
        if not touch["part"] or touch["sign"] > 0:
            continue
        if where not in geo.countries():    # "EU" is named like a country, but has no place on the map
            continue
        reach = {n.what: n for n in geo.near(where, kind if kind in ("attack", "disaster") else "attack")
                 if n.kind == "region"}
        for hit in industry_paths.paths(kind, (where,), tuple(told["actor"]), (where,),
                                        tuple(told["goods"]), told["route"], told["site"],
                                        touch["headline"], unknown=True):
            if hit.ticker not in tickers:
                continue
            region = _region_of(hit.share, where, reach)
            if region:
                strength, name = region
                size = hit.share.high * strength * touch["size"] * touch["part"]
                if size > sized.get(hit.ticker, (0,))[0]:
                    sized[hit.ticker] = size, hit, name, touch
            else:
                only.setdefault((hit.ticker, hit.sign), {
                    "ticker": hit.ticker, "sign": hit.sign, "rule": hit.rule["id"],
                    "why": hit.rule["finding"], "source": hit.rule["source_url"],
                    "speed": hit.rule["speed"], "evidence": hit.rule["evidence"]})
    return sized, [o for (ticker, _), o in only.items() if ticker not in sized]


def _region_of(share, where: str, reach: dict) -> tuple[float, str] | None:
    """How strongly the event reaches the region that the filing gives a share for, or None."""
    if not share or not share.tight:
        return None
    if share.fit == "exact":
        return 1.0, share.region
    held = [(n.strength, name) for name, n in reach.items() if name in share.region]
    return min(held) if held else None


# ---------------------------------------------------------------- one company


def driver(event: dict, kind: str, up: list, down: list, path: list, why: str, *,
           basis: str, group: str, sure: str) -> dict:
    return {"event_id": event["id"], "title": event["title"], "kind": kind, "basis": basis,
            "up": [round(v, 5) for v in up], "down": [round(v, 5) for v in down],
            "path": path, "why": why, "group": group, "confidence": sure}


def fade(drivers: list[dict], line_of: dict[str, str] | None = None) -> None:
    """News of the same kind at the same place is often one story. The largest counts in full,
    the next one half, then a quarter. So a loud story cannot add up without end.

    Events of one storyline are parts of one matter: of these only the largest stays."""
    line_of = line_of or {}
    groups = defaultdict(list)
    for d in drivers:
        if d["kind"] == "news":
            groups[d["group"]].append(d)
    for group in groups.values():
        group.sort(key=lambda d: (-max(d["up"][1], d["down"][1]), d["event_id"]))
        told, kept = set(), []
        for d in group:
            line = line_of.get(d["event_id"], d["event_id"])
            if line in told:
                drivers.remove(d)
            else:
                told.add(line)
                kept.append(d)
        for n, d in enumerate(kept):
            part = FADE ** n
            d["counted"] = part
            for side in ("up", "down"):
                d[side] = [round(v * part, 5) for v in d[side]]


def total(drivers: list[dict], side: str, end: int = 1, kinds: tuple = ("measure", "news", "chain")
          ) -> float:
    return sum(d[side][end] for d in drivers if d["kind"] in kinds)


def through(d: dict) -> str:
    """The way by which a driver works, in one short name."""
    if d["kind"] == "chain":
        return "a customer or supplier is hit"
    if d["kind"] == "measure":
        return d["path"][1].removeprefix("mechanism:").replace("_", " ")
    return d["why"].split(":")[0].split(". ")[0]


def made_of(drivers: list[dict]) -> list[dict]:
    """The two totals of a card, split by the way they work. The rows add up to the totals."""
    rows: dict[tuple[str, str], list[float]] = defaultdict(lambda: [0.0, 0.0, 0])
    for d in drivers:
        row = rows[through(d), "indirect" if d["kind"] == "chain" else "direct"]
        row[0], row[1], row[2] = row[0] + d["up"][1], row[1] + d["down"][1], row[2] + 1
    whole = sum(up + down for up, down, _ in rows.values())
    return [{"through": name, "reach": reach, "up": round(up, 5), "down": round(down, 5), "drivers": n,
             "part": round((up + down) / whole, 3) if whole else 0.0, "timing": timing.of(name)}
            for (name, reach), (up, down, n) in sorted(rows.items(), key=lambda r: (-sum(r[1][:2]), r[0]))]


def sure_of(drivers: list[dict], official: set[str]) -> dict | None:
    """What the score rests on. Two questions that one word for confidence mixes up. Each answer is a
    part of the total from 0 to 1, and no probability."""
    whole = sum(d["up"][1] + d["down"][1] for d in drivers)
    if not whole:
        return None

    def part(fits) -> float:
        return round(sum(d["up"][1] + d["down"][1] for d in drivers if fits(d)) / whole, 3)

    return {"event_documented": part(lambda d: d["kind"] == "measure" or d["event_id"] in official),
            "size_from_own_figures": part(lambda d: d["confidence"] == "medium")}


def works_through(data: Path, name: str) -> str:
    """The mechanism of a measure, as a step on the path. Measures that share it meet there."""
    channels = read(data / "shocks" / f"{name}.json").get("channels") or [{}]
    return f"mechanism:{channels[0].get('type', 'other')}"


def reason(body: dict, row: list) -> str:
    net = row[3][1][1] if row[3] and row[3][1] else 0
    parts = [body.get("own") or "Own costs"] if net and net < 0 else [
        "It earns more or pays less"] if net else []
    return ". ".join(parts + (["Sales at risk"] if row[4] else [])) or "No clear effect"


def build(data: Path, now: datetime | None = None) -> dict:
    now, site = now or utcnow(), data / "site"
    firms_file, links = read(site / "companies.json"), read(site / "links.json").get("links", [])
    if not firms_file:
        raise SystemExit("companies.json is missing. Run the step graph build first.")
    listed = read(site / "impacts.json").get("impacts", [])
    news_file, chain_file = read(site / "events.json"), read(site / "chains.json")
    line_of = {e: s["storyline_id"] for s in read(site / "storylines.json").get("storylines", [])
               for e in s["events"]}
    homes = {r["name"]: r["country"] for r in table("supplier_homes.csv")}
    one_firm = defaultdict(list)    # Alphabet and others have two shares of one company
    for c in firms_file["companies"]:
        one_firm[c["name"].split(" (Class")[0]].append(c["ticker"])
    shares_of = {ticker: group for group in one_firm.values() for ticker in group}
    words = goods_words()
    mine = defaultdict(list)
    for link in links:
        mine[link["from"]].append(link)
        if link["to"] != link["from"]:
            mine[link["to"]].append(link)
    firms = {c["ticker"]: Firm(c, mine[c["ticker"]], homes) for c in firms_file["companies"]}
    found: dict[str, list[dict]] = {t: [] for t in firms}
    coming: dict[str, list[dict]] = {t: [] for t in firms}
    linked: dict[str, int] = {t: 0 for t in firms}
    direction: dict[str, list[dict]] = {t: [] for t in firms}

    for entry in listed:
        body = read(site / "impacts" / f"{entry['impact_id']}.json")
        event = {"id": entry["impact_id"], "title": entry["title"]}
        live = entry["status"] == "In force"
        if not body or entry["status"] in ("Withdrawn", "Ended"):
            continue
        middle = works_through(data, event["id"])
        for row in body["rows"]:
            firm = firms.get(row[0])
            size = from_figures(row, firm.margin) if firm else None
            if not size:
                continue
            linked[firm.ticker] += 1
            basis = body["evidence"][row[1]][0]
            made = driver(event, "measure", size["up"], size["down"],
                          [event["id"], middle, f"company:{firm.ticker}"], reason(body, row),
                          basis=basis, group=f"measure:{event['id']}",
                          sure="medium" if "iling" in basis else "low")
            if max(made["up"][1], made["down"][1], made["up"][2], made["down"][2]) < FLOOR:
                continue
            if live:
                found[firm.ticker].append(made | {"counted": 1.0})
            else:
                coming[firm.ticker].append({
                    "event_id": event["id"], "title": event["title"], "kind": "measure",
                    "status": entry["status"], "up": made["up"], "down": made["down"],
                    "score_if": None, "why": "Not in force. It is not in the score."})

    news = news_file.get("events", [])
    placed, unclear = set(), []
    for raw in news:
        if raw.get("impact_id") or raw["status"] in ("reversed", "resolved"):
            continue  # its figures are counted already, or it is over
        points = reading(raw, words)
        size = weight(raw)
        event = {"id": raw["event_id"], "title": label(raw, points, words)}
        if not points:
            unclear.append(raw["event_id"])
        by_region, only = regional(raw, set(firms))
        for touch in only:
            direction[touch["ticker"]].append(touch | {"event_id": event["id"], "title": event["title"]})
        for said in raw.get("named", []):    # a fine, a hack, a ban or a lawsuit of one company
            for firm in (firms[t] for t in shares_of[said["ticker"]]):
                about = {"event_id": event["id"], "title": said["headline"]}
                if said["amount_musd"] and firm.sales:
                    low, middle, high = named.cost_pct(said["amount_musd"], firm.sales)
                    if middle >= FLOOR:
                        placed.add(raw["event_id"])
                        found[firm.ticker].append(driver(
                            {"id": raw["event_id"], "title": said["headline"]}, "news", [0.0] * 3,
                            [low, middle, high], [raw["event_id"], f"company:{firm.ticker}"],
                            f"{said['why']}: ${said['amount_musd']:,.0f} million, a one-off cost that we spread over"
                            f" {named.SPREAD} years.", basis="Amount stated in the news, sales from its accounts",
                            group=NAMED, sure="medium"))
                else:
                    direction[firm.ticker].append(about | {
                        "ticker": firm.ticker, "sign": -1, "rule": f"named:{said['kind']}", "why": said["why"],
                        "source": None, "speed": None, "evidence": "Headlines that name the company"})
        for firm in firms.values():
            best = None
            for what, which, sign, why in points:
                hit = reached(firm, what, which, sign)
                if hit and (best is None or hit[0] * abs(hit[1]) > best[0][0] * abs(best[0][1])):
                    best = hit, what, which, why
            part, hit, region, touch = by_region.get(firm.ticker, (0, None, "", None))
            if hit and (best is None or part > best[0][0] * abs(best[0][1])):
                pct = part * size * STAKE
                if pct >= FLOOR:
                    placed.add(raw["event_id"])
                    side, none = [pct / 3, pct, pct * 3], [0.0] * 3
                    found[firm.ticker].append(driver(
                        event | {"title": touch["headline"]}, "news", side if hit.sign > 0 else none,
                        side if hit.sign < 0 else none,
                        [raw["event_id"], f"region:{region}", f"company:{firm.ticker}"],
                        f"{hit.rule['finding']}. {hit.share.high:.0%} of its {hit.share.what} is in"
                        f" {hit.share.region}.",
                        basis="Rule for its industry, share of the region from a filing",
                        group=f"{hit.rule['id']}:{region}", sure="low"))
                continue
            if best:
                (share, sign, how, known), what, which, why = best
                pct = share * size * abs(sign) * STAKE
                if pct < FLOOR:
                    continue
                placed.add(raw["event_id"])
                node = f"{'country' if what in ('place', 'market') else 'commodity'}:{which}"
                side = [pct / 3, pct, pct * 3]  # nobody knows this well: a wide range
                none = [0.0] * 3
                found[firm.ticker].append(driver(
                    event, "news", side if sign > 0 else none, side if sign < 0 else none,
                    [raw["event_id"], node, f"company:{firm.ticker}"], f"{why}: {how}.",
                    basis="Rule for news, share from a filing or its industry" if known else
                    "Rule for news, share assumed", group=f"{why}:{node}", sure="low"))
    for drivers in found.values():
        fade(drivers, line_of)

    # One step further: what hits a company in the news also reaches its customers and suppliers.
    # A fine stays with the company that pays it.
    first = {t: [d for d in drivers if d["kind"] == "news" and d["group"] != NAMED
                 and max(d["up"][1], d["down"][1]) >= SECOND_FROM] for t, drivers in found.items()}
    for firm in firms.values():
        have = {d["event_id"] for d in found[firm.ticker]}
        best: dict[str, dict] = {}
        for other, role, share, known in firm.partners:
            for d in first.get(other, []):
                if d["event_id"] in have:
                    continue
                # A blow to a supplier or a customer is bad. A gain there is not passed on.
                down = [v * share for v in d["down"]]
                if down[1] < FLOOR or down[1] <= best.get(d["event_id"], {"down": [0, 0]})["down"][1]:
                    continue
                best[d["event_id"]] = driver(
                    {"id": d["event_id"], "title": d["title"]}, "chain", [0.0] * 3, down,
                    [*d["path"], f"company:{firm.ticker}"],
                    f"It reaches the {role} {firms[other].name}. {d['why']}",
                    basis="Second step, share from a filing" if known else
                    "Second step, share assumed", group="chain", sure="low") | {"counted": 1.0}
        found[firm.ticker] += best.values()

    reach = reach_of(found, firms)
    steps = chain_rules.active(chain_file, news_file, read(site / "relations.json")
                               ) if chain_file and news else []
    history_path = data / "score_history.json"
    history = read(history_path)
    today = now.date().isoformat()
    before = max((d for d in history if d < today), default=None)
    official = {e["event_id"] for e in news if e.get("verification") == "official"}
    cards = []
    for ticker, firm in firms.items():
        cards.append(card(firm, found[ticker], coming[ticker], next_steps(firm, steps),
                          linked[ticker], history.get(before, {}).get(ticker), official)
                     | {"direction_only": one_each(direction[ticker])})
    known = sorted(c["score"] for c in cards if c["score"] is not None)
    for c in cards:
        if c["score"] is not None:
            c["better_than_pct"] = round(100 * sum(s < c["score"] for s in known) / len(known))
    history[today] = {c["ticker"]: c["score"] for c in cards}
    for old in sorted(history)[:-400]:
        del history[old]
    write(history_path, history)
    out = {"version": VERSION, "generated_at": stamp(now), "compared_with": before,
           "meaning": "0 is heavy pressure, 50 is neutral, 100 is strong support. A size, not a"
                      " probability and not a price forecast.",
           "stake_pct": STAKE, "measured_sizes": MEASURED, "coverage": {
               "companies": len(cards), "with_score": len(known), "measures_counted": sum(
                   e["status"] == "In force" for e in listed), "news_read": len(news),
               "news_that_reach_a_company": len(placed), "news_without_a_rule": len(unclear)},
           "reach": reach, "cards": cards}
    write(site / "scorecards.json", out)
    archive.keep(data, out)
    return out


def reach_of(found: dict[str, list[dict]], firms: dict[str, Firm]) -> dict[str, dict]:
    """How much business one event touches: companies, and dollars a year by our central figure.

    Each event alone, before events that overlap are reduced. So the figures of two events must not be
    added. It ranks events by economic weight, where the number of reports would rank them by noise."""
    out: dict[str, dict] = {}
    for ticker, drivers in found.items():
        sales = firms[ticker].sales or 0
        for d in drivers:
            row = out.setdefault(d["event_id"], {"companies": set(), "gain_musd": 0.0, "loss_musd": 0.0})
            row["companies"].add(ticker)
            row["gain_musd"] += d["up"][1] * sales / 1e8    # a percentage of sales, in millions
            row["loss_musd"] += d["down"][1] * sales / 1e8
    ranked = sorted(out.items(), key=lambda kv: (-kv[1]["gain_musd"] - kv[1]["loss_musd"], kv[0]))
    return {name: {"rank": n, "companies": len(row["companies"]), "gain_musd": round(row["gain_musd"], 1),
                   "loss_musd": round(row["loss_musd"], 1)} for n, (name, row) in enumerate(ranked, 1)}


def one_each(touches: list[dict]) -> list[dict]:
    """One entry per rule, with the first story, and how many stories say the same."""
    out: dict[str, dict] = {}
    for touch in touches:
        held = out.setdefault(touch["rule"], {k: v for k, v in touch.items() if k != "ticker"}
                              | {"stories": 0})
        held["stories"] += 1
    return sorted(out.values(), key=lambda t: (-t["stories"], t["rule"]))[:MOST_NEXT]


def next_steps(firm: Firm, steps: list[dict]) -> list[dict]:
    """Rules of what may follow, where the company needs the goods. Never part of the score."""
    out = []
    for step in steps:
        chain, goal = step["chain"], step["chain"]["to"]["id"]
        for goods in LEADS_TO.get(goal, ()):
            side = "uses" if goods in firm.uses else "makes" if goods in firm.makes else None
            if side:
                out.append({
                    "event_id": step["because"][0]["id"], "title": chain["to"]["name"],
                    "kind": "rule", "status": "Possible next step", "up": None, "down": None,
                    "score_if": None, "why": f"{chain['from']['name']} can lead to this."
                    f" The company {side} {goods.replace('_', ' ')}."})
                break
    seen, kept = set(), []
    for item in out:
        if item["title"] not in seen:
            seen.add(item["title"])
            kept.append(item)
    return kept


def card(firm: Firm, drivers: list[dict], coming: list[dict], further: list[dict], linked: int,
         last: int | None, official: set[str] = frozenset()) -> dict:
    up, down = total(drivers, "up"), total(drivers, "down")
    drivers.sort(key=lambda d: (-max(d["up"][1], d["down"][1]), d["event_id"]))
    empty = not drivers and not linked
    for item in coming:
        item["score_if"] = score(up + item["up"][1], down + item["down"][1])
    coming.sort(key=lambda d: (-max(d["up"][1], d["down"][1]), d["event_id"]))
    value = None if empty else score(up, down)
    figures = total(drivers, "up", kinds=("measure",)) + total(drivers, "down", kinds=("measure",))
    known = sum(max(d["up"][1], d["down"][1]) for d in drivers if d["confidence"] == "medium")
    return {
        "ticker": firm.ticker, "name": firm.name, "sector": firm.sector, "score": value,
        "score_low": None if empty else score(total(drivers, "up", 0), total(drivers, "down", 2)),
        "score_high": None if empty else score(total(drivers, "up", 2), total(drivers, "down", 0)),
        "score_without_news": None if not linked else score(
            total(drivers, "up", kinds=("measure",)), total(drivers, "down", kinds=("measure",))),
        "change": None if last is None or value is None else value - last,
        "better_than_pct": None,
        "positive": None if empty else {
            "magnitude": round(magnitude(up)), "pct_sales": round(up, 4)},
        "negative": None if empty else {
            "magnitude": round(magnitude(down)), "pct_sales": round(down, 4)},
        "part_from_figures": round(figures / (up + down), 2) if up + down else None,
        "confidence": "insufficient" if empty else "medium" if known > (up + down) / 2 else "low",
        "made_of": made_of(drivers), "rests_on": sure_of(drivers, official),
        "drivers_total": len(drivers), "drivers": drivers[:MOST_DRIVERS],
        "could_come_next": coming[:MOST_NEXT] + further[:MOST_NEXT]}


def write(path: Path, body: dict) -> None:
    part = path.with_suffix(".part")
    part.write_text(json.dumps(body, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    part.replace(path)


def main() -> None:
    parser = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    parser.add_argument("command", choices=["build"])
    parser.add_argument("--data", type=Path, default=DATA)
    out = build(parser.parse_args().data)
    scores = sorted((c["score"], c["ticker"]) for c in out["cards"] if c["score"] is not None)
    print(json.dumps(out["coverage"]))
    print("lowest ", ", ".join(f"{t} {s}" for s, t in scores[:8]))
    print("highest", ", ".join(f"{t} {s}" for s, t in scores[-8:][::-1]))


if __name__ == "__main__":
    main()
