"""Group documents into stories and events, by fixed and explainable rules. See docs/news.md.

Item: one document. Story: one text, however many sites print it. Event: what happened, over days.
Every step is deterministic: the same documents in the same order give the same events.
"""

from __future__ import annotations

import hashlib
import math
import re
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from functools import lru_cache

import numpy as np

from . import event_rules as rules
from . import places

# Limits of the rules. They were set on the development half of study/news and then fixed.
SAME_TEXT = 3            # shared entries of the text sketch that show one text on two sites
SAME_TEXT_TITLE = 0.30   # and the headlines must be this similar as well
COMMON_MARK = 8          # a mark on more texts than this is part of a site's page, not of a text
SAME_STORY = 0.80        # headline similarity that makes two headlines one story
JOIN = 0.40              # similarity to an event that is enough to join it
JOIN_FOREIGN = 0.52      # the same across languages, where only concepts, countries and names count
PER_DAY = 0.03           # added to the limit for each day since the event's last document
WINDOW = timedelta(days=4)       # an event without news for longer takes no new document
MERGE = 0.38             # similarity at which two events are found to be one
STORY_GAP = timedelta(days=4)    # a story that was quiet for longer is not picked up again
STORY_ALIKE = 0.18       # two parts of a long story need only this much likeness of words, because
                         # their core is equal
STORY_SHARED = 0.65      # and in two languages this much likeness of countries, concepts and names
STORY_ONE = 0.38         # words, where a second country should be part of the core but is missing
SPLIT_FROM = 12          # an event with fewer stories than this is never split
SPLIT_PART = 5           # and a part needs this many stories, and a tenth of the event
TURN_VOICES = 10         # so many publishers must say within a day that an attack happened
TURN_QUIET = timedelta(days=5)   # and nobody said so between the two countries in the days before
TURN_LEAP = 3            # the first day brings so many times the stories of all those days together
TURN_BEFORE = 5          # an event with fewer stories from before the attack is left as it is
TURN_FEW = 0.2           # and at most this part of its earlier headlines may tell of an attack
LONG_AGO = datetime.min.replace(tzinfo=UTC)
WEIGHT = {"t": 1.0, "c": 0.8, "k": 0.6, "n": 0.7}  # words, countries, concepts, names

_STOP = (
    "a an the of in on at to for from by with and or as is are was were be been has have had it its "
    "his her their he she they we you i this that these those after before amid over under into out "
    "up down off about against between during than then new news says said say tells told report "
    "reports reported latest update updates more most not no will would can could may might s t us "
    "what why how who when where which while but if all also just still first two one three year "
    "years day days week month today monday tuesday wednesday thursday friday saturday sunday "
    "january february march april june july august september october november december "
    "official officials people world state states president minister government")
STOP = set(_STOP.split())
SYNONYM = {"truce": "ceasefir", "cease": "ceasefir", "fire": "fire", "strike": "attack",
           "hit": "attack", "struck": "attack", "airstrike": "attack", "shell": "attack",
           "bomb": "attack", "raid": "attack", "barrage": "attack", "bombard": "attack",
           "kill": "dead", "die": "dead", "death": "dead", "toll": "dead", "dead": "dead",
           "quake": "earthquak", "pact": "deal", "agreement": "deal", "accord": "deal",
           "vote": "elect", "poll": "elect", "down": "shot", "shoot": "shot", "shot": "shot",
           "hike": "rais", "lift": "rais", "increas": "rais", "climb": "rais", "surpass": "top",
           "pass": "top", "exceed": "top", "blast": "explos", "explod": "explos",
           "levi": "tariff", "duti": "tariff", "curb": "restrict", "limit": "restrict",
           "control": "restrict", "crude": "oil", "vessel": "ship", "tanker": "ship"}
_WORD = re.compile(r"\d[\d,.]*\d|\d|[^\W\d_]+(?:'[^\W\d_]+)?")
_CJK = re.compile(r"[\u0e00-\u0e7f\u3040-\u30ff\u3400-\u9fff\uac00-\ud7af]+")


