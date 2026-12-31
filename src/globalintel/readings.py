"""What a story tells, from all its English headlines together. No single headline decides.

The reader (reader/) reads each headline. Here its answers are joined: the mean sureness of an effect
over the headlines of the story decides if it counts, and how much. See docs/reader.md.
"""

from __future__ import annotations

import re
from collections import Counter, defaultdict
from collections.abc import Iterable
from functools import cached_property

LEAST = 0.3    # mean sureness of an effect: up to here it does not count at all
FULL = 0.6     # from here it counts in full. Between them it grows, so one headline changes little
SAME = 1 / 3   # part of the headlines that must name a good, a route or a site
STATE = 0.3    # the size of an attack by another state, of 1 for a whole country: our judgement
LOCAL = 0.1    # the size of news about one site, one town or a few firms: our judgement
TOLD = 0.4     # sureness of a headline from which the text of its page can confirm it
CONFIRMED = 0.9    # its sureness then. In our test 27 of 27 were right (docs/reader.md)
MOST = 300     # headlines read per story, spread over its whole time


def _c(words: str) -> re.Pattern[str]:
    return re.compile(rf"\b(?:{words})\b", re.IGNORECASE)


WIDE = _c(r"nationwide|national (?:grid|emergency)|countrywide|war on|invasion|invades?|blockades?|strait"
          r"|hormuz|red sea|suez|state of emergency|martial law|coup|all exports|export ban|lowest since"
          r"|record low|across the country|(?:death )?toll")
FEW = _c(r"firms?|compan(?:y|ies)|network|individuals?|vessels?|ships?|officials?|persons?|people|bank"
         # sanctions for these are aimed at persons too. Forced labour is not here: that bans goods
         r"|human rights|organ harvesting|persecut\w+|tortur\w+|falun gong")
# What stays as it was changes nothing, and a peaceful march breaks nothing.
KEPT = _c(r"extend\w*|extension|prolong\w*|renew(?:s|ed|al)?")
VIOLENT = _c(r"coups?|state of emergency|martial law|riot\w*|clash\w*|kill\w*|dead|deadly|violen\w+"
             r"|burn\w*|torch\w*|loot\w*|curfew|general strike|nationwide|shut\w*|block\w*|storm\w*")

# Said of a thing that did not come about, or that is another thing: a swap of prisoners ends no war.
FAILED = _c(r"foil(?:s|ed)?|thwart(?:s|ed)?|avert(?:s|ed)?|prevent(?:s|ed)?")
SWAP = _c(r"(?:prisoners?|detainees?|hostages?|spy|spies|pow)[\w\s-]{0,24}(?:swaps?|exchanges?d?)"
          r"|(?:swaps?|exchanges?)[\w\s,]{0,20}(?:prisoners?|detainees?)")
STILL_TALK = _c(r"votes? on|calls? for|called for|urges?|urged|to consider|considers?|weighs?")

# People who are often abroad: "Indian seafarer killed in drone attack on vessel" is no attack on India.
ABROAD = re.compile(r"\b([A-Z][a-z]+)\s+(?:seafarers?|sailors?|mariners?|crew(?:\s?m[ae]n|\s+members?)?"
                    r"|tourists?|nationals|expatriates?|(?:UN |U\.N\. )?peacekeepers?|migrant workers?)\b")
# Duties on what the US sells matter to those who sell there, not to those who make things there.
ON_US_GOODS = _c(r"(?:tariffs?|duties|duty|lev(?:y|ies)|ban)\s+on\s+(?:all\s+|some\s+|most\s+)?"
                 r"(?:US|U\.S\.|American)(?:\s+[a-z]+){0,2}\s*(?:goods|imports|exports|products)")
# A measure on one kind of product reaches few of those who do business with the country.
SHARED = _c(r"grid|power (?:plants?|stations?|supply|companies)|ports?|airports?|air traffic|railways?|rail network"
            r"|telecoms?|internet|undersea cables?|payment systems?|banking system|nationwide|across the country|fuel")
ONE_PRODUCT = _c(r"cars?|vehicles?|automakers?|carmakers?|trucks?|drones?|routers?|garlic|shrimp|toys?")

# Two kinds of news that past trade shows to be as heavy as a war (docs/event-sizes.md).
COUP = _c(r"coup|junta|(?:army|military|soldiers) (?:seizes?|takes?|took) (?:power|control|over)"
          r"|(?:president|government) (?:ousted|overthrown|toppled)")
EMBARGO = _c(r"embargo|all trade|trade ban|full sanctions|sweeping sanctions|central bank assets"
             r"|sanctions (?:on|against) (?:the )?government")

