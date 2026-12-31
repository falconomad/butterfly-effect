"""What an editor used to do by hand, as fixed rules: noise, repeats, category, title, summary, links.

There is no model in it and nothing is learned from data. Each rule is a list of words, a count or a
date that a reader can check. The lists were written on one half of 356 edits that an AI had made,
and measured on the other half (study/news/rules_only.py). See docs/news.md.
"""

from __future__ import annotations

import csv
import re
from collections import Counter
from datetime import datetime
from functools import lru_cache
from pathlib import Path

from . import places
from .drafts_extract import NAMES
from .events_group import STORY_GAP, Core, Event, Grouper, Item, Story, core

MEASURES = Path(__file__).parents[2] / "data" / "event_measures.csv"


def _c(pattern: str) -> re.Pattern[str]:
    return re.compile(pattern, re.IGNORECASE)


# ------------------------------------------------------------------------------------- who edits

# An edit counts as made by an AI if the name of its author says so.
_AI = re.compile(r"\b(?:claude|anthropic|(?:chat)?gpt\w*|openai|gemini|copilot|llama|mistral|grok"
                 r"|deepseek|ai|llm|language model|bot|agent)\b", re.IGNORECASE)


def by_ai(author: str) -> bool:
    return bool(_AI.search(author))


def human_only(edits: dict[str, list[dict]]) -> dict[str, list[dict]]:
    """The edits without those of an AI. The file itself is not changed."""
    kept = {k: [e for e in many if not by_ai(e.get("author", ""))] for k, many in edits.items()}
    return {k: many for k, many in kept.items() if many}


# ----------------------------------------------------------------------------------------- noise

NOISE = [(name, _c(rule)) for name, rule in [
    ("a feast day or a ceremony",
     (r"\b(?:celebrat\w+|marks?|marking|observ\w+) (?:\w+ ){0,2}(?:Christmas|Easter|Eid|Diwali|Hanukkah"
      r"|New Year)\b|\bChristmas (?:mass|message|sermon|greetings?|wishes|homily|lights|dinner|tree"
      r"|market)s?\b|\bpray(?:s|er|ers)?\b|\bmidnight mass\b|\bpresents? (?:his |her |their )?"
      r"(?:letters? of )?credentials\b|\bcourtesy call\b|\bcondolences\b|\bnational day\b"
      r"|\bpays? tribute\b|\bcommemorat\w+")),
    ("a routine meeting",
     (r"\b(?:strengthen\w*|deepen\w*|enhanc\w+|expand\w*|boost\w*|bolster\w*|develop\w*)\b.{0,40}\b"
      r"(?:bilateral|ties|relations|cooperation|partnership)\b(?!.{0,40}\b(?:billion|sign\w*|treaty))"
      r"|\bdiscuss\w*\b.{0,40}\b(?:bilateral|ties|relations|cooperation)\b(?!.*\bnext steps\b)"
      r"|\b(?:opens?|open) (?:new )?avenues\b|\bnew heights\b|\bexchange views\b")),
    ("a quarrel of commentators",
     (r"\bfires? back at\b|\bclaps? back\b|\bfeud\b|\bspat\b|\brants?\b|\bformer aide\b|\bmocks?\b"
      r"|\bslams? .{0,30}(?:critic|host|pundit|influencer)\w*|\btweets?\b|\bpodcaster\b")),
    ("talk of a later campaign",
     (r"\b20(?:28|29|3\d) (?:US |U\.S\. )?(?:presidential|election|race|run|bid|primar\w+|nominat\w+)"
      r"|\bleans? towards? backing\b|\bfrontrunner\b|\bstraw poll\b|\bwhite house (?:bid|hopeful)")),
    ("a wish or a look back",
     (r"\breflects? on\b|\byear[- ]end(?:er)?\b|\b(?:seeks?|urges?|calls? for|demands?|wants?) "
      r"(?:lower|cuts? in|relief|reduction|rationali[sz]\w+|higher budget)\b.{0,60}\b(?:dut(?:y|ies)|tax"
      r"\w*|GST|levy)\b|\b(?:ahead of|before|pre-) ?(?:Union )?Budget\b(?=.{0,20}(?:20\d\d|$))"
      r"|\bwish ?list\b|, (?-i:[Bb]y [A-Z][a-z]+ [A-Z][a-z]+)$|\bFAQs?\b|\bthis on\b")),
    ("market prices of the day",
     (r"\b(?:stocks?|shares|equit(?:y|ies)|indexe?s|indices|bitcoin|crypto\w*|bourse|Sensex|Nifty|DAX"
      r"|FTSE|Wall Street|bond yields?|treasury yields?)\b.{0,60}\b(?:rise|rises|fall|falls|slip|slips"
      r"|gain|gains|near|pressure|trades?|higher|lower|mixed|ahead of|surge\w*|drop\w*|climb\w*|hold"
      r"|edge\w*|jump\w*|plunge\w*|tumble\w*|brace\w*)\b"
      r"|\bpressures? .{0,20}\bstocks\b|\bgold (?:price|rate)s?\b|\b(?:gold|silver|bullion)\b.{0,40}\b"
      r"(?:hover|steady|retreat|high|low|slip|gain)\w*|\bprecious metals\b|\bexchange rate today\b")),
    ("a notice of a company to investors",
     (r"\bprivate placement\b|^[^:]{3,60}\b(?:Corp|Inc|Ltd|PLC|N\.V)\.?: |\bannounces? (?:closing|pricing)\b"
      r"|\bquarterly results\b")),
    ("a local or private matter",
     (r"\bdata cent(?:re|er) (?:in|at)\b.{0,30}$|\bairport\b.{0,40}\b(?:fog|flight|bomb threat)\b"
      r"|\bmock\b.{0,20}\b(?:bomb|exercise|drill)\w*|\bbomb threat\b|\bon tarmac\b|\bGov\. [A-Z]"
      r"|\b(?:Hochul|Newsom|DeSantis|Abbott)\b|\b\d+ states\b.{0,40}\bminimum wage\b|\bson's death\b"
      r"|\bgun (?:cases?|laws?|control)\b|\bexecut\w+ (?:former|convicted|inmate|killer)\b"
      r"|\bfencing\b|\bchess\b|\bfuel tanker (?:fire|blast|explosion|crash)\b|\bstudy:|\bsurvey\b"
      r"|\bdies at \d+\b|\bdead at \d+\b|\bstripped of citizenship\b")),
]]
# An official page whose title says nothing about what was decided.
EMPTY_OFFICIAL = _c(
    r"^(?:joint )?(?:press )?statement (?:by|of|from) (?!.*\b(?:sanction|tariff|agreement|launch"
    r"|restrictive)\w*)|^(?:we|our|today we|let me|this council)\b|\bexplanation of vote\b"
    r"|\bUK statement\b|\bstatement at the (?:UN|OSCE|WTO|Security)\b|^remarks\b|^(?:speech|address)\b"
    r"|\bphone call\b|\breadout\b")