@dataclass
class Item:
    source: str
    key: str
    url: str
    title: str
    language: str
    published: datetime
    seen: datetime
    received: str
    day_only: bool               # the source states a day without a time
    publisher: str
    voice: str                   # owner of the site; one owner is one voice
    category: str
    official: bool
    commentary: bool = False
    countries: list[str] = field(default_factory=list)
    lead_countries: list[str] = field(default_factory=list)
    people: list[str] = field(default_factory=list)
    organisations: list[str] = field(default_factory=list)
    names: list[str] = field(default_factory=list)
    concepts: set[str] = field(default_factory=set)
    copies: list[str] = field(default_factory=list)
    sketch: set[int] = field(default_factory=set)
    place: str | None = None
    actors: list[str] = field(default_factory=list)
    cameo: list[str] = field(default_factory=list)
    composed: bool = False       # a title that several separate acts share
    size: int = 0
    stage: str = ""
    description: str = ""

    @property
    def id(self) -> tuple[str, str]:
        return self.source, self.key

    @property
    def order(self) -> tuple:
        return self.seen, self.source, self.key


@dataclass
class Story:
    items: list[Item]
    event_id: str = ""
    tokens: Counter = field(default_factory=Counter)
    vector: dict[str, float] = field(default_factory=dict)

    @property
    def first(self) -> Item:
        return self.items[0]

    @property
    def voices(self) -> set[str]:
        own = {i.voice for i in self.items}
        return own | {rules.publisher_group(d) for i in self.items for d in i.copies}


@dataclass
class Event:
    id: str
    stories: list[Story] = field(default_factory=list)
    last: datetime = LONG_AGO        # when its newest document was seen

    @property
    def items(self) -> list[Item]:
        return [i for story in self.stories for i in story.items]


def stem(word: str) -> str:
    word = word.removesuffix("'s").replace("'", "")
    for end, keep in (("ies", "i"), ("sses", "ss"), ("ing", ""), ("ed", ""), ("es", ""), ("s", ""),
                      ("e", "")):
        if word.endswith(end) and len(word) - len(end) >= 3 and not word.endswith("ss"):
            word = word[: -len(end)] + keep
            break
    return SYNONYM.get(word, SYNONYM.get(word + "e", word))


@lru_cache(maxsize=100_000)
def words(title: str, language: str) -> tuple[str, ...]:
    """Content words of a headline, without country names. Chinese and the like: letter pairs."""
    if language == "en":
        title = places.without(title)
    found = []
    for run in _CJK.findall(title):
        found += [run[i:i + 2] for i in range(max(1, len(run) - 1))]
    for word in _WORD.findall(_CJK.sub(" ", title).lower()):
        if word[0].isdigit():
            number = word.replace(",", "").strip(".")
            if len(number) > 1:
                found.append("#" + number)
        elif len(word) > 1 and word not in STOP:
            found.append(stem(word) if language == "en" else word[:7])
    return tuple(found)


def tokens(item: Item) -> Counter:
    """What a headline is compared by: its words, countries, shared concepts and names."""
    bag = Counter(f"t:{item.language}:{w}" for w in set(words(item.title, item.language)))
    bag.update(f"c:{c}" for c in (item.countries or item.lead_countries[:3]))
    bag.update(f"k:{c}" for c in item.concepts)
    bag.update({f"n:{n.lower().split()[-1]}" for n in item.people[:4] if len(n.split()[-1]) > 3})
    return bag


class Weights:
    """How rare each token is among the stories of the window. Rare tokens count more."""

    def __init__(self, bags: list[Counter]) -> None:
        self.n = max(1, len(bags))
        self.df = Counter(token for bag in bags for token in bag)

    def vector(self, bag: Counter) -> dict[str, float]:
        raw = {t: WEIGHT[t[0]] * math.log(1 + self.n / (1 + self.df[t])) for t in bag}
        size = math.sqrt(sum(v * v for v in raw.values())) or 1.0
        return {t: v / size for t, v in raw.items()}


def shared(vector: dict[str, float]) -> dict[str, float]:
    """The part of a vector that means the same in every language."""
    part = {t: v for t, v in vector.items() if t[0] != "t"}
    size = math.sqrt(sum(v * v for v in part.values())) or 1.0
    return {t: v / size for t, v in part.items()}


def dot(a: dict[str, float], b: dict[str, float]) -> float:
    if len(b) < len(a):
        a, b = b, a
    return sum(v * b[t] for t, v in a.items() if t in b)