WHY = {
    ("force", "attack"): "War or unrest where it does business",
    ("force", "clash"): "War or unrest where it does business",
    ("force", "unrest"): "War or unrest where it does business",
    ("force", "cyber"): "Attacks on plants or networks where it does business",
    ("force", "route_closed"): "A port, border or route is closed where it does business",
    ("disaster", "disaster"): "A disaster where it does business",
    ("truce", "truce"): "Fighting stops where it does business",
    ("trade_bad", "sanction"): "Sanctions limit trade with a market or source",
    ("trade_bad", "tariff"): "Duties make trade with a market or source dearer",
    ("trade_bad", "export_control"): "Export limits cut trade with a market or source",
    ("trade_bad", "trade_limit"): "Trade limits cut trade with a market or source",
    ("trade_good", ""): "Easier trade with a market or source",
}
LACK = frozenset({"supply", "route_closed", "attack", "disaster", "accident", "unrest", "cyber",
                  "export_control"})  # kinds of events that can take a good from the market


def grown(sure: float) -> float:
    """How much of an effect counts, from 0 to 1, for its mean sureness."""
    return round(min(1.0, max(0.0, (sure - LEAST) / (FULL - LEAST))), 3)


class Stories:
    """Reads headlines once and joins them by story."""

    def __init__(self, fast: bool = False) -> None:
        """fast: without the model of meaning, for very many short texts."""
        self.fast = fast
        self.answers: dict[tuple[str, str], float] = {}  # (headline, statement) -> meaning.py's answer
        self.used: set[tuple[str, str]] = set()
        self.read: dict[str, tuple] = {}
        self.confirmed: dict[str, set] = {}  # headline -> effects that the text of its page tells too

    @cached_property
    def reader(self):
        from .reader.parse import Reader
        return Reader()

    @cached_property
    def effects(self):
        from .reader.effects import TABLE, TABLE_MEANING, Effects
        return Effects.load(TABLE_MEANING if self.meaning else TABLE)

    @cached_property
    def meaning(self):
        from .reader.meaning import Meaning
        return None if self.fast or not Meaning.ready() else Meaning()

    @staticmethod
    def ready() -> bool:
        """False where the part "reader" of the program is not installed."""
        try:
            import en_core_web_sm  # noqa: F401
        except ImportError:
            return False
        return True

    def learn(self, titles: Iterable[str]) -> None:
        new = sorted(set(titles) - self.read.keys())
        if not new:
            return
        read = [(d, self.reader.second.judge(d)) for d in self.reader.drafts(new)]
        fits: list[dict | None] = [None] * len(new)
        if self.meaning:
            from .reader.effects import candidates
            from .reader.meaning import statement
            asked = [(n, e) for n, one in enumerate(read) for e in candidates(*one)]
            pairs = [(new[n], statement(*e)) for n, e in asked]
            self.used.update(pairs)
            unknown = sorted(set(pairs) - self.answers.keys())
            self.answers |= zip(unknown, self.meaning.fit(unknown), strict=True)
            fits = [{} for _ in new]
            for (n, effect), pair in zip(asked, pairs, strict=True):
                fits[n][effect] = self.answers[pair]
        for title, (draft, frames), fit in zip(new, read, fits, strict=True):
            self.read[title] = frames, self.effects.judge(draft, frames, fit)

    def lifted(self, title: str) -> bool:
        """Does the headline say that a measure is lifted, dropped or refused?"""
        self.learn([title])
        return self.read[title][0][0].state in ("ended", "denied")

    def story(self, titles: list[str], title: str = "") -> dict | None:
        """titles: English headlines, oldest first. The same text twice is one headline. title: the
        one that the story is shown with. It stands for an effect if it clearly tells of it."""
        titles = list(dict.fromkeys(titles))
        if len(titles) > MOST:
            titles = titles[::len(titles) // MOST + 1]
        if not titles:
            return None
        self.learn(titles)
        frames = [self.read[t][0][0] for t in titles]
        touches = [t for e in self._effects(titles) if (t := self._touch(e, titles, title))]
        most = Counter()
        for f in frames:
            most[f.kind, f.state] += f.confidence
        kind, state = most.most_common(1)[0][0]
        if touches:  # the event that has the effect, and not the talk about it
            kind, state = touches[0]["kind"], touches[0]["state"]
        like = [f for f in frames if f.kind == kind] or frames

        def often(values: Iterable, of: int) -> list[str]:
            return [v for v, n in Counter(values).most_common(4) if v and n >= SAME * of]

        return {
            "kind": kind, "state": state, "headlines": len(titles),
            "actor": often((c for f in like for c in f.actor), len(like)),
            "target": often((c for f in like for c in f.target), len(like)),
            "place": often((c for f in like for c in f.place), len(like)),
            "goods": often((g for f in frames for g in f.goods), len(frames)),
            "route": next(iter(often((f.route for f in like), len(like))), ""),
            "site": next(iter(often((f.site for f in like), len(like))), ""),
            "touches": touches,
            "loss": self._loss(titles)}

    def _loss(self, titles: list[str]) -> dict[str, str]:
        """Goods that an event of this story takes from the market or brings back, with the newest
        headline that says so. At least half of the headlines must tell of it as done. A limit on exports
        is often told without the name of the good ("two metals for chips"): there a third is enough."""
        said: dict[str, list[str]] = defaultdict(list)
        limits = 0
        for title in titles:
            for f in self.read[title][0][:1]:
                if f.kind in LACK and f.state in ("happened", "ongoing", "ended"):
                    limits += f.kind == "export_control"
                    for goods in f.goods:
                        said[goods].append(title)
        least = len(titles) * (SAME if limits > len(titles) / 2 else 1 / 2)
        return {g: told[-1] for g, told in sorted(said.items()) if len(told) >= least}

    def _effects(self, titles: list[str]) -> list[tuple[str, str, float]]:
        parts = [titles, titles[len(titles) // 2:]] if len(titles) >= 6 else [titles]
        best: dict[tuple[str, str], float] = {}
        for part in parts:  # the newest half too, or old talk of peace would hide a new attack
            sums: dict[tuple[str, str], float] = defaultdict(float)
            for title in part:
                for effect, sure in self.read[title][1].items():
                    if sure > TOLD and effect in self.confirmed.get(title, ()):
                        sure = max(sure, CONFIRMED)
                    sums[effect] += sure / len(part)
            for effect, sure in sums.items():
                best[effect] = max(sure, best.get(effect, 0.0))
        found = [(country, name, sure) for (country, name), sure in best.items()]
        return sorted((e for e in found if e[2] > LEAST), key=lambda e: (-e[2], e[0], e[1]))

    @staticmethod
    def _abroad(title: str, country: str) -> bool:
        from .reader.words import country_name
        return any(country_name(m[1]) == country for m in ABROAD.finditer(title))

    def _touch(self, effect: tuple[str, str, float], titles: list[str], own: str) -> dict | None:
        from .reader.effects import CARRIES, of_frame
        country, name, sure = effect
        tell = [(t, f) for t in titles for f in self.read[t][0]
                if f.kind in CARRIES[name] and (country, name) in of_frame(f)]
        if not tell:
            return None
        kind, state = Counter((f.kind, f.state) for _, f in tell).most_common(1)[0][0]
        part = len(tell)
        empty = KEPT if name in ("truce", "trade_good") else None
        if (empty and sum(bool(empty.search(t)) for t, _ in tell) >= part / 2) or (
                kind == "unrest" and sum(bool(VIOLENT.search(t)) for t, _ in tell) < part / 2):
            return None
        if name == "force" and sum(self._abroad(t, country) for t, _ in tell) > part / 2:
            return None
        void = {"truce": (SWAP, STILL_TALK), "force": (FAILED,), "trade_good": (STILL_TALK,),
                "trade_bad": (STILL_TALK,)}.get(name, ())
        if sum(any(v.search(t) for v in void) for t, _ in tell) > part / 2:
            return None
        if name in ("trade_bad", "trade_good"):
            few = sum(bool(FEW.search(t) or kind != "export_control" and ONE_PRODUCT.search(t))
                      for t, _ in tell)
            size = LOCAL if few >= part / 2 else 1.0
        elif kind == "cyber":    # a hack of one firm is no loss for the others in the country
            size = LOCAL if sum(bool(SHARED.search(t)) for t, _ in tell) > part / 2 else 0.0
        elif name == "truce" or sum(bool(WIDE.search(t)) for t, _ in tell) >= SAME * part:
            size = 1.0
        elif kind == "attack" and sum(bool(f.actor) and country not in f.actor for _, f in tell
                                      ) >= part / 2:
            size = STATE
        else:
            size = LOCAL
        why = WHY.get((name, kind)) or WHY[name, ""]
        clear = {t: self.read[t][1].get((country, name), 0) for t, _ in tell}
        best = own if clear.get(own, 0) >= FULL else max(clear, key=lambda t: (clear[t], t))
        good = name in ("truce", "trade_good")
        only = {"reaches": "sellers"} if name in ("trade_bad", "trade_good") and sum(
            bool(ON_US_GOODS.search(t)) for t, _ in tell) > part / 2 else {}
        heavy = {"unrest": ("coup", COUP), "sanction": ("embargo", EMBARGO)}.get(kind)
        if heavy and sum(bool(heavy[1].search(t)) for t, _ in tell) > part / 2:
            only["like"] = heavy[0]
        return only | {"country": country, "effect": name, "kind": kind, "state": state,
                "sign": 1 if good else -1, "sure": round(sure, 2), "part": grown(sure),
                "size": size, "why": why, "headline": best,
                "text_confirms": sum((country, name) in self.confirmed.get(t, ()) for t in clear)}