def noise(event: dict, titles: list[str], official: list[str]) -> str | None:
    """Why the event is not worth a place, or None. titles: its English headlines."""
    if official and all(EMPTY_OFFICIAL.search(t) for t in official) and len(titles) <= 2:
        return "an official page that does not say what was decided"
    if event["verification"] == "official":
        return None
    for name, rule in NOISE:
        hits = sum(bool(rule.search(t)) for t in titles)
        if titles and hits * 2 >= len(titles):
            return name
        if rule.search(event["title"]) and hits * 4 >= len(titles):
            return name
    return None


# -------------------------------------------------------------------------------------- category

_LEADER = (r"(?:prime minister|PM|vice[- ]president|president|premier|chancellor|press secretary"
           r"|foreign minister|finance minister|defen[cs]e minister)")
_FUEL = r"(?:LNG|gas|oil|crude|lithium|copper|uranium|rare[- ]earths?|refinery|minerals?)"
# These look at the whole headline and come before the first match of event_rules.CATEGORIES.
REFINE: list[tuple[str, re.Pattern[str]]] = [(name, _c(rule)) for name, rule in [
    ("macro_data",
     (r"\b(?:unemployment|jobless) rate\b|\bwage (?:tracker|growth)\b|\binflation (?:gauge|measure)\b"
      r"|\b(?:annual |consumer |wholesale |core |food )?inflation\b.{0,40}\b(?:rose|rises?|falls?|fell"
      r"|eas(?:es|ed)|slow\w*|accelerat\w*|jump\w*|hits?|at) .{0,12}\d")),
    ("politics",
     (rf"\b(?:names?|named|nominat\w+|picks?|selects?|selected|appoints?|chosen)\b.{{0,60}}\b{_LEADER}\b"
      rf"|\b{_LEADER} (?:designate|nominee|candidate)\b"
      r"|\b(?:testify|testimony|summon\w*|subpoena\w*)\b.{0,40}\b(?:Congress|Senate|House|parliament)\b"
      r"|\b(?:Congress|Senate|House|parliament)\b.{0,40}\b(?:testify|summon\w*|subpoena\w*)\b"
      r"|\bsummon\w*\b.{0,40}\btestify\b|\bcall\w* .{0,30}\bto testify\b"
      r"|\b(?:Al Jazeera|broadcaster|newspaper|journalists?|TV channel|press freedom)\b.{0,60}\b(?:shut\w*"
      r"|clos\w*|office|licen[cs]e|permits?|ban\w*|arrest\w*|jail\w*|expel\w*)\b"
      r"|\b(?:shut\w*|clos\w*|revok\w*|suspend\w*|arrest\w*|jail\w*)\b.{0,40}\b(?:Al Jazeera|broadcaster"
      r"|newspaper|journalists?)\b|\b(?:Senate|House|Congress|parliament)\b.{0,40}\bdefen[cs]e "
      r"(?:policy |spending |authori[sz]ation )?bill\b|\bdefen[cs]e bill\b|\bLok Sabha\b|\bRajya Sabha\b"
      r"|\bwinter session\b|\b(?:Democrats|Republicans)'? .{0,20}\bagenda\b|\bsabotag\w+ .{0,20}"
      r"government\b")),
    ("trade_agreement",
     (r"^(?!.*\b(?:threat\w*|unless|if no|without|offers?|proposes?)\b).*(?:\b(?:trade|tariff) (?:deal|pact|agreement"
      r"|framework|accord|truce)\b|\bfree[- ]trade\b|\bFTA\b|\bCEPA\b"
      r"|\bagree\w* .{0,40}\btariffs?\b|\b(?:cut|scrap|slash|zero|remove|eliminate)\w* .{0,30}\btariffs?"
      r"\b.{0,60}\b(?:deal|pact|agreement|talks))")),
    ("export_control",
     (r"\bchips?\b.{0,40}\b(?:smuggl\w*|found in|export\w*|curbs?|bans?|bill)\b"
      r"|\bsmuggl\w*\b.{0,30}\bchips?\b|\bexport (?:controls?|bans?|curbs?)\b")),
    ("corporate",
     (rf"\b(?:companies|retailers|refiners|explorers|producers)\b.{{0,40}}\b(?:debt|capex|profits?|losses)\b"
      rf"|\b(?:stake|slice|\d+-year|sales and purchase|first (?:\w+ )?cargo|FID|capex|funding|inaugurat\w+"
      rf"|consortium)\b.{{0,60}}\b{_FUEL}\b"
      rf"|\b{_FUEL}\b.{{0,60}}\b(?:stake|\d+-year deal|three-year deal|sales and purchase|FID|funding"
      rf"|capex|(?:magnet|battery) plant)\b"
      r"|\bjoins? [A-Z]\w+ in\b.{0,30}\bdeal\b|\bsigns? \$[\d.]+ ?(?:billion|bn)\b.{0,40}\bdeal\b")),
    ("central_bank",
     (r"\b(?:Bank of (?:Canada|England|Japan|Korea|Israel|Mexico)|central bank|Fed|ECB|RBI|BOJ)\b.{0,80}"
      r"\b(?:rates?|hikes?|interest-rate)\b")),
    ("resource_disruption",
     (r"\b(?:oil|crude|Brent|petrol|gas(?:oline)?) (?:prices?|futures|benchmarks?)\b"
      r"|\boil (?:settles?|holds?|rises?|falls?|jumps?|climbs?|slips?|gains?|dips?|soars?|edges?)\b"
      r"|\bcrude (?:oil )?(?:soars?|dips?|rises?|falls?|jumps?|slips?)\b")),
    ("diplomacy",
     (r"\b(?:serious|cease-?fire|peace|truce|nuclear|direct|indirect) (?:talks|negotiations)\b"
      r"|\bmilitary aid\b|\bterritorial claims?\b|\bvisa bans?\b|\bSecurity Council (?:adopts?|votes?)\b"
      r"|\bmilitary exercises?\b.{0,30}\bbars?\b|\bbars?\b.{0,40}\bmilitary exercises?\b"
      r"|\bdowngrad\w+ .{0,20}(?:ties|relations)\b|\brecalls? .{0,15}ambassador\b")),
    ("conflict",
     (r"\bfighter jet\b.{0,40}\b(?:crash\w*|downed|shot down)\b|\bcar bomb\b"
      r"|\b(?:gunmen|militants?)\b.{0,30}\bkill\w*\b"
      r"|\bthreaten\w* to (?:halt|paraly[sz]e|stop|close|hit|strike|attack|target)\b")),
    ("regulation",
     (r"\bmacroprudential\b|\bcapital (?:buffers?|requirements?|rules?)\b|\bproposes? rules?\b"
      r"|\banti-drone zones?\b|\bstate aid\b")),
    ("economic_policy",
     r"\bfund (?:disburses|pays|allocates)\b|\bdisburses?\b|\bminimum wage\b|\bsubsid(?:y|ies)\b"),
]]
# The same for headlines in other languages, from their shared concepts: all of the first set, none
# of the second.
REFINE_FOREIGN: list[tuple[str, set[str], set[str]]] = [
    ("trade_agreement", {"trade_deal"}, {"attack", "ceasefire"}),
    ("trade_agreement", {"tariff", "agreement"}, {"attack"}),
    ("diplomacy", {"peace_talks", "ceasefire"}, {"attack", "missile", "drone"})]