# The topic of a headline, from its concepts, so it is the same in every language. A story has every
# topic whose concepts it holds: all of the first set, one of the second, none of the third.
_HIT = {"attack", "blast", "missile", "drone"}
TOPICS: list[tuple[str, set[str], set[str], set[str]]] = [
    ("trade truce", {"ceasefire"}, {"trade", "tariff", "trade_deal"}, set()),
    ("truce", {"ceasefire"}, set(), {"trade", "tariff", "trade_deal"}),
    ("attacks on ships", {"ship"}, _HIT, {"army"}),
    ("strait", {"strait"}, set(), set()),
    ("explosion", {"blast"}, set(), {"ship", "missile", "drone"}),
    ("blockade", {"blockade"}, set(), set()),
    ("airspace", {"airspace"}, set(), set()),
    ("attacks on energy", {"attack"}, {"refinery", "energy"}, {"ship", "nuclear"}),
    ("missiles and drones", set(), {"missile", "drone"}, {"ship", "airspace", "ceasefire"}),
    ("military moves", {"army"}, set(), {"ceasefire", "budget"}),
    ("sanctions", {"sanction"}, set(), set()),
    ("export curbs", {"export", "ban"}, set(), set()),
    ("trade deal", {"trade_deal"}, set(), {"ceasefire"}),
    ("tariffs", {"tariff"}, set(), {"ceasefire", "trade_deal"}),
    ("interest rates", {"rate", "central_bank"}, set(), set()),
    ("inflation", {"inflation"}, set(), {"rate"}),
    ("output", {"gdp"}, set(), {"budget"}),
    ("budget", {"budget"}, set(), set()),
    ("election", {"election"}, set(), set()),
    ("resignation", {"resign"}, set(), set()),
    ("coup", {"coup"}, set(), set()),
    ("epidemic", {"epidemic"}, set(), set()),
    ("flood", {"flood"}, set(), set()),
    ("earthquake", {"earthquake"}, set(), set())]
# In these a second country is part of the core: a deal with the US is not the deal with the EU.
PAIRED = {"sanctions", "tariff", "export_control", "trade_agreement", "diplomacy"}
# These repeat for other reasons or in other places of one country, so the words must agree more.
STRICT = {"military moves": 0.30, "sanctions": 0.30, "tariffs": 0.30, "missiles and drones": 0.25,
          "attacks on energy": 0.25, "budget": 0.25, "election": 0.38, "resignation": 0.30,
          "explosion": 0.25,
          "trade deal": 0.25, "flood": 0.30, "earthquake": 0.30, "export curbs": 0.25}


def topics(item: Item) -> set[str]:
    has = item.concepts
    found = {name for name, need, one, none in TOPICS
             if need <= has and (not one or one & has) and not none & has}
    return found | {"export curbs"} if item.category == "export_control" else found


@dataclass(frozen=True)
class Core:
    """What an event is about, from all its stories: who, what, and when."""
    lead: str | None                 # the country that most stories name
    countries: frozenset[str]        # those that at least half as many stories name
    topics: frozenset[str]           # those of at least 40% of the stories
    category: str
    start: datetime
    end: datetime
    ideas: frozenset[str] = frozenset()              # concepts of at least 40% of the stories
    languages: tuple[tuple[str, float], ...] = ()    # share of the stories in each language


def core(event: Event) -> Core:
    who: Counter = Counter()
    what: Counter = Counter()
    kind: Counter = Counter()
    ideas: Counter = Counter()
    tongue: Counter = Counter()
    many = len(event.stories)
    for story in event.stories:
        ideas.update(story.first.concepts)
        tongue[story.first.language] += 1
        who.update(set(story.first.countries or story.first.lead_countries[:3]))
        what.update(topics(story.first))
        kind[story.first.category] += 1
    ranked = sorted(who.items(), key=lambda p: (-p[1], p[0]))
    top = ranked[0][1] if ranked else 0
    days = [s.first.seen for s in event.stories]
    return Core(ranked[0][0] if ranked else None,
                frozenset(c for c, n in ranked if n * 2 >= top and n * 4 >= many),
                frozenset(t for t, n in what.items() if n >= 0.4 * many),
                min(kind, key=lambda k: (-kind[k], k)), min(days), max(event.last, max(days)),
                frozenset(c for c, n in ideas.items() if n >= 0.4 * many),
                tuple(sorted((k, n / many) for k, n in tongue.items())))


def same_core(a: Core, b: Core) -> set[str]:
    """The topics that make two events parts of one story, or an empty set.

    They need a topic in common, the same countries, and no quiet gap between them. Where a second
    country is part of the matter, the sets of countries must be equal. Elsewhere the leading
    country of each must be in the core of the other.
    """
    common = a.topics & b.topics
    if not common or not a.lead or not b.lead or max(a.start, b.start) - min(a.end, b.end) > STORY_GAP:
        return set()
    if a.category in PAIRED or b.category in PAIRED:
        return set(common) if a.countries == b.countries else set()
    same = a.lead in b.countries and b.lead in a.countries
    return set(common) if same else set()


