"""From a raw headline to a sentence that can be read: words, names, word kinds and clauses.

Headlines are not normal English. Every Word May Have a Capital, small verbs are dropped, and the
same form is a noun or a verb ("strikes"). This file repairs that before anything is understood.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from .words import (
    TABLES,
    Lexicon,
    base_forms,
    country_name,
    is_adjective,
    number,
    rows,
    words_of,
)

TOKEN = re.compile(
    r"(?:[A-Z]\.){2,}|(?:Mr|Mrs|Dr|St|Gov|Sen|Rep|Gen|Lt|Jr|Sr|vs|No|Mt|Inc|Corp|Co|Ltd|Col|admin|Jan|Feb|Mar|Apr|Jun|Jul|Aug|Sept?|Oct|Nov|Dec)\."
    r"(?=\s)|[$€£¥₹]?\d[\d,.]*\d(?:%|[a-z]{1,4}\b)?|[$€£¥₹]?\d(?:%|[a-z]{1,4}\b)?"
    r"|CPI\(M\)|J&K|S&P 500"
    r"|AT&T|\w+(?:['&-]\w+)*|[^\w\s]"
)
OUTLET = re.compile(
    r"\s+(?:[-–—|•·]|--)\s*(?:[A-Z][\w.&']*|the|of|and|in|for|&|\d+|News|\.)"
    r"(?:[\s,]+(?:[A-Z][\w.&']*|the|of|and|in|for|&|Your|Online|\d+))*\s*$|--\s*[A-Z][\w ]+$"
    r"|\s\((?:Report|Video|Photos?|Watch|Pictures|LIVE|Updated?)\)\s*$"
)
LABEL = re.compile(
    r"^(?:(?:\d+(?:st|nd|rd|th) LD-?\w*|BREAKING(?: NEWS)?|Breaking(?: [Nn]ews)?"
    r"|JUST IN|WATCH|Watch"
    r"|UPDATE\s*\d*|Update\s*\d*|URGENT|EXCLUSIVE|Exclusive|LIVE|Live|World [Nn]ews|News"
    r"|Xinhua News|Xinhua Headlines|The Media Line|Business News|VIDEO|Video|Moments in Motion"
    r"|[A-Z]+ ROUNDUP|Headlines?|Flash|ALERT|Report|Just in"
    r"|In brief|Top news)\s*(?:[:|]| [-–—] ))\s*"
)
OPINION = re.compile(
    r"^(?:Opinion|OPINION|Editorial|EDITORIAL|Analysis|ANALYSIS|Comment|Commentary|Column|Letters?|Explained"
    r"|Explainer|EXPLAINER|Factbox|FACTBOX|Fact ?[Cc]heck|FACT CHECK|Feature|FEATURE"
    r"|Interview|Review|Op-?[Ee]d|Guest \w+"
    r"|GUEST \w+|Perspective|Timeline|TIMELINE|Q&A|Podcast|PODCAST|Viewpoint|Insight|Re)\s*[:|\-–]",
    re.IGNORECASE,
)
MUSING = re.compile(
    r"^(?:why|how|what|when|where|who|which|inside|beyond|beware|remembering|understanding|rethinking"
    r"|from \w+ to|between|lessons|the (?:case|myth|art|rise|story|history|economics|politics|truth"
    r"|real|end) (?:for|of|behind)|a look|looking back"
    r"|year in review|a great)\b|: why\b|: how\b(?! to)"
    r"|\bhere'?s (?:what|why|how)\b|\bwhat to know\b|\bwhat we know\b|'s year (?:in|of)\b"
    r"|\blessons from\b|\banniversary\b|\byears (?:ago|after|since|on)\b|\bexplained\b|\btimeline\b"
    r"|\btakeaways\b|\byear in\b|\bwrites:|\bthe rise of\b|\blandmark year\b",
    re.IGNORECASE,
)
MIGHT = re.compile(
    r"^(?:will|could|can|is|are|does|do|did|should|would|has|have|may|might)\b.*\?", re.IGNORECASE
)
QUOTES = str.maketrans(
    {
        "’": "'",
        "‘": "'",
        "`": "'",
        "“": '"',
        "”": '"',
        "«": '"',
        "»": '"',
        "‑": "-",
        "‐": "-",
        "\u00a0": " ",
        "−": "-",
        "…": ":",
    }
)
LIKE_ADJECTIVES = {
    "parked",
    "frozen",
    "stranded",
    "suspected",
    "alleged",
    "proposed",
    "sanctioned",
    "occupied",
    "flooded",
    "disputed",
    "imported",
    "armed",
    "wanted",
    "planned",
    "expected",
    "increased",
    "renewed",
    "accused",
    "unidentified",
    "detained",
    "displaced",
    "besieged",
    "abandoned",
    "seized",
    "stolen",
    "unmanned",
    "united",
}
ONLY_VERBS = {
    "recover",
    "soar",
    "tumble",
    "weaken",
    "strengthen",
    "depreciate",
    "appreciate",
    "sink",
    "plummet",
    "explode",
    "derail",
    "capsize",
    "collide",
    "die",
    "kill",
    "injure",
    "ease",
    "retreat",
    "advance",
    "falter",
    "wobble",
    "shrink",
    "settle",
    "extend",
    "edge",
    "lose",
}
SHARED = {
    "Congress",
    "Senate",
    "House",
    "Supreme Court",
    "Treasury",
    "Coast Guard",
    "Labour",
    "Democratic",
    "House of Representatives",
}
NORTH_SOUTH = {"N": "North ", "S": "South "}
COMMON_END = re.compile(
    r"(?:tions?|ments?|ings?|ly|ity|ities|ness|isms?|able|ible|ive|ous|ed|ers)$"
)
HIDDEN = re.compile("[\u200b-\u200f\u2060-\u206f\ufeff\u00ad]")
SMALL = {
    "a",
    "an",
    "the",
    "of",
    "in",
    "on",
    "at",
    "to",
    "for",
    "from",
    "by",
    "with",
    "and",
    "or",
    "but",
    "nor",
    "as",
    "is",
    "are",
    "was",
    "were",
    "be",
    "been",
    "it",
    "its",
    "his",
    "her",
    "their",
    "our",
    "your",
    "my",
    "not",
    "no",
    "after",
    "before",
    "over",
    "under",
    "amid",
    "into",
    "onto",
    "off",
    "up",
    "down",
    "out",
    "about",
    "against",
    "near",
    "between",
    "during",
    "while",
    "when",
    "where",
    "who",
    "whom",
    "whose",
    "which",
    "that",
    "this",
    "these",
    "those",
    "if",
    "than",
    "then",
    "via",
    "per",
    "he",
    "she",
    "they",
    "we",
    "i",
    "you",
    "will",
    "would",
    "could",
    "can",
    "may",
    "might",
    "must",
    "should",
    "has",
    "have",
    "had",
    "do",
    "does",
    "did",
    "says",
    "said",
    "say",
    "s",
    "t",
    "vs",
    "more",
    "most",
    "all",
    "any",
    "some",
    "new",
}
BE = {"be", "get", "remain", "become"}
AUX = {
    "be",
    "have",
    "do",
    "get",
    "will",
    "would",
    "can",
    "could",
    "may",
    "might",
    "must",
    "should",
    "shall",
    "wo",
    "ca",
    "ought",
    "is",
    "are",
    "was",
    "were",
    "been",
    "being",
    "am",
    "has",
    "had",
    "having",
    "did",
    "does",
    "gets",
    "got",
    "getting",
    "'s",
    "'re",
    "'ve",
    "'ll",
    "'d",
}
MODAL = {
    "will",
    "would",
    "can",
    "could",
    "may",
    "might",
    "must",
    "should",
    "shall",
    "wo",
    "ca",
    "'ll",
}
SPLIT = {
    "after",
    "as",
    "amid",
    "while",
    "when",
    "if",
    "despite",
    "because",
    "following",
    "before",
    "since",
    "until",
    "till",
    "unless",
    "though",
    "although",
    "whereas",
    "amidst",
    "once",
}
RELATIVE = {"that", "which", "who", "whose", "where"}
PREPOSITIONS = {
    "in",
    "on",
    "at",
    "to",
    "from",
    "of",
    "by",
    "with",
    "against",
    "near",
    "off",
    "over",
    "for",
    "between",
    "into",
    "onto",
    "across",
    "inside",
    "around",
    "along",
    "through",
    "outside",
    "toward",
    "towards",
    "under",
    "via",
    "about",
    "behind",
    "within",
    "among",
    "during",
    "without",
    "beyond",
    "above",
    "upon",
    "throughout",
    "aboard",
    "targeting",
    "including",
    "involving",
    "per",
    "than",
    "versus",
    "vs",
}
LINKED = re.compile(
    r"^(.+)-(linked|backed|bound|made|based|led|owned|born|held|occupied|funded|flagged"
    r"|allied|affiliated|controlled|run|origin|wide|focused|fuelled|fueled|style)$",
    re.IGNORECASE,
)


@dataclass
class Name:
    """A name in the headline: tokens start to end, its type in names.csv and its country codes."""

    start: int
    end: int
    type: str
    codes: tuple[str, ...]
    text: str
    extra: str = ""  # the route or the ticker


@dataclass
class Sentence:
    raw: str
    text: str = ""
    context: tuple[str, ...] = ()  # countries of a label in front, such as "Nigeria: ..."
    words: list[str] = field(default_factory=list)  # as the parser sees them
    low: list[str] = field(default_factory=list)
    forms: list[tuple[str, ...]] = field(default_factory=list)
    tags: list[str] = field(default_factory=list)  # N A D V P(repositions) C T(o) R , : W S X
    fine: list[str] = field(default_factory=list)  # the tag of the parser
    deps: list[str] = field(default_factory=list)
    heads: list[int] = field(default_factory=list)
    names: list[Name] = field(default_factory=list)
    name_at: list[Name | None] = field(default_factory=list)
    quoted: list[bool] = field(default_factory=list)
    opinion: bool = False
    musing: bool = False
    question: bool = False


BEFORE_TOWN = frozenset({"in", "near", "at", "around", "outside", "off", "across", "from", "hits", "strikes"})


class Reading:
    """Loads the tables of names and small words, and turns titles into sentences."""

    def __init__(self) -> None:
        self.lower = set((TABLES / "lower.txt").read_text(encoding="utf-8").split()) | SMALL
        self.lower |= {
            "force",
            "forces",
            "house",
            "talks",
            "aid",
            "strikes",
            "deal",
            "missile",
            "missiles",
        }
        self.lower -= {"china", "turkey", "march", "may", "us", "house", "fed"}
        self.names: dict[str, list] = {}
        for row in rows("names.csv"):
            codes, extra = row["code"], ""
            kind = row["type"]
            if kind == "route":
                codes, extra = "", row["code"]
            self._add(row["name"], kind, tuple(codes.split()), extra)
        for row in rows("cities.csv"):
            if not country_name(row["name"]):
                self._add(row["name"], "city", (row["country"],), "")
        for row in rows("firms.csv"):
            for name in row["names"].split("|"):
                self._add(name, "firm", ("US",), row["ticker"])
        for found in self.names.values():
            found.sort(key=lambda entry: -len(entry[0]))

        self.towns = {tuple(split_words(row["name"])[0]): row["country"] for row in rows("towns.csv")}

    def _add(self, name: str, kind: str, codes: tuple[str, ...], extra: str) -> None:
        parts = tuple(split_words(name.translate(QUOTES))[0])
        found = self.names.setdefault(parts[0], [])
        for n, entry in enumerate(found):
            if entry[0] == parts:  # names.csv comes first and wins. One firm can have two shares.
                if kind == "firm" and entry[1] == "firm" and extra not in entry[3].split():
                    found[n] = (parts, kind, codes, entry[3] + " " + extra)
                elif kind == "firm" and entry[1] != "firm":
                    found[n] = (*entry[:3], extra)
                return
        found.append((parts, kind, codes, extra))

    # ------------------------------------------------------------ cleaning

    def start(self, title: str) -> Sentence:
        s = Sentence(title)
        text = " ".join(HIDDEN.sub("", title).translate(QUOTES).split())
        text = re.sub(r"\bU\.S\.(?:A\.)?|\bUS(?=\$)", lambda m: "US" if "." in m[0] else "", text)
        text = re.sub(r"\bU\.K\.", "UK", text)
        text = re.sub(r"\b([NS])\.? (?=Korea|Sudan)", lambda m: NORTH_SOUTH[m[1]], text)
        if text.isupper():
            text = self.uncap(text)
        text = LABEL.sub("", text)
        for _ in range(2):
            cut = OUTLET.search(text)
            if cut and cut.start() > 25 and len(text[cut.start() :].split()) <= 14:
                text = text[: cut.start()].rstrip()
        s.opinion = bool(OPINION.match(text))
        s.musing = bool(MUSING.search(text))
        s.question = bool(MIGHT.search(text)) or (
            text.endswith("?") and not re.search(r"[.!;] ", text) and not s.musing and not s.opinion
        )
        label = re.match(r"^([A-Z][\w. ]{2,24}?)\s*:\s+(?=\S)", text)
        if label:
            code = country_name(label[1])
            if code or label[1] in ("KSA",):
                s.context = (code or "SA",)
                text = text[label.end() :]
        s.text = text
        words, s.quoted = split_words(text)
        self.find_names(s, words)
        self.settle_names(s, words)
        s.words = self.sentence_case(s, words)
        s.low = [w.lower() for w in s.words]
        s.forms = [base_forms(w) for w in s.low]
        return s

    def uncap(self, text: str) -> str:
        """AN ALL-CAPS TITLE in title case, with short names such as US kept."""

        def one(m: re.Match) -> str:
            word = m[0]
            if word in (
                "US",
                "UK",
                "EU",
                "UN",
                "UAE",
                "IMF",
                "NATO",
                "IDF",
                "IRGC",
                "RSF",
                "OPEC",
                "FBI",
                "ECB",
                "RBI",
                "WHO",
                "WTO",
                "GOP",
                "DRC",
                "LNG",
                "AI",
            ):
                return word
            return word.lower() if word.lower() in SMALL else word.capitalize()

        return re.sub(r"[^\W\d_]+", one, text)

    def find_names(self, s: Sentence, words: list[str]) -> None:
        n, i = len(words), 0
        s.name_at = [None] * n
        capital = [w[0].isupper() for w in words]
        long = [k for k in range(1, n) if len(words[k]) > 3 and words[k][0].isalpha()]
        titled = sum(capital[k] for k in long) > 0.6 * max(1, len(long))
        s.titled = titled
        while i < n:
            if not capital[i] and words[i] not in self.names:
                i += 1
                continue
            name = self.name_from(words, i, titled) or self.town_from(words, i)
            if name:
                s.names.append(name)
                for k in range(name.start, name.end):
                    s.name_at[k] = name
                i = name.end
            else:
                i += 1

    @staticmethod
    def settle_names(s: Sentence, words: list[str]) -> None:
        """Congress is a house in Washington and a party in India. The other names decide."""
        shared = [x for x in s.names if x.text in SHARED]
        rest = [x for x in s.names if x.text not in SHARED and x.codes]
        if not shared or any("US" in x.codes for x in rest):
            return
        homes = [
            x.codes[0]
            for x in rest
            if x.type in ("leader", "group")
            or (x.type == "nation" and any(x.end == y.start for y in shared))
        ]
        if homes:
            for x in shared:
                x.codes = (homes[0],)

    def name_from(self, words: list[str], i: int, titled: bool) -> Name | None:
        n = len(words)
        for parts, kind, codes, extra in self.names.get(words[i], ()):
            end = i + len(parts)
            if end <= n and tuple(words[i:end]) == parts:
                if (
                    len(parts) == 1
                    and parts[0].lower() in self.lower
                    and (titled or i == 0)
                    and kind != "group"
                ):
                    continue
                if (
                    kind == "leader"
                    and len(parts) == 1
                    and i
                    and words[i - 1][0].isupper()
                    and self.is_first_name(words[i - 1])
                ):
                    pass
                return Name(i, end, kind, codes, " ".join(parts), extra)
        for size in (4, 3, 2, 1):
            if i + size > n:
                continue
            text = " ".join(words[i : i + size]).replace(" .", ".")
            code = country_name(text)
            if code:
                kind = (
                    "nation" if is_adjective(text) or text.startswith("Palestinian") else "country"
                )
                return Name(i, i + size, kind, (code,), text)
        joined = LINKED.match(words[i])
        if joined:
            code = country_name(joined[1])
            if code:
                return Name(i, i + 1, "linked", (code,), words[i], joined[2].lower())
        return None

    def town_from(self, words: list[str], i: int) -> Name | None:
        """A small town or a province, only after "in", "near" and the like: many are common words."""
        if not i or words[i - 1].lower() not in BEFORE_TOWN:
            return None
        for size in (3, 2, 1):
            parts = tuple(words[i : i + size])
            if len(parts) == size and (code := self.towns.get(parts)):
                more = words[i + size : i + size + 1]
                if size == 1 and (words[i].lower() in self.lower or (
                        more and more[0][0].isupper() and more[0].lower() not in self.lower)):
                    return None    # "in March", "in Lincoln Riley's team"
                return Name(i, i + size, "city", (code,), " ".join(parts), "")
        return None

    @staticmethod
    def is_first_name(word: str) -> bool:
        return len(word) > 2 and word.isalpha()

    def sentence_case(self, s: Sentence, words: list[str]) -> list[str]:
        """Small letters for all that is not a name, so that the parser sees normal English."""
        out = []
        for i, word in enumerate(words):
            low = word.lower()
            if s.name_at[i] is not None or not word[0].isupper():
                out.append(word)
            elif (s.titled or i == 0 or words[i - 1] in ":\"'|;.?!-–—") and not (
                word.isupper() and len(word) > 1 and low not in SMALL
            ):
                known = low in self.lower or (
                    len(low) > 4 and any(b in self.lower for b in base_forms(low)[1:])
                )
                known = known or (s.titled and len(low) > 5 and bool(COMMON_END.search(low)))
                if not known and "-" in low:
                    known = all(p in self.lower or not p.isalpha() for p in low.split("-"))
                out.append(low if known else word)
            else:
                out.append(word)
        return out

    # ------------------------------------------------------------ word kinds

    def finish(self, s: Sentence, doc, verbs: Lexicon, nouns: Lexicon) -> None:
        """Takes tags and tree of the parser, and corrects them where headlines mislead it."""
        s.fine = [t.tag_ for t in doc]
        s.deps = [t.dep_ for t in doc]
        s.heads = [t.head.i for t in doc]
        n = len(s.words)
        s.tags = [self.coarse(s, i) for i in range(n)]
        for i in range(n):  # words that the tables only know as nouns
            if s.tags[i] == "V" and s.name_at[i] is None and s.low[i] not in AUX:
                low = s.low[i]
                as_noun = nouns.at(s.forms, i)
                if (
                    as_noun
                    and as_noun[0][0] - i > 1
                    and (i == 0 or s.tags[i - 1] not in ("T", "X"))
                    and (i == 0 or s.low[i - 1] not in MODAL)
                    and not low.endswith("ed")
                ):
                    s.tags[i] = "N"  # "trade deal", "power outage"
                elif (
                    not any(b in verbs for b in s.forms[i])
                    and not low.endswith(("ed", "ing"))
                    and low not in base_past
                    and (as_noun or "-" in low)
                ):
                    s.tags[i] = "N"
                elif "-" in low and not any(b in verbs for b in s.forms[i]):
                    s.tags[i] = "A"
        for i in range(n - 1):  # "frozen Russian assets", "flooded gold mine"
            if (
                s.tags[i] == "V"
                and s.fine[i] in ("VBN", "VBD")
                and s.tags[i + 1] in ("N", "A")
                and (
                    i == 0
                    or s.low[i] in LIKE_ADJECTIVES
                    or s.tags[i - 1] in ("D", "G", "P")
                    or (
                        s.tags[i - 1] in ("V", "A", "T")
                        and "be" not in s.forms[i - 1]
                        and s.low[i - 1] not in AUX
                    )
                )
            ):
                s.tags[i] = "A"
        maybe = [i for i in range(n) if self.two_faced(s, i, verbs, nouns)]
        settled = set()
        for i in maybe:  # "Workers strike shuts port": the first is a noun, then a verb
            if (
                i + 1 in maybe
                and s.low[i + 1].endswith("s")
                and not s.low[i].endswith(("s", "ed"))
                and i + 2 < n
                and s.tags[i + 2] in ("N", "A", "D", "P")
            ):
                s.tags[i], s.tags[i + 1] = "N", "V"
                settled |= {i, i + 1}
        for i in maybe:
            if i in settled:
                continue
            if (
                any(
                    e - k > 1 and e > i
                    for k in range(max(0, i - 2), i + 1)
                    for e, _ in nouns.at(s.forms, k)[:1]
                )
                and s.tags[i] == "N"
                and not (
                    i
                    and s.low[i - 1].endswith("s")
                    and s.name_at[i - 1] is None
                    and i + 1 < n
                    and s.tags[i + 1] in ("N", "A", "D")
                )
            ):
                continue  # inside a fixed expression such as "trade deal"
            only = s.low[i].endswith("s") and (
                not any(b in nouns for b in s.forms[i]) or bool(ONLY_VERBS & set(s.forms[i]))
            )
            s.tags[i] = (
                "V"
                if self.verb_score(s, i, verbs) + 2 * only > 0
                else (s.tags[i] if s.tags[i] == "A" else "N")
            )
        # A clause has one verb of its own: "Drone strikes kill one", not "strikes" and "kill".
        for i in maybe:
            if (
                s.tags[i] == "V"
                and i + 1 < n
                and s.tags[i + 1] == "V"
                and s.fine[i + 1] != "VBG"
                and s.low[i] not in AUX
                and "be" not in s.forms[i]
                and i + 1 not in maybe
            ):
                s.tags[i] = "N"

    def coarse(self, s: Sentence, i: int) -> str:
        low, fine, name = s.low[i], s.fine[i], s.name_at[i]
        if name is not None:
            return "A" if name.type in ("nation", "linked") and i + 1 < len(s.words) else "N"
        if low == "'s":
            return "G" if fine == "POS" or (i and s.tags_before(i) == "N") else "V"
        if low == "'":
            return "G" if fine == "POS" else "Q"
        if low == '"':
            return "Q"
        if low in (",",):
            return ","
        if low in (":", ";", ".", "|", "-", "–", "—", "?", "!", "•", "/", "(", ")"):
            return ":"
        if low == "to":
            return "T"
        if low in ("not", "n't", "never", "no", "cannot"):
            return "X" if low != "no" else "D"
        if low in MODAL and not (low in ("may", "can") and fine.startswith("NN")):
            return "V"
        if low in SPLIT and not (low == "following" and fine == "VBG" and i == 0):
            return "S"
        if low in RELATIVE and fine != "DT" and i:
            return "W"
        if low in ("and", "or", "but", "&"):
            return "C"
        if low in PREPOSITIONS:
            return "R" if fine == "RP" else "P"
        if number(low) is not None or fine == "CD" or low[0] in "$€£¥₹0123456789":
            return "N"
        if fine.startswith("V"):
            return "V"
        if fine.startswith("NN") or fine in ("FW", "PRP"):
            return "N"
        if fine.startswith("J"):
            return "A"
        if fine in ("DT", "PDT", "PRP$", "WP$"):
            return "D"
        if fine in ("RB", "RBR", "RBS", "RP"):
            return "R"
        if fine == "IN":
            return "P"
        if fine in ("WP", "WRB", "WDT"):
            return "W"
        return "N"

    def two_faced(self, s: Sentence, i: int, verbs: Lexicon, nouns: Lexicon) -> bool:
        low = s.low[i]
        if s.name_at[i] is not None or low in AUX or low in SPLIT or low in PREPOSITIONS:
            return False
        if low.endswith("ing") or "be" in s.forms[i]:
            return False
        if (
            s.tags[i] == "A"
            and low in LIKE_ADJECTIVES
            or (s.tags[i] == "A" and s.fine[i] in ("VBN", "VBD"))
        ):
            return False
        return any(b in verbs for b in s.forms[i]) and (
            any(b in nouns for b in s.forms[i]) or s.fine[i].startswith(("N", "J"))
        )

    def verb_score(self, s: Sentence, i: int, verbs: Lexicon) -> float:
        low, fine, tags, n = s.low[i], s.fine[i], s.tags, len(s.words)
        before = tags[i - 1] if i else ""
        after = tags[i + 1] if i + 1 < n else ""
        next_low = s.low[i + 1] if i + 1 < n else ""
        past = low.endswith("ed") or (low in base_past and base_past[low] != low)
        score = 1.5 if fine.startswith("V") else -1.5
        if s.deps[i] in ("ROOT", "ccomp", "conj", "advcl", "xcomp") and fine.startswith("V"):
            score += 0.7
        if past:
            score += 3 if low not in ("shot", "cut") else 0
        if before == "T":
            return 3.0 if not past and not low.endswith("s") else -1
        if before in ("D", "G") or (before == "P" and not past):
            return -3.0
        if before == "V" and s.low[i - 1] in MODAL:
            return 3.0
        if before == "X":
            score += 2
        name = s.name_at[i - 1] if i else None
        starts_np = after in ("D", "A", "N") and next_low not in ("",)
        if name is not None and name.type in ("country", "leader", "group", "org", "firm"):
            score += 1.5 if starts_np or after in ("T", "W") else 0.0
        elif name is not None and name.type == "nation":
            score += -3.0 if not s.low[i - 1].endswith("s") else 1.5
        elif before == "A" and not past:
            score -= 1.5
        elif before == "N":
            plural = s.low[i - 1].endswith("s") and not s.low[i - 1].endswith("ss")
            same = low.endswith("s") != plural or past
            score += 0.8 if starts_np and same else -0.4
        if i == 0:
            score -= 1.0 if not (starts_np and not low.endswith("s")) else 0
        if after == "V" and not past and next_low not in ("being",):
            score -= 2.5
        if after == "P" and not past:
            score -= 0.9 if next_low in ("on", "against", "of", "by", "between") else 0.3
        if after in ("", ":") and not past:
            score -= 0.8
        if after == "," and not past:
            score -= 0.8
        if after in ("", ":", ",", "S") and not past:  # "plan for new Iran strikes"
            k = i - 1
            while k >= 0 and tags[k] in ("A", "N", "Q") and s.low[k] != ",":
                k -= 1
            if k >= 0 and tags[k] in ("P", "D", "G"):
                score -= 2
        # Is there another verb in the same clause? Then this one can be the noun, and the reverse.
        others = False
        for k in range(i - 1, -1, -1):
            if tags[k] in ("S", ":", ","):
                break
            if tags[k] == "V" and s.fine[k] in ("VBZ", "VBD", "VBP", "MD") and s.low[k] != "'s":
                others = True
                if any(b in ("say", "claim", "warn", "report", "confirm") for b in s.forms[k]):
                    others = False
                    break
        later = False
        for k in range(i + 1, n):
            if tags[k] in ("S", ":", ",", "C", "W", "T"):
                break
            if tags[k] == "V" and s.fine[k] in ("VBZ", "VBD", "VBP", "MD") and s.low[k] != "'s":
                later = True
        if (others or later) and not past:
            score -= 2.2 if later else 1.3
        elif not others and not later and not past and i > 0 and starts_np:
            score += 1.0
        return score


def _before(self: Sentence, i: int) -> str:
    return "N" if self.name_at[i - 1] is not None or self.fine[i - 1].startswith("NN") else ""


Sentence.tags_before = _before
Sentence.titled = False
base_past: dict[str, str] = {}


def _fill() -> None:
    from .words import IRREGULAR

    base_past.update({w: b for w, b in IRREGULAR.items() if not w.endswith("s")})


_fill()


def split_words(text: str) -> tuple[list[str], list[bool]]:
    """Words and marks. "Ukraine's" is two, "US-China" is three, "re-opens" and "U.S." are one."""
    out: list[str] = []
    for m in TOKEN.finditer(text):
        word = m[0]
        if "." in word and re.fullmatch(r"(?:[A-Z]\.){2,}", word):
            out.append(word.replace(".", ""))
            continue
        low = word.lower()
        if low.endswith("n't") and len(low) > 3:
            stem = {"wo": "will", "ca": "can", "sha": "shall"}.get(low[:-3], word[:-3])
            out += [stem, "n't"]
            continue
        cut = re.search(r"'(?:s|re|ve|ll|d|S)$", word)
        tail = ""
        if cut:
            word, tail = word[: cut.start()], word[cut.start() :].lower()
        if "-" in word:
            low = word.lower()
            if low.startswith("re-") and len(low) > 5:
                word = word[0] + "e" + word[3:].lower()
            elif low == "cease-fire" or low == "cease-fires":
                word = (
                    word.replace("-", "").capitalize()
                    if word[0].isupper()
                    else word.replace("-", "")
                )
            else:
                parts = word.split("-")
                if (
                    all(p and p[0].isupper() for p in parts)
                    and len(parts) == 2
                    and any(country_name(p) for p in parts)
                    and not country_name(word)
                ):
                    out += [parts[0], "and", parts[1]]
                    word = ""
        if word:
            out.append(word)
        if tail:
            out.append(tail)
    quoted, inside = [], False
    for k, word in enumerate(out):
        if word in ('"',) or (word == "'" and not (k and out[k - 1].endswith("s") and not inside)):
            inside = not inside
        quoted.append(inside)
    return out, quoted


__all__ = ["Name", "Reading", "Sentence", "split_words", "words_of"]