MARKET_OIL = _c(  # oil prices in any language
    r"\bbrent\b.*(?:\d|oil|crude|barrel)|\bWTI\b|per barrel|\b(?:oil|crude(?: oil)?) (?:prices?|futures|settles?|holds?|rises?|falls?"
    r"|jumps?|climbs?|slips?|gains?|dips?|soars?|edges?|steadies|rebounds?|extends?)\b"
    r"|precios? del (?:petróleo|crudo)|petróleo de Texas|\bpetróleo (?:sube|baja|cae)|preços? do petróleo"
    r"|prix du (?:pétrole|baril)|prezz[oi] del petrolio|ölpreis|olieprijs|petrol fiyat|harga minyak"
    r"|cen[ay] ropy|cena nafte|prețul petrolului|naft[ae] brent|нефть (?:brent|марки|дорожа|дешеве)"
    r"|цен\w* на нефть|ціни на нафту|нафта brent|τιμ\w+ (?:του )?πετρελαίου|πετρέλαιο:"
    r"|أسعار النفط|النفط (?:يستقر|يرتفع|ينخفض|يتراجع|يصعد)|油价|油價|原油|유가|कच्चे तेल|giá dầu")


def story_category(item: Item) -> str:
    """The category of one headline, with the rules above first."""
    if item.official:
        if re.search(r"\bmacroprudential\b|\bcapital (?:buffer|requirement)", item.title, re.IGNORECASE):
            return "regulation"
        if re.search(r"\bwage tracker\b|\bunemployment rate\b", item.title, re.IGNORECASE):
            return "macro_data"
        if re.search(r"\bfund disburses\b", item.title, re.IGNORECASE):
            return "economic_policy"
        return item.category
    if item.language == "en":
        return next((name for name, rule in REFINE if rule.search(item.title)), item.category)
    if MARKET_OIL.search(item.title):
        return "resource_disruption"
    return next((name for name, need, none in REFINE_FOREIGN
                 if need <= item.concepts and not none & item.concepts), item.category)