def overlap(a: Core, b: Core) -> float:
    """The share of the core countries of two events that both have, 0 to 1."""
    return len(a.countries & b.countries) / max(1, len(a.countries | b.countries))


def profile(event: Event) -> dict[str, float]:
    """The words of an event: the sum of its stories' vectors, with length one."""
    total: Counter = Counter()
    for story in event.stories[:20] + event.stories[20:][-20:]:
        total.update(story.vector)
    size = math.sqrt(sum(v * v for v in total.values())) or 1.0
    return {t: v / size for t, v in total.items()}


FAMILY = {"infrastructure_attack": "war", "conflict": "war", "diplomacy": "war", "shipping": "war",
          "resource_disruption": "war", "sanctions": "trade", "tariff": "trade",
          "export_control": "trade", "trade_agreement": "trade", "politics": "home",
          "election": "home", "economic_policy": "money", "central_bank": "money",
          "macro_data": "money", "regulation": "home", "disaster": "disaster",
          "corporate": "corporate", "technology": "technology"}


def comparable(a: Item, b: Item) -> float:
    """1 if two documents may be about one event, else 0; 0.85 if their subjects differ in kind."""
    if a.composed and b.composed:
        return 0.0
    left, right = set(a.countries or a.lead_countries), set(b.countries or b.lead_countries)
    if left and right and not left & right and not (
            left & set(b.lead_countries) or right & set(a.lead_countries)):
        return 0.0
    if a.category == b.category:
        return 1.0
    return 0.95 if FAMILY[a.category] == FAMILY[b.category] else 0.85


def similarity(a: Story, b: Story) -> float:
    """Headline similarity, 0 to 1. Across languages only the shared part can be compared."""
    one, two = a.first, b.first
    if not (factor := comparable(one, two)):
        return 0.0
    if one.language == two.language:
        return factor * dot(a.vector, b.vector)
    left, right = shared(a.vector), shared(b.vector)
    common = {t for t in left if t in right}
    if len({t for t in common if t[0] == "k"}) < 2 and not any(t[0] == "n" for t in common):
        return 0.0
    if not any(t[0] == "c" for t in common) or one.category != two.category:
        return 0.0
    if abs(one.published - two.published) > timedelta(days=2):
        return 0.0
    return factor * dot(left, right) * JOIN / JOIN_FOREIGN


HAPPENS = {"attack", "blast"}


def _tells_attack(item: Item) -> bool:
    """An English headline that says that an attack happened. Not a fear, a plan or a claim."""
    return (item.language == "en" and not item.commentary and bool(item.concepts & HAPPENS)
            and item.category in ("conflict", "infrastructure_attack", "shipping")
            and bool(rules.ATTACK_DONE.search(item.title))
            and not rules.ATTACK_NOT_DONE.search(item.title))


Posting = tuple[list[Story], dict[str, tuple[np.ndarray, np.ndarray]]]