def category(stories: list[Story], chosen: Item) -> str:
    """The category with most headlines. Official documents and English ones weigh more."""
    votes: Counter = Counter()
    for story in stories:
        first = story.first
        weight = 3.0 if first.official else 1.0 if first.language == "en" else 0.7
        votes[story_category(first)] += weight * (0.5 if first.commentary else 1.0)
    own = story_category(chosen)
    return max(votes, key=lambda c: (votes[c] + 0.2 * (c == own), c))


# ------------------------------------------------------------------------------ one matter, one event

BANKS = [(name, _c(rule)) for name, rule in [
    ("ECB", (r"\b(?:ECB|BCE|EZB|ЕЦБ|ΕΚΤ|EBC|AMB|European Central Bank|Evropska centralna banka)\b"
            r"|Европейск\w+ центральн|欧洲央行|歐洲央行|欧州中央銀行|유럽중앙은행|المركزي الأوروبي")),
    ("Fed", r"\b(?:Fed|FED|Federal Reserve|ФРС|FOMC)\b|美联储|聯準會|美聯儲|연준|الفيدرالي|फेड"),
    ("BOJ", (r"\b(?:BOJ|BoJ|Bank of Japan|Банк Японии|Banco de Japón|Banque du Japon)\b|日銀|日本央行"
            r"|일본은행|بنك اليابان")),
    ("BOE", r"\b(?:BoE|Bank of England|Банк Англии|Banco de Inglaterra)\b|英国央行|英國央行|영란은행"),
    ("RBI", r"\b(?:RBI|Reserve Bank of India)\b|आरबीआई"),
    ("PBOC", r"\bPBO?C\b|中国人民银行|中国央行"), ("BOK", r"\b(?:BOK|Bank of Korea)\b|한국은행|한은"),
    ("BOC", r"\bBank of Canada\b"), ("RBA", r"\bRBA\b|\bReserve Bank of Australia\b")]]
HORMUZ = _c(r"Hormuz|Ormuz|Hürmüz|Hormus|Ормуз|Хормуз|Ορμούζ|هرمز|霍尔木兹|荷姆茲|霍爾木茲|ホルムズ|호르무즈"
            r"|होर्मुज|ஹார்முஸ்|হরমুজ|הורמוז")
CHIPS = _c(r"\bchips?\b|semiconductor|semiconduct|\bçip|чип|τσιπ|芯片|晶片|半导体|半導體|반도체|칩|رقائق|半導体")
GOODS = [(name, _c(rule)) for name, rule in [  # goods in the headlines of one tariff
    ("coal", r"\bcoal\b|anthracit|антрацит|ανθρακίτ|antracy?i?t|antrasit|въглища|węgiel|уголь|kohle|carbón"),
    ("steel", r"\bsteel\b|alumin|сталь|stahl|\bacero\b|\bacier\b|钢|철강"),
    ("copper", r"\bcopper\b|\bcobre\b|\bkupfer\b|медь"), ("quartz", r"\bquartz\b"),
    ("lumber", r"\blumber\b|\btimber\b|\bfurniture\b"), ("trucks", r"\btrucks?\b"),
    ("batteries", r"\bbatter(?:y|ies)\b"), ("dairy", r"\bdairy\b|laitier|lácteo"),
    ("wine", r"\bwines?\b|\bspirits\b|\bwhisk")]]
HEAD = _c(r"\b(?:appoint\w*|nam(?:es?|ed)|picks?|succe\w+|next|new)\b.{0,60}\b(?:president|governor|chair\w*|head)\b"
          r"|\b(?:president|governor|chair\w*)\b.{0,40}\b(?:appoint\w*|named|successor)\b")
FORCE = {"conflict", "shipping", "infrastructure_attack"}
WAR_FROM = 6            # a pair of countries with this many separate war events of four stories or
                        # more: a long war with many matters, so the pair alone joins nothing
HALF = 0.5


def _story_matters(story: Story) -> set[str]:
    item, has = story.first, story.first.concepts
    found = set()
    if "rate" in has:
        found |= {f"rates of the {name}" for name, rule in BANKS if rule.search(item.title)}
    elif "central_bank" in has and HEAD.search(item.title):
        found |= {f"the head of the {name}" for name, rule in BANKS if rule.search(item.title)}
    if MARKET_OIL.search(item.title):
        found.add("oil prices")
    if HORMUZ.search(item.title):
        found.add("Hormuz")
    if CHIPS.search(item.title) and "CN" in _named(item):
        found.add("chips for China")
    if "tariff" in has:
        found |= {f"tariff on {name}" for name, rule in GOODS if rule.search(item.title)}
    return found


def _named(item: Item) -> list[str]:
    return item.countries or item.lead_countries[:3]


# An event has one matter, the first of these that fits, so that two matters are never joined by an
# event that touches both.
ORDER = ("tariff on", "chips", "trade", "the head", "rates", "oil", "truce", "Hormuz", "force")


def matter(event: Event, shape: Core) -> str | None:
    """The matter that an event is about: a name that at least half of its stories carry, or one that
    follows from its topic and its two countries."""
    count: Counter = Counter()
    for story in event.stories:
        count.update(_story_matters(story))
    found = {name for name, n in count.items() if n >= HALF * len(event.stories)}
    two = shape.countries if len(shape.countries) == 2 else frozenset()
    if "truce" in shape.topics:
        found |= {f"truce in {c}" for c in shape.countries & {"UA", "PS", "LB", "SD", "YE"}}
    if two and (shape.topics & {"trade deal", "trade truce"} or (
            "tariffs" in shape.topics and shape.ideas & {"agreement", "trade_deal"})):
        found.add(f"trade between {' and '.join(sorted(two))}")
    force = Counter(story_category(s.first) for s in event.stories).most_common(1)[0][0] in FORCE
    if not force:
        found.discard("Hormuz")
    if two and force and shape.ideas & {"army", "missile", "drone", "attack", "war"}:
        found.add(f"force between {' and '.join(sorted(two))}")
    if "trade truce" in shape.topics and {"CN", "US"} <= shape.countries:
        found.add("trade between CN and US")
    return min(found, key=lambda n: (next(i for i, p in enumerate(ORDER) if n.startswith(p)), n),
               default=None)