class Grouper:
    """Takes documents in the order in which they were seen, and puts each one in an event."""

    def __init__(self, weights: Weights) -> None:
        self.weights = weights
        self.events: dict[str, Event] = {}
        self.member: dict[tuple[str, str], str] = {}
        self._title: dict[tuple[str, str], Story] = {}
        self._sketch: dict[int, list[Story]] = defaultdict(list)
        self._posting: dict[str, list[Story]] = defaultdict(list)
        self._common = max(60, weights.n // 25)   # words in more headlines than this find nothing
        self._changed: set[str] = set()           # events to compare again when merging
        self._pruned = LONG_AGO
        self.apart: set[frozenset[str]] = set()   # events that were split, never to be joined again

    # -- bookkeeping ------------------------------------------------------------------------------

    def _place(self, item: Item, event: Event, story: Story | None) -> None:
        if story is None:
            story = Story([], event.id, tokens(item))
            story.vector = self.weights.vector(story.tokens)
            event.stories.append(story)
            for token in story.vector:
                if self.weights.df[token] <= self._common:
                    self._posting[token].append(story)
        story.items.append(item)
        event.last = max(event.last, item.seen)
        self.member[item.id] = event.id
        self._changed.add(event.id)
        self._title[self._key(item)] = story
        for mark in item.sketch:
            self._sketch[mark].append(story)

    @staticmethod
    def _key(item: Item) -> tuple[str, str]:
        text = re.sub(r"\W", "", item.title.lower())
        return item.language, text + (item.key if item.composed else "")

    def put(self, item: Item, event_id: str) -> None:
        """Restore a document whose event an earlier run decided."""
        event = self.events.setdefault(event_id, Event(event_id))
        story = self._copy_of(item)
        self._place(item, event, story if story and story.event_id == event_id else None)

    # -- the rules --------------------------------------------------------------------------------

    def _copy_of(self, item: Item) -> Story | None:
        """The story that this document reprints, if any."""
        found = self._title.get(self._key(item))
        if found and abs(item.seen - found.first.seen) <= WINDOW:
            return found
        if len(item.sketch) >= SAME_TEXT:
            count: Counter = Counter()
            where = {}
            for mark in sorted(item.sketch):
                found = self._sketch[mark]
                if len(found) > COMMON_MARK:   # menus and page furniture, not the text
                    continue
                for story in found:
                    if story.first.language == item.language and item.voice not in story.voices:
                        count[id(story)] += 1
                        where[id(story)] = story
            probe = Story([item], "", tokens(item))
            probe.vector = self.weights.vector(probe.tokens)
            for key, n in count.most_common(1):
                if n >= SAME_TEXT and item.seen - where[key].first.seen <= WINDOW and dot(
                        probe.vector, where[key].vector) >= SAME_TEXT_TITLE:
                    return where[key]
        return None

    def _best(self, item: Item) -> tuple[float, str | None, Story | None, float]:
        """The most similar event: the mean of its three closest stories, and the closest one."""
        probe = Story([item], "", tokens(item))
        probe.vector = self.weights.vector(probe.tokens)
        rough: Counter = Counter()
        where: dict[int, Story] = {}
        for token, value in probe.vector.items():
            for story in self._posting.get(token, ()):
                rough[id(story)] += value * story.vector[token]
                where[id(story)] = story
        near: dict[str, list[tuple[float, Story]]] = defaultdict(list)
        for key, _ in sorted(rough.items(), key=lambda p: -p[1])[:80]:
            story = where[key]
            if item.seen - self.events[story.event_id].last <= WINDOW:
                near[story.event_id].append((similarity(probe, story), story))
        best: tuple[float, str | None, Story | None, float] = (0.0, None, None, 0.0)
        for event_id, found in sorted(near.items()):
            found.sort(key=lambda p: -p[0])
            wanted = min(3, len(self.events[event_id].stories))
            score = sum(s for s, _ in found[:wanted]) / wanted
            score = max(score, 0.5 * score + 0.5 * found[0][0])
            gap = max(0.0, (item.seen - self.events[event_id].last) / timedelta(days=1))
            score -= PER_DAY * gap
            if score > best[0]:
                best = (score, event_id, found[0][1], found[0][0])
        return best

    def _prune(self, now: datetime) -> None:
        """Once per day of news, forget the words of events that can take no new document."""
        if now - self._pruned >= timedelta(days=1):
            self._pruned = now
            for token, found in self._posting.items():
                self._posting[token] = [
                    s for s in found if now - self.events[s.event_id].last <= WINDOW]

    def add(self, item: Item) -> str | None:
        """Put a new document in an event. Commentary never starts one: it returns None instead."""
        if item.id in self.member:
            return self.member[item.id]
        self._prune(item.seen)
        if copy := self._copy_of(item):
            self._place(item, self.events[copy.event_id], copy)
            return copy.event_id
        score, event_id, story, closest = self._best(item)
        if event_id and closest >= SAME_STORY and not item.composed:
            same = story if story.first.language == item.language else None
            self._place(item, self.events[event_id], same)
            return event_id
        if event_id and score >= JOIN:
            self._place(item, self.events[event_id], None)
            return event_id
        if item.commentary:
            return None
        code = hashlib.sha256(f"{item.source}|{item.key}".encode()).hexdigest()[:10]
        event = Event(f"ev-{item.seen:%Y%m%d}-{code}")
        self.events[event.id] = event
        self._place(item, event, None)
        return event.id

    def neighbours(self, story: Story, posting: Posting, limit: int) -> list[tuple[float, Story]]:
        """The closest stories of other events within the time window, best first."""
        where, held = posting
        hits = [(held[token], value) for token, value in story.vector.items() if token in held]
        if not hits:
            return []
        rough = np.bincount(np.concatenate([index for (index, _), _ in hits]),
                            np.concatenate([weight * value for (_, weight), value in hits]))
        near = np.flatnonzero(rough)
        near = near[np.argsort(-rough[near], kind="stable")]
        found, seen = [], 0
        for n in near:
            other = where[n]
            if other.event_id == story.event_id:
                continue
            if abs(story.first.seen - other.first.seen) <= WINDOW:
                found.append((similarity(story, other), other))
            seen += 1
            if seen == limit:
                break
        return sorted(found, key=lambda p: -p[0])

    def postings(self) -> Posting:
        """All stories, and for each word that is rare enough to find something: which of them hold
        it, and how much it weighs there."""
        where = [story for event in self.events.values() for story in event.stories]
        held: dict[str, tuple[list[int], list[float]]] = defaultdict(lambda: ([], []))
        for n, story in enumerate(where):
            for token, value in story.vector.items():
                if self.weights.df[token] <= self._common:
                    held[token][0].append(n)
                    held[token][1].append(value)
        return where, {token: (np.array(index), np.array(weight))
                       for token, (index, weight) in held.items()}

    def merge(self) -> list[tuple[str, str]]:
        """Join events that turn out to be one. The older id stays. Returns (old id, kept id)."""
        done = []
        posting = self.postings()
        todo, self._changed = self._changed & set(self.events), set()
        for event in sorted((self.events[k] for k in todo), key=lambda e: (len(e.stories), e.id)):
            if event.id not in self.events:
                continue
            votes: dict[str, list[float]] = defaultdict(list)
            sample = event.stories[:3] + event.stories[3:][-3:]
            for story in sample:
                top: dict[str, float] = {}
                for value, other in self.neighbours(story, posting, 40):
                    if frozenset((event.id, other.event_id)) in self.apart:
                        continue
                    top.setdefault(other.event_id, value)
                for other_id, value in top.items():
                    votes[other_id].append(value)
            best = max(((sum(v) / len(sample), k) for k, v in votes.items()), default=(0, ""))
            if best[0] < MERGE:
                continue
            old, keep = sorted((event.id, best[1]), key=lambda k: (
                min(i.order for i in self.events[k].items), k), reverse=True)
            self.absorb(old, keep)
            self._changed.add(keep)
            done.append((old, keep))
        return done

    def merge_stories(self) -> list[tuple[str, str]]:
        """Join the parts of long stories: events with one core. Returns (old id, kept id).

        merge() compares headlines. This compares what whole events are about, so it finds the later
        chapters of a story, which use other words. Larger events are taken first. The older id stays.
        """
        done: list[tuple[str, str]] = []
        cores = {e.id: core(e) for e in self.events.values()}
        shape: dict[str, tuple[dict, dict]] = {}

        def shapes(key: str) -> tuple[dict, dict]:
            if key not in shape:
                whole = profile(self.events[key])
                shape[key] = whole, shared(whole)
            return shape[key]

        homes: dict[tuple[str, str], list[str]] = defaultdict(list)
        for event in sorted(self.events.values(), key=lambda e: (-len(e.stories), e.id)):
            mine, best = cores[event.id], (0.0, "")
            near = {k for t in mine.topics for c in mine.countries for k in homes[t, c]}
            for other in sorted(near & set(self.events)):
                if frozenset((event.id, other)) in self.apart:
                    continue
                if not (common := same_core(mine, cores[other])):
                    continue
                need = min(STRICT.get(t, STORY_ALIKE) for t in common)
                if mine.category in PAIRED and len(mine.countries) < 2:
                    need = max(need, STORY_ONE)     # the second country is not known
                if all(e.stories[0].first.composed for e in (event, self.events[other])):
                    continue
                (whole, part), (whole2, part2) = shapes(event.id), shapes(other)
                theirs = dict(cores[other].languages)
                if sum(min(n, theirs.get(k, 0.0)) for k, n in mine.languages) >= 0.3:
                    value = dot(whole, whole2) / need
                elif len(mine.ideas & cores[other].ideas) >= 2 or (
                        len(mine.countries) > 1 and mine.countries == cores[other].countries
                        and not common <= set(STRICT)):
                    value = dot(part, part2) / STORY_SHARED
                else:
                    value = 0.0
                if value >= 1 and value > best[0]:
                    best = value, other
            keep = event.id
            if best[1]:
                old, keep = sorted((event.id, best[1]), key=lambda k: (
                    min(i.order for i in self.events[k].items), k), reverse=True)
                self.absorb(old, keep)
                self._changed.add(keep)
                done.append((old, keep))
                cores[keep] = core(self.events[keep])
                shape.pop(keep, None)
            for topic in cores[keep].topics:
                for country in cores[keep].countries:
                    if keep not in homes[topic, country]:
                        homes[topic, country].append(keep)
        return done

    def split(self) -> list[tuple[str, str]]:
        """Take a second matter out of a large event. Returns (id of the event, id of the new part).

        Only where countries deal with each other (PAIRED), because there the rule is clear: if the
        event's main partner of the leading country is one, and enough stories name another partner
        and not the first, or do not name the leading country at all, those stories are a part.
        """
        done = []
        for event in sorted(self.events.values(), key=lambda e: e.id):
            for _ in range(4):
                part = self._part(event)
                if not part:
                    break
                first = min((i for s in part for i in s.items), key=lambda i: i.order)
                code = hashlib.sha256(f"split|{event.id}|{first.source}|{first.key}".encode())
                new = Event(f"ev-{first.seen:%Y%m%d}-{code.hexdigest()[:10]}")
                if new.id in self.events:
                    break
                self.events[new.id] = new
                ids = {id(s) for s in part}
                event.stories = [s for s in event.stories if id(s) not in ids]
                new.stories = part
                for story in part:
                    story.event_id = new.id
                    for item in story.items:
                        self.member[item.id] = new.id
                event.last = max(i.seen for i in event.items)
                new.last = max(i.seen for i in new.items)
                self.apart.add(frozenset((event.id, new.id)))
                self._changed |= {event.id, new.id}
                done.append((event.id, new.id))
        return done

    def turns(self) -> list[tuple[str, str, list[Item]]]:
        """Give an attack its own event once it really happens. Returns (old event, new event, what moved).

        Before a first strike there are often days of news about a possible one, in the same words.
        So the strike would end up as one more chapter of "fears of an attack". The rule: at least
        TURN_VOICES publishers say within a day that one country attacked the other, and nobody said
        so in the TURN_QUIET before. From then on all stories on it, in every language, are one event.
        """
        told: dict[frozenset, list[Story]] = defaultdict(list)
        stories = [s for e in self.events.values() for s in e.stories]
        begin = min((s.first.seen for s in stories), default=LONG_AGO)
        for story in stories:
            if _tells_attack(story.first) and len(
                    pair := frozenset(places.in_title(story.first.title))) == 2:
                told[pair].append(story)
        done = []
        for pair, found in sorted(told.items(), key=lambda p: sorted(p[0])):
            found.sort(key=lambda s: s.first.order)
            start = found[0].first
            day = {v for s in found if s.first.seen - start.seen <= timedelta(days=1) for v in s.voices}
            if len(day) < TURN_VOICES or start.seen - begin < TURN_QUIET:
                continue
            near = [s for s in stories if s.first.concepts & HAPPENS
                    and pair <= {*s.first.countries, *s.first.lead_countries}]
            about = [s for s in near if timedelta(0) <= s.first.seen - start.seen <= WINDOW]
            # In other languages a fear and an attack look alike, but an attack is far more news.
            early = [s for s in near if timedelta(0) < start.seen - s.first.seen <= TURN_QUIET]
            fresh = [s for s in about if s.first.seen - start.seen <= timedelta(days=1)]
            if len(fresh) < TURN_LEAP * len(early):
                continue
            homes = Counter(s.event_id for s in found)
            mixed = {k for k in homes if self._feared(self.events[k], start.seen)}
            if not mixed:
                continue
            clean = [k for k in homes if k not in mixed
                     and min(i.seen for i in self.events[k].items) >= start.seen]
            if clean:
                goal = min(clean, key=lambda k: (-homes[k], k))
            else:
                code = hashlib.sha256(f"turn|{start.source}|{start.key}".encode()).hexdigest()[:10]
                goal = f"ev-{start.seen:%Y%m%d}-{code}"
                self.events.setdefault(goal, Event(goal))
            for old in sorted({s.event_id for s in about} - {goal}):
                part = [s for s in about if s.event_id == old]
                self._move(old, goal, part)
                done.append((old, goal, [i for s in part for i in s.items]))
        return done

    @staticmethod
    def _feared(event: Event, start: datetime) -> bool:
        """The event is older than the attack, and until then it was not about attacks that happened."""
        early = [s.first for s in event.stories if s.first.seen < start]
        return len(early) >= TURN_BEFORE and sum(
            map(_tells_attack, early)) <= TURN_FEW * len(early)

    def _move(self, old: str, new: str, part: list[Story]) -> None:
        ids, event, goal = {id(s) for s in part}, self.events[old], self.events[new]
        event.stories = [s for s in event.stories if id(s) not in ids]
        goal.stories = sorted(goal.stories + part, key=lambda s: s.first.order)
        for story in part:
            story.event_id = new
            for item in story.items:
                self.member[item.id] = new
        goal.last = max(i.seen for i in goal.items)
        self._changed.add(new)
        if event.stories:
            event.last = max(i.seen for i in event.items)
            self.apart.add(frozenset((old, new)))
            self._changed.add(old)
        else:
            del self.events[old]

    @staticmethod
    def _part(event: Event) -> list[Story]:
        if len(event.stories) < SPLIT_FROM or core(event).category not in PAIRED:
            return []
        named = [(s, set(s.first.countries)) for s in event.stories if s.first.countries]
        count = Counter(c for _, found in named for c in found)
        if not count:
            return []
        lead = min(count, key=lambda c: (-count[c], c))
        need = max(SPLIT_PART, len(event.stories) // 10)
        partners = Counter(c for _, found in named if lead in found for c in found - {lead})
        if partners:
            main = min(partners, key=lambda c: (-partners[c], c))
            for other, _ in sorted(partners.items(), key=lambda p: (-p[1], p[0])):
                part = [s for s, found in named if other in found and main not in found]
                if other != main and len(part) >= need:
                    return part
        outside = Counter(c for _, found in named if lead not in found for c in found)
        for other, _ in sorted(outside.items(), key=lambda p: (-p[1], p[0])):
            part = [s for s, found in named if other in found and lead not in found]
            if len(part) >= need:
                return part
        return []

    def absorb(self, old: str, keep: str) -> None:
        for pair in [p for p in self.apart if old in p]:    # what was split from one is split from both
            if other := pair - {old, keep}:
                self.apart.add(other | {keep})
        gone = self.events.pop(old)
        for story in gone.stories:
            story.event_id = keep
            for item in story.items:
                self.member[item.id] = keep
        self.events[keep].stories += gone.stories
        self.events[keep].last = max(self.events[keep].last, gone.last)
        self.events[keep].stories.sort(key=lambda s: s.first.order)


# ------------------------------------------------------------------------------------ independence


def independent(stories: list[Story]) -> int:
    """How many independent publishers report the event.

    1. Stories printed by two or more of the same sites come from one supplier, such as an agency.
       They are one origin.
    2. Then each origin needs a publisher of its own: the answer is the largest number of origins
       that can each be given a different publisher. Fifty sites with one agency text count once,
       and one site with five stories counts once. Sites that only reprint count only if nobody
       else has the story.
    """
    voices = []
    for story in stories:
        if all(i.commentary for i in story.items):
            continue
        real = {v for v in story.voices
                if v not in rules.AGGREGATOR and v != "bignews"}
        voices.append(real or {"reprint"})
    parent = list(range(len(voices)))

    def root(i: int) -> int:
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i

    printed: dict[str, list[int]] = defaultdict(list)
    for i, group in enumerate(voices):
        for voice in group:
            printed[voice].append(i)
    pairs: Counter = Counter()
    for found in printed.values():
        for n, i in enumerate(found[:60]):
            for j in found[n + 1:60]:
                pairs[i, j] += 1
    for (i, j), n in pairs.items():
        if n >= 2:
            parent[root(i)] = root(j)
    origins: dict[int, set[str]] = defaultdict(set)
    for i, group in enumerate(voices):
        origins[root(i)] |= group
    given: dict[str, int] = {}

    def assign(origin: int, tried: set[str]) -> bool:
        for voice in sorted(origins[origin]):
            if voice not in tried:
                tried.add(voice)
                if voice not in given or assign(given[voice], tried):
                    given[voice] = origin
                    return True
        return False

    return sum(assign(origin, set()) for origin in sorted(origins))


def utc(text: str) -> datetime:
    found = datetime.fromisoformat(text)
    return found if found.tzinfo else found.replace(tzinfo=UTC)