def same_matter(grouper: Grouper, small: int = 2) -> list[tuple[str, str]]:
    """Pairs (id, id that stays) of events that are one matter by the rules above.

    They must also follow each other within the time of STORY_GAP. The older id stays. Nothing is
    written to the grouping: build applies the pairs like the merges of an editor, so a better rule
    can take them back.
    """
    rows = [e for e in grouper.events.values()
            if len(e.stories) >= small or e.stories[0].first.official]
    cores = {e.id: core(e) for e in rows}
    homes: dict[str, list[str]] = {}
    for event in sorted(rows, key=lambda e: (cores[e.id].start, e.id)):
        if name := matter(event, cores[event.id]):
            homes.setdefault(name, []).append(event.id)
    links: dict[str, str] = {}

    def final(key: str) -> str:
        while key in links:
            key = links[key]
        return key

    for name, ids in sorted(homes.items()):
        if name.startswith("force") and sum(
                len(grouper.events[i].stories) >= 4 for i in ids) >= WAR_FROM:
            continue
        kept: list[str] = []
        for key in ids:
            mine = cores[key]
            for other in kept:
                a, b = final(key), final(other)
                gap = max(mine.start, cores[other].start) - min(mine.end, cores[other].end)
                if gap > STORY_GAP or frozenset((a, b)) in grouper.apart:
                    continue
                if a != b:
                    old, keep = sorted((a, b), key=lambda k: (cores[k].start, k), reverse=True)
                    links[old] = keep
                break
            kept.append(key)
    return [(old, final(old)) for old in sorted(links)]


# ----------------------------------------------------------------------------------------- title

_PREFIX = re.compile(
    r"^(?:(?:Video|Watch|Live|LIVE|Breaking(?: News)?|BREAKING|URGENT|Urgent|Update|UPDATE|World|News|Just In"
    r"|JUST IN|Exclusive|EXCLUSIVE|International Business|Business|Politics|Economy|Report|[a-z]+)"
    r"\s?(?:[:|!]|\.(?=\s))\s*)+")
_SUFFIX = re.compile(
    r"\s*\((?:PHOTOS?|VIDEOS?|WATCH|UPDATED?|[\w-]+\.(?:am|com|net|org|ru|ua|az|ge))\)$"
    r"|\s+[-\u2013\u2014|]{1,2}\s+(?:[A-Z][\w.&']*|&|of|the|and)(?:\s(?:[A-Z][\w.&']*|&|of|the|and)){0,3}$"
    r"|\s+[-\u2013\u2014|]{1,2}\s+[^\u2013\u2014|]*\b(?:News|Newspaper|Times|Post|Daily|Herald|Magazine|Journal"
    r"|Gazette|Review|TV|Radio|Online)\b.*$"
    r"|\s+[-\u2013\u2014|]{1,2}\s+\S+\.(?:com|in|net|org|tv|co\.\w\w)\b.*$|\s*\|.*$")
_KEEP_TAIL = re.compile(r"[-\u2013\u2014|]\s+(?:\w+ ){0,3}(?:says?|reports?|sources?|minister|police)\b",
                        re.IGNORECASE)
WEAK = [(points, _c(rule)) for points, rule in [
    (0.30, r"\b(?:we|our|I)\b"),
    (0.30, r"^(?:statement|remarks|joint statement|press release|trade, tariffs)\b"),
    (0.20, r"\b(?:likely|expected|set to|poised|could|may|might|hopes?|ahead of|looms?|what|why|how)\b"),
    (0.20, (r"\b(?:stocks?|shares|investors|traders|bitcoin|gold|futures|analysts?|economists?|poll|survey"
           r"|markets?)\b")),
    (0.10, r"\b(?:reacts?|slams?|blasts?|praises?|hails?|urges?|fears?|concerns?|reflects?|calls? for|deluded|melts? down|meltdown|outrage|stunning)\b"),
    (0.10, r"^[^:]{3,45}: .*: |\bpm\b.*\bam\b|[\"'\u2018\u201c].{12,}[\"'\u2019\u201d]"),
    (0.08, r"^.{2,40}: "), (0.10, r"!|\.\.\."), (0.10, r"\b(?:this|these|here|you|your|his|her)\b"),
]]
FACT = _c(  # verbs of something that has happened
    r"\b(?:signs?|signed|agrees?|agreed|imposes?|imposed|raises?|raised|cuts?|passes|passed|approves?"
    r"|approved|hits?|strikes?|struck|kills?|killed|attacks?|attacked|sanctions|sanctioned|bans?|banned"
    r"|extends?|extended|resigns?|resigned|launches|launched|holds|rises?|rose|falls?|fell|hikes?|hiked"
    r"|seizes?|seized|suspends?|suspended|blocks?|blocked|orders?|announces?|declares?|wins?|won|halts?"
    r"|begins?|ends?|closes?|shuts?|reopens?|names?|appoints?|rejects?|withdraws?|intercepts?|downs?)\b")


def tidy(title: str) -> str:
    """A headline without the name of the site, without words like "Video." and without shouting."""
    text = _PREFIX.sub("", title.strip())
    while not _KEEP_TAIL.search(text[-60:]) and (cut := _SUFFIX.sub("", text)) != text and len(cut) >= 25:
        text = cut
    text = re.sub(r"\s*\u2014\s*", " - ", text.strip(" -|\u2013\u2014"))
    return text[:1].upper() + text[1:] if text else title


def title_points(item: Item, kind: str, lead: list[str]) -> float:
    """What is added to the likeness of a headline: plain news of the right subject scores higher."""
    text = item.title
    score = -sum(points for points, rule in WEAK if rule.search(text))
    score += 0.08 * bool(FACT.search(text))
    score -= 0.12 * (story_category(item) != kind)
    if lead and not set(lead[:2]) & set(places.in_title(text)):
        score -= 0.10
    return score


# What a headline would say, by the concepts that most stories share. The first match counts.
PHRASES: list[tuple[set[str], str]] = [
    ({"attack", "ship"}, "Attack on ships reported"),
    ({"strait", "ship"}, "Shipping in a strait affected"), ({"blockade"}, "Blockade reported"),
    ({"attack", "refinery"}, "Attack on a refinery reported"),
    ({"attack", "energy"}, "Attack on energy sites reported"),
    ({"attack", "oil"}, "Attack on oil sites reported"),
    ({"missile", "drone"}, "Missile and drone attacks reported"),
    ({"missile"}, "Missiles reported"), ({"drone"}, "Drones reported"),
    ({"trade", "ceasefire"}, "Trade truce reported"), ({"ceasefire"}, "News on a ceasefire"),
    ({"trade_deal"}, "News on a trade deal"), ({"export", "ban"}, "Export limits reported"),
    ({"tariff"}, "News on tariffs"), ({"sanction"}, "News on sanctions"),
    ({"central_bank", "rate"}, "News on interest rates"), ({"inflation"}, "Inflation figures reported"),
    ({"gdp"}, "Growth figures reported"), ({"budget"}, "News on a state budget"),
    ({"resign"}, "Resignation reported"), ({"coup"}, "Coup reported"), ({"protest"}, "Protests reported"),
    ({"election"}, "News on an election"), ({"earthquake"}, "Earthquake reported"),
    ({"flood"}, "Floods reported"), ({"epidemic"}, "Outbreak of a disease reported"),
    ({"blast"}, "Explosion reported"), ({"nuclear"}, "News on nuclear matters"),
    ({"peace_talks"}, "Talks reported"), ({"attack"}, "Attack reported"),
    ({"army"}, "Military news"), ({"war"}, "News of a war")]
KIND = {  # category: (plain name for a summary, name for a title)
    "conflict": ("an armed conflict or a threat of force", "Conflict news"),
    "infrastructure_attack": ("an attack on energy or other key sites", "Attack on key sites reported"),
    "shipping": ("ships and sea routes", "Shipping news"),
    "resource_disruption": ("the supply or price of energy or raw materials", "News on raw materials"),
    "sanctions": ("sanctions", "News on sanctions"), "tariff": ("tariffs", "News on tariffs"),
    "export_control": ("limits on exports", "News on export limits"),
    "trade_agreement": ("a trade agreement or trade talks", "News on a trade deal"),
    "central_bank": ("a central bank", "News on interest rates"),
    "economic_policy": ("economic policy", "News on economic policy"),
    "macro_data": ("economic figures", "Economic figures reported"),
    "politics": ("government and politics", "Political news"), "election": ("an election", "News on an election"),
    "diplomacy": ("relations between countries", "Diplomatic news"),
    "regulation": ("laws and rules", "News on laws and rules"),
    "technology": ("technology companies, their rules or their security", "Technology news"),
    "disaster": ("a disaster or an outbreak", "Disaster reported"),
    "corporate": ("a company", "Company news")}


# The first name of each country in drafts_extract, where that is not the everyday one, and the rest.
_COUNTRY = {code: name for name, code in reversed(NAMES.items())} | {
    "US": "United States", "EU": "European Union", "PS": "Palestinian territories", "XK": "Kosovo",
    "GL": "Greenland", "EH": "Western Sahara", "CN": "China", "KR": "South Korea", "RU": "Russia",
    "CD": "DR Congo", "CG": "Republic of the Congo", "CZ": "Czechia"}


def country_name(code: str) -> str:
    name = _COUNTRY.get(code, code)
    return name if name != name.lower() else re.sub(
        r"\b(?!(?:and|of|the|d)\b)[^\W\d_]", lambda m: m[0].upper(), name)


CUSTOMS = {"tariff", "sanctions", "trade_agreement"}


def with_union(stories: list[Story], kind: str, countries: list[str]) -> list[str]:
    """In other languages "Brussels" is read as Belgium. Tariffs, trade deals and most sanctions are
    decided by the Union, so there it stands for the EU, unless an English headline names Belgium."""
    if kind not in CUSTOMS or "BE" not in countries or any(
            s.first.language == "en" and "BE" in s.first.countries for s in stories):
        return countries
    return list(dict.fromkeys("EU" if c == "BE" else c for c in countries))


def plain_title(stories: list[Story], kind: str, countries: list[str]) -> str:
    """A title from the data alone, for an event without an English headline."""
    ideas: Counter = Counter()
    for story in stories:
        ideas.update(story.first.concepts)
    has = {c for c, n in ideas.items() if n >= HALF * len(stories)}
    words = ("Oil prices move" if kind == "resource_disruption" and sum(
        bool(MARKET_OIL.search(s.first.title)) for s in stories) >= HALF * len(stories)
        else next((text for need, text in PHRASES if need <= has), KIND[kind][1]))
    where = ", ".join(country_name(c) for c in countries[:3])
    return f"{words}: {where}" if where else words


# --------------------------------------------------------------------------------------- summary


def _day(moment: datetime) -> str:
    return f"{moment.day} {moment:%B %Y}"


def _list(names: list[str]) -> str:
    return names[0] if len(names) == 1 else f"{', '.join(names[:-1])} and {names[-1]}"


def summary(items: list[Item], kind: str, countries: list[str], voices: int, *, own_title: bool,
            latest: dict | None = None) -> str:
    """Facts from the data only: what kind of news, where, since when, and who reports it."""
    first, last = items[0], max(i.published for i in items)
    where = f" Countries named most: {_list([country_name(c) for c in countries[:3]])}." if countries else ""
    parts = [f"News about {KIND[kind][0]}.{where}"]
    day = _day(first.published)
    same = _day(last) == day
    parts.append(f"{'Reported' if same else 'First report'} on {day} ({first.publisher})"
                 + ("." if same else f", latest on {_day(last)}."))
    official = list(dict.fromkeys(i.publisher for i in items if i.official))
    press = [i for i in items if not i.official]
    if press:
        many = {0: "Only sites that reprint others carry it", 1: "One independent publisher reports it"}.get(
            voices, f"{voices} independent publishers report it")
        tongues = len({i.language for i in press})
        parts.append(f"{many}, in {tongues} language{'s' if tongues > 1 else ''}.")
    parts.append(f"Official source: {_list(official[:2])}." if official else "No official document yet.")
    if latest:
        parts.append(f"Latest headline: \"{tidy(latest['title'])}\" "
                     f"({latest['sources'][0]['publisher']}).")
    if own_title:
        parts.append("No English headline was found, so the title was put together from the data.")
    return " ".join(parts)


# ------------------------------------------------------------------------- link to a known measure


@lru_cache(maxsize=4)
def measures(path: Path = MEASURES) -> tuple[tuple, ...]:
    """The rows of data/event_measures.csv as (impact_id, word groups, countries, words that forbid)."""
    def words(text: str) -> re.Pattern[str]:
        each = [re.escape(w.strip()).replace(r"\*", r"\w*").replace(r"\?", r"\w").replace(r"\ ", " ")
                for w in text.split("|")]
        return re.compile(rf"(?<!\w)(?:{'|'.join(each)})(?!\w)", re.IGNORECASE)

    with path.open(encoding="utf-8", newline="") as file:
        return tuple((row["impact_id"], tuple(words(part) for part in row["words"].split(" + ")),
                      frozenset(filter(None, row["countries"].split("|"))),
                      words(row["not_words"]) if row["not_words"] else None)
                     for row in csv.DictReader(file))


def impact_id(stories: list[Story], title: str = "", path: Path = MEASURES) -> str | None:
    """The known measure that the event is about, or None.

    At least half of the headlines must name it, or the title of the event and a fifth of them.
    Every group of words must be in the headline and every listed country in the event. English
    headlines decide if there are any.
    """
    pool = [s.first for s in stories if s.first.language == "en"] or [s.first for s in stories]
    named = {c for item in pool for c in _named(item)}

    def found(text: str) -> set[str]:
        return {key for key, groups, need, bad in measures(path) if need <= named
                and not (bad and bad.search(text)) and all(g.search(text) for g in groups)}

    count = Counter(key for item in pool for key in found(item.title))
    best = max(count, key=lambda k: (count[k], k), default=None)
    enough = 5 if best in found(title) else 2
    return best if best and count[best] * enough >= len(pool) else None
