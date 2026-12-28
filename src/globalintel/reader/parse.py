"""Reads a headline as a sentence: what is told, who does it, to whom, where, and if it is real.

    from globalintel.reader.parse import Reader
    frames = Reader().read(["US launches military strike against Cuba"])[0]   # main frame first

The steps are in docs/reader.md. Everything runs here: rules, word tables, a small tagger and parser
(spaCy) and a small linear model that we trained ourselves (second.py). No service is called.
"""

from __future__ import annotations

import csv
import re
from collections.abc import Iterable
from dataclasses import dataclass, field, replace

from .frame import Frame
from .second import Second
from .sentence import AUX, MODAL, Name, Reading, Sentence
from .words import ROOT, TABLES, Lexicon, number, rows, words_of

LOCATIVE = {
    "in",
    "at",
    "near",
    "off",
    "across",
    "inside",
    "around",
    "along",
    "outside",
    "over",
    "throughout",
    "within",
    "on",
    "from",
    "through",
    "between",
    "into",
}
TOWARD = {
    "on",
    "against",
    "at",
    "into",
    "targeting",
    "with",
    "to",
    "towards",
    "toward",
    "for",
    "upon",
}
FORCE = {"attack", "clash", "threat", "military_move", "truce", "route_closed"}
TWO_SIDED = {"trade_deal", "diplomacy", "truce"}
CRIMEA = re.compile(r"\b(?:Crimea\w*|Kerch|Sevastopol|Simferopol)\b")
REAL = {"happened", "ongoing", "ended", "decided"}
OLD_YEAR = re.compile(r"\b(?:of|in|the|since) (?:1[89]\d\d|20[01]\d)\b")


@dataclass
class Sense:
    kind: str
    state: str
    subj: tuple[str, ...]
    obj: tuple[str, ...]
    near: tuple[str, ...]
    never: tuple[str, ...]
    weight: float
    row: int


@dataclass
class Clause:
    start: int
    end: int
    role: str  # main, next, side, reason, relative, source
    mark: str = ""  # the word that opens it


@dataclass
class Mention:
    """A word in the headline that can carry an event, with the sense that fits its surroundings."""

    start: int
    end: int
    verb: bool
    sense: Sense
    clause: int
    passive: bool = False
    subj: tuple[int, int] = (0, 0)
    obj: tuple[int, int] = (0, 0)
    group: int = 0  # first word of the verb group
    parts: list[tuple[str, int, int]] = field(default_factory=list)  # (preposition, from, to)
    state: str = "happened"
    points: float = 0.0
    chain: tuple[str, ...] = ()
    path: str = ""


@dataclass
class Draft:
    """What the rules alone make of the headline, before the second opinion."""

    sentence: Sentence
    mentions: list[Mention]
    clauses: list[Clause]
    frames: list[Frame]
    speaker: tuple[str, ...] = ()


class Reader:
    def __init__(self, second: bool = True) -> None:
        import spacy

        self.nlp = spacy.load("en_core_web_sm", exclude=["ner", "lemmatizer"])
        self.reading = Reading()
        self.verbs, self.nouns = Lexicon(), Lexicon()
        self.classes, self.operators = Lexicon(), {"v": Lexicon(), "n": Lexicon(), "a": Lexicon()}
        self.class_names = {"country", "politician", "group", "firm", "org"}
        for row in rows("classes.csv"):
            self.class_names.add(row["class"])
            for phrase in words_of(row["words"]):
                self.classes.put(phrase, row["class"])
        senses: dict[tuple[str, tuple[str, ...]], list[Sense]] = {}
        for n, row in enumerate(rows("senses.csv")):
            sense = Sense(
                row["kind"],
                row["state"],
                *(tuple(filter(None, row[c].split("|"))) for c in ("subj", "obj", "any", "none")),
                float(row["weight"]),
                n,
            )
            for phrase in words_of(row["words"]):
                for pos in ("v", "n") if row["pos"] in "xa" else row["pos"]:
                    senses.setdefault((pos, phrase), []).append(sense)
        for (pos, phrase), found in senses.items():
            (self.verbs if pos == "v" else self.nouns).put(phrase, found)
        for row in rows("operators.csv"):
            for phrase in words_of(row["words"]):
                self.operators[row["pos"]].put(phrase, row["effect"])
        for table in (self.verbs, self.nouns, self.classes, *self.operators.values()):
            table.ready()
        self.any_verb = Lexicon({first: list(found) for first, found in self.verbs.items()})
        for first, found in self.operators["v"].items():
            self.any_verb.setdefault(first, []).extend(found)
        self.goods = self.goods_words()
        self.sites = Lexicon()
        for row in rows("sites.csv"):
            for phrase in words_of(row["words"]):
                self.sites.put(phrase, row["site"])
        self.sites.ready()
        self.second = Second.load(TABLES / "second.npz") if second else None

    @staticmethod
    def goods_words() -> tuple[re.Pattern, list[tuple[str, re.Pattern]]]:
        with (ROOT / "data" / "goods_words.csv").open(encoding="utf-8", newline="") as f:
            table = [(r["commodity"], r["words"]) for r in csv.DictReader(f)]
        one = re.compile(r"\b(?:" + "|".join(w for _, w in table) + r")\b", re.IGNORECASE)
        return one, [(name, re.compile(rf"\b(?:{w})\b", re.IGNORECASE)) for name, w in table]

    # ------------------------------------------------------------ the public call

    def read(self, titles: list[str]) -> list[list[Frame]]:
        """The frames of each title, the main one first. Never empty: at least kind "other"."""
        return [self.second.judge(d) if self.second else d.frames for d in self.drafts(titles)]

    def drafts(self, titles: Iterable[str]) -> Iterable[Draft]:
        from spacy.tokens import Doc

        sentences = [self.reading.start(title) for title in titles]
        docs = self.nlp.pipe(
            (Doc(self.nlp.vocab, words=s.words or ["."]) for s in sentences), batch_size=128
        )
        for s, doc in zip(sentences, docs, strict=True):
            if not s.words:
                yield Draft(s, [], [], [Frame("other", "happened", confidence=0.0)])
                continue
            self.reading.finish(s, doc, self.any_verb, self.nouns)
            yield self.understand(s)

    def understand(self, s: Sentence) -> Draft:
        self.mark_classes(s)
        clauses = self.clauses(s)
        mentions = self.mentions(s, clauses)
        for m in mentions:
            self.weigh(s, clauses, m, mentions)
        for m in mentions:  # "rejects ceasefire plan" is about the ceasefire
            if m.verb and m.sense.kind == "diplomacy":
                own = self.operators["v"].at(s.forms, m.start)
                if (
                    own
                    and own[0][1] in ("deny", "plan", "decide", "end")
                    and any(
                        o.clause == m.clause
                        and m.obj[0] <= o.start < m.obj[1]
                        and o.sense.weight >= 5
                        and o.sense.kind != "diplomacy"
                        for o in mentions
                    )
                ):
                    m.points -= 2.5
        if any(m.sense.kind == "cyber" and m.sense.weight >= 5 for m in mentions):
            for m in mentions:  # "targeted its energy sector in a cyber attack"
                if m.sense.kind in ("attack", "threat"):
                    m.points -= 5
        mentions.sort(key=lambda m: (-m.points, m.start))
        if mentions and mentions[0].state == "denied" and not mentions[0].verb:
            first = mentions[0]  # "No data lost after cyber attack": the attack is the news
            same = next(
                (
                    m
                    for m in mentions[1:]
                    if m.sense.kind == first.sense.kind
                    and m.state in REAL
                    and m.clause != first.clause
                ),
                None,
            )
            if same:
                mentions.remove(same)
                mentions.insert(0, same)
        draft = Draft(s, mentions, clauses, [], self.speaker(s, clauses))
        draft.frames = self.frames(draft)
        return draft

    # ------------------------------------------------------------ classes of words

    def mark_classes(self, s: Sentence) -> None:
        n = len(s.words)
        s.cls = [set() for _ in range(n)]
        for i in range(n):
            for end, name in self.classes.at(s.forms, i):
                s.cls[end - 1].add(name)
                if end - i > 1:
                    s.cls[i].add(name)
        for name in s.names:
            add = {
                "country": ("country",),
                "nation": ("country",),
                "leader": ("country", "politician"),
                "group": ("country", "group"),
                "org": ("org",),
                "firm": ("firm",),
                "city": ("site", "city"),
                "region": ("country",),
                "route": ("route_thing",),
            }.get(name.type, ())
            s.cls[name.end - 1].update(add)
        s.lemmas = [" ".join(dict.fromkeys(f)) for f in s.forms]

    def has(
        self,
        s: Sentence,
        need: tuple[str, ...],
        spans: list[tuple[int, int]],
        skip: tuple[int, int] = (0, 0),
    ) -> bool:
        """Does one of the spans hold a word of these classes, or one of these very words?"""
        for item in need:
            if item in self.class_names:
                for a, b in spans:
                    for i in range(a, b):
                        if item in s.cls[i] and not skip[0] <= i < skip[1]:
                            return True
                continue
            if "+" in item:  # both must be there: "Russian diesel exports"
                if all(self.has(s, (part,), spans, skip) for part in item.split("+")):
                    return True
                continue
            phrase = item.split()
            size = len(phrase)
            for a, b in spans:
                for i in range(a, b - size + 1):
                    if (
                        phrase[0] in s.forms[i]
                        and not skip[0] <= i < skip[1]
                        and all(phrase[k] in s.forms[i + k] for k in range(1, size))
                    ):
                        return True
        return False

    # ------------------------------------------------------------ clauses

    def is_say(self, s: Sentence, i: int) -> bool:
        return s.tags[i] == "V" and any(e == "say" for _, e in self.operators["v"].at(s.forms, i))

    def clauses(self, s: Sentence) -> list[Clause]:
        n, tags = len(s.words), s.tags
        marks: list[tuple[int, int, str, str]] = []  # where it starts, words to skip, role, mark
        for i in range(1, n - 1):
            tag, low = tags[i], s.low[i]
            if tag == ":":
                if low in ("(", ")", "/"):
                    continue
                marks.append((i, 1, "next", low))
            elif tag == "S":
                marks.append((i, 1, "side", low))
            elif low == "over" and i > 1 and tags[i + 1] != "N" or low == "over" and i > 2:
                if number(s.low[i + 1]) is None:
                    marks.append((i, 1, "reason", low))
            elif (
                tag == "W"
                and low in ("that", "which", "who", "whose")
                and not self.is_say(s, i - 1)
            ):
                marks.append((i, 1, "relative", low))
            elif tag == "," and s.fine[i + 1] == "VBG" and s.low[i + 1] != "including":
                marks.append((i, 1, "partic", low))
            elif tag in (",", "C") and self.verb_soon(s, i + 1) and self.verb_before(s, i):
                marks.append(
                    (i, 1, "coord" if tags[i + 1] in ("V", "R", "X", "T") else "next", low)
                )
        out, start, role, mark = [], 0, "main", ""
        if tags[0] == "S" or (
            s.fine[0] in ("VBG",) and tags[0] == "V" and any(t == "," for t in tags)
        ):
            role, mark = "side", s.low[0]
        for i, skip, kind, low in marks:
            if i <= start:
                if i == start:
                    start, role, mark = i + skip, kind if role != "main" else role, low
                continue
            out.append(Clause(start, i, role, mark))
            start, role, mark = i + skip, kind, low
        out.append(Clause(start, n, role, mark))
        return self.roles(s, [c for c in out if c.end > c.start])

    def verb_soon(self, s: Sentence, i: int) -> bool:
        """A clause of its own starts here: a verb, or a short subject and then a verb."""
        for k in range(i, min(len(s.words), i + 6)):
            if s.tags[k] == "V":
                return s.fine[k] != "VBG" or k == i
            if s.tags[k] in (",", ":", "S", "P", "C", "W"):
                return False
        return False

    @staticmethod
    def verb_before(s: Sentence, i: int) -> bool:
        return any(t == "V" for t in s.tags[:i])

    def roles(self, s: Sentence, clauses: list[Clause]) -> list[Clause]:
        """Finds the clauses that only name the source, or only the topic."""
        if len(clauses) == 1:
            return clauses
        for n, c in enumerate(clauses):
            size = c.end - c.start
            has_verb = any(s.tags[i] == "V" for i in range(c.start, c.end))
            says = [i for i in range(c.start, c.end) if self.is_say(s, i)]
            last = n == len(clauses) - 1
            if (
                last
                and n
                and size <= 6
                and s.tags[c.end - 1] == "V"
                and {"warn", "fear", "hint", "hear", "suggest"} & set(s.forms[c.end - 1])
            ):
                says = [c.end - 1]  # "..., officials warn"
            if (
                last
                and n
                and says
                and size <= 9
                and c.end - says[-1] <= 2
                and c.role in ("next", "coord")
            ):
                c.role = "source"  # "..., Kuwait Foreign Ministry says"
            elif last and n and says and says[0] == c.start and size <= 8:
                c.role = "source"  # "..., say Russian authorities"
            elif (
                n
                and c.mark in (":", "-", "|", "–", "—", "•")
                and size <= 5
                and not has_verb
                and last
            ):
                c.role = "source"  # "...: finance minister"
            elif (
                n == 0
                and size <= 6
                and not has_verb
                and clauses[1].mark == ":"
                and clauses[1].role == "next"
            ):
                c.role = "topic"  # "Gulf war: ..."
        lead = next((c for c in clauses if c.role in ("main", "next", "coord")), None)
        if lead is None:
            lead = clauses[0]
        if lead.role != "main":
            lead.role = "main"
        first = clauses[0]
        if (
            first.role == "main"
            and clauses[1].role == "next"
            and clauses[1].mark == ":"
            and s.low[first.start] in ('"', "'")
            and self.first_verb(s, clauses[1]) >= 0
        ):
            first.role, clauses[1].role = "quote", "main"  # "...": Brazil condemns strikes
        if clauses[0].role == "topic" and clauses[1].role == "next":
            clauses[1].role = "main"
        return clauses

    def speaker(self, s: Sentence, clauses: list[Clause]) -> tuple[str, ...]:
        for c in clauses:
            if c.role == "source":
                codes = self.codes(s, c.start, c.end)
                if codes:
                    return codes[:1]
        return ()

    # ------------------------------------------------------------ mentions

    def mentions(self, s: Sentence, clauses: list[Clause]) -> list[Mention]:
        out: list[Mention] = []
        n = len(s.words)
        owner = [0] * n
        for k, c in enumerate(clauses):
            for i in range(c.start, c.end):
                owner[i] = k
        i = 0
        while i < n:
            name = s.name_at[i]
            if (
                name is not None
                and name.type not in ("route", "linked", "none")
                and name.end - i > 0
                and name.start == i
            ):
                found = self.nouns.at(s.forms, i) if name.type == "group" else []
                if not found:
                    i = name.end
                    continue
            m = self.mention(s, clauses, owner[i], i)
            if m is None:
                i += 1
                continue
            out.append(m)
            i = m.end if not m.verb else i + 1
        return out

    def mention(self, s: Sentence, clauses: list[Clause], own: int, i: int) -> Mention | None:
        clause = clauses[own]
        if s.tags[i] == "V":
            found = self.verbs.at(s.forms, i)
            if not found:
                return None
            args = self.verb_args(s, clauses, own, i)
            for end, senses in found:
                args.start, args.end = i, end
                for sense in senses:
                    if self.fits(s, sense, args):
                        args.sense = sense
                        return args
            return None
        found = [(e, v) for e, v in self.nouns.at(s.forms, i) if e <= clause.end]
        for end, senses in found:
            if (
                end - i == 1
                and end < clause.end
                and s.tags[end] == "N"
                and s.name_at[end] is None
                and s.tags[i] == "A"
                and self.nouns.at(s.forms, end)
            ):
                continue
            args = self.noun_args(s, clause, own, i, end)
            for sense in senses:
                if self.fits(s, sense, args):
                    args.sense = sense
                    return args
        return None

    def fits(self, s: Sentence, sense: Sense, m: Mention) -> bool:
        own = (m.start, m.end)
        everything = [(0, len(s.words))]
        if sense.never and self.has(s, sense.never, everything, own):
            return False
        if sense.near and not self.has(s, sense.near, everything, own):
            return False
        subj, obj = [m.subj], [m.obj]
        if m.verb and not self.has(s, sense.obj, obj):  # "respond to a missile threat"
            obj = [m.obj, *((a, b) for p, a, b in m.parts[:1] if p in ("to", "on", "at", "with"))]
        if m.verb and m.passive:
            subj = [(a, b) for p, a, b in m.parts if p in ("by", "in", "from")]
            obj = [m.subj]
        elif not m.verb:
            obj = [m.obj, *((a, b) for p, a, b in m.parts)]
            subj = [m.subj, *((a, b) for p, a, b in m.parts if p in ("by", "between"))]
        if sense.subj and not self.has(s, sense.subj, subj):
            return False
        return not sense.obj or self.has(s, sense.obj, obj, own if not m.verb else (0, 0))

    def noun_args(self, s: Sentence, clause: Clause, own: int, start: int, end: int) -> Mention:
        a = start
        while a > clause.start and s.tags[a - 1] in ("N", "A", "D", "G", "C", ",", "Q"):
            if s.tags[a - 1] in ("C", ",") and (a - 2 < clause.start or s.tags[a - 2] not in "NA"):
                break
            a -= 1
        while a < start and s.tags[a] in ("C", ",", "Q"):
            a += 1
        m = Mention(start, end, False, NOTHING, own, subj=(a, start), obj=(a, end), group=a)
        m.parts = self.phrases(s, end, clause.end)
        return m

    @staticmethod
    def phrases(s: Sentence, i: int, stop: int) -> list[tuple[str, int, int]]:
        """The prepositions after a word, each with its words, until the next full verb."""
        out = []
        while i < stop:
            tag = s.tags[i]
            if tag == "V" and s.fine[i] not in ("VBN", "VBG"):
                break
            if tag == "P" or (tag == "T" and i + 1 < stop and s.tags[i + 1] != "V"):
                k = i + 1
                while k < stop and s.tags[k] not in ("P", "V", "T", "S", ":", "W"):
                    k += 1
                out.append((s.low[i], i + 1, k))
                i = k
            else:
                i += 1
        return out

    def verb_args(self, s: Sentence, clauses: list[Clause], own: int, i: int) -> Mention:
        clause = clauses[own]
        g = i
        passive = False
        while g > clause.start:
            low, tag = s.low[g - 1], s.tags[g - 1]
            if tag in ("R", "X", "T") or low in AUX:
                if (s.forms[g - 1][-1] == "be" or low in ("get", "gets", "got")) and s.fine[i] in (
                    "VBN",
                    "VBD",
                ):
                    passive = True
                g -= 1
            else:
                break
        after = i + 1
        while after < clause.end and s.tags[after] in ("R", "Q", "X") and s.low[after] != "not":
            after += 1
        end = after
        while end < clause.end and s.tags[end] not in ("P", "V", "T", ":", "S", "W"):
            end += 1
        obj = (after, end)
        if s.low[i] not in AUX and not passive and self.is_past(s, i):
            empty = not any(s.tags[k] in ("N", "A") for k in range(after, end)) or s.tags[
                after : after + 1
            ] == [","]
            noun_follows = after < clause.end and not empty
            if (empty and not self.never_passive(s, i)) or (
                after < clause.end and s.low[after] == "by"
            ):
                passive = True
            elif noun_follows and s.fine[i] == "VBN" and s.deps[i] == "acl":
                passive = False
        subj = self.subject(s, clauses, own, g)
        m = Mention(i, i + 1, True, NOTHING, own, passive, subj, obj, g)
        m.parts = self.phrases(s, after, clause.end)
        return m

    @staticmethod
    def is_past(s: Sentence, i: int) -> bool:
        low = s.low[i]
        return low.endswith("ed") or low in PARTICIPLES

    @staticmethod
    def never_passive(s: Sentence, i: int) -> bool:
        return bool(INTRANSITIVE & set(s.forms[i]))

    def subject(self, s: Sentence, clauses: list[Clause], own: int, g: int) -> tuple[int, int]:
        """The first noun phrase of the clause. If there is none, that of the clause before."""
        clause = clauses[own]
        a = clause.start
        while a < g and s.tags[a] not in ("N", "A", "D"):
            a += 1
        for k in range(a, g):  # "Iran says rebels attack": the subject starts after "says"
            if self.is_say(s, k):
                b = k + 1
                while b < g and s.tags[b] not in ("N", "A", "D"):
                    b += 1
                if b < g:
                    a = b
        b = a
        while b < g and s.tags[b] in ("N", "A", "D", "G", "C", ",", "Q"):
            b += 1
        while b > a and s.tags[b - 1] in ("C", ","):
            b -= 1
        if b > a:
            return a, b
        if own and clause.role in ("coord", "partic", "relative", "side", "next"):
            before = clauses[own - 1]
            verb = next(
                (k for k in range(before.start, before.end) if s.tags[k] == "V"), before.end
            )
            if clause.role == "relative":
                b = before.end
                a = b
                while a > before.start and s.tags[a - 1] in ("N", "A", "D"):
                    a -= 1
                return a, b
            if clause.role != "next":
                return self.subject(s, clauses, own - 1, verb)
        return a, a

    # ------------------------------------------------------------ weight and state

    def first_verb(self, s: Sentence, clause: Clause) -> int:
        for i in range(clause.start, clause.end):
            if s.tags[i] == "V" and s.fine[i] != "VBG" and s.low[i] != "'s":
                k = i
                while k + 1 < clause.end and (s.low[k] in AUX) and s.tags[k + 1] in ("V", "R", "X"):
                    k += 1
                while k < clause.end and s.tags[k] != "V":
                    k += 1
                return k if k < clause.end else i
        return -1

    def inner(self, s: Sentence, clause: Clause, m: Mention) -> int:
        """Where the told part of the clause begins: "Iran says | talks may end"."""
        first = m.group if m.verb else m.start
        for i in range(first - 1, clause.start - 1, -1):
            if self.is_say(s, i):
                return i + 1
        return clause.start

    def operators_of(self, s: Sentence, clause: Clause, m: Mention) -> list[tuple[int, str, str]]:
        """The words that govern the event, nearest first: (where, effect, part of speech)."""
        out: list[tuple[int, str, str]] = []
        i = m.group - 1 if m.verb else m.start - 1
        while i >= clause.start:
            tag = s.tags[i]
            if tag == "V":
                found = self.operators["v"].at(s.forms, i)
                if found and s.low[i] not in ("'s",):
                    out.append((i, found[0][1], "v"))
                    if out[-1][1] == "say":
                        break
            elif tag in ("N", "A") and s.name_at[i] is None:
                table = self.operators["n" if tag == "N" else "a"]
                found = table.at(s.forms, i)
                near = m.start - i <= 6 and self.linked(s, i, m)
                if found and near:
                    out.append((i, found[0][1], tag.lower()))
                elif (
                    tag == "N" and near and i == m.start - 1 and self.operators["a"].at(s.forms, i)
                ):
                    out.append((i, self.operators["a"].at(s.forms, i)[0][1], "a"))
            elif tag == "D" and s.low[i] == "no" and m.start - i <= 5:
                out.append((i, "deny", "n"))
            elif tag == "X":
                out.append((i, "not", "x"))
            i -= 1
        if not m.verb and m.end < clause.end and s.tags[m.end] == "N" and s.name_at[m.end] is None:
            found = self.operators["n"].at(s.forms, m.end)  # "rate hike expectations"
            if found:
                out.insert(0, (m.end, found[0][1], "n"))
        return out

    @staticmethod
    def linked(s: Sentence, i: int, m: Mention) -> bool:
        """Do only small words stand between a noun such as "fear" and the event?"""
        if m.verb:
            return i + 1 < m.start and (
                s.tags[i + 1] in ("T", "W") or s.low[i + 1] in ("of", "that")
            )
        return all(
            s.tags[k] != "V" and (s.tags[k] != "P" or s.low[k] in LINKS)
            for k in range(i + 1, m.start)
        )

    def weigh(self, s: Sentence, clauses: list[Clause], m: Mention, all_: list[Mention]) -> None:
        clause = clauses[m.clause]
        points = m.sense.weight + ROLE.get(clause.role, 0.0)
        if clause.role == "side" and clause.mark in ("after", "following"):
            points += 0.8
        told = replace(clause, start=self.inner(s, clause, m))
        root = self.first_verb(s, told)
        chain = self.operators_of(s, clause, m)
        path = "noun"
        m.chain = tuple(e for _, e, _ in chain)
        if m.verb:
            if m.start == root:
                points += 3
                path = "root"
            elif root >= 0 and any(i <= root and kind == "v" for i, _, kind in chain):
                points += 2.5
                path = "below"
            else:
                path = "verb"
        elif root < 0:
            if any(s.tags[k] == "P" for k in range(told.start, m.start)):
                points -= 1.5
            points += 2 if "V" not in s.tags else 1 if clause.role == "main" else 0
            path = "alone"
        elif m.start < root:
            head = self.subject(s, clauses, m.clause, root)
            points += 1 if head[0] <= m.start < head[1] else -0.5
            if root == clause.end - 1 or s.tags[root + 1] not in ("N", "A", "D"):
                points += 1  # "talks fail", "ban lifted": the event is all there is
            path = "subject"
        else:
            v = max((i for i in range(told.start, m.start) if s.tags[i] == "V"), default=root)
            between = s.tags[v + 1 : m.start]
            points += 2.5 if "P" not in between else 0.5
            path = "object" if "P" not in between else "inner"
            if any(o.verb and o.start == v and o.sense.weight >= 4 for o in all_):
                points -= 2.5  # the verb tells more than its object does
        if (
            not m.verb
            and m.end < clause.end
            and s.tags[m.end] == "N"
            and s.name_at[m.end] is None
            and not self.operators["n"].at(s.forms, m.end)
        ):
            points -= 1.5  # "tariff nation", "flood victims": it only describes another noun
        if m.end - m.start > 1:
            points += 0.5
        if "react" in m.chain and m.sense.kind not in FORCE | {"cyber"}:
            points -= 3.0  # "accuses Trump of using tariffs": the words are the news
        if m.sense.kind in ("attack", "cyber") and m.sense.weight >= 5 and self.accused(s, m):
            points = max(points, 9.0)  # the accusation is only the way in which it is told
        m.points, m.path = points, path
        m.state, m.chain = self.state(s, clauses, clause, m, chain, root)

    def state(
        self,
        s: Sentence,
        clauses: list[Clause],
        clause: Clause,
        m: Mention,
        chain: list[tuple[int, str, str]],
        root: int,
    ) -> tuple[str, tuple[str, ...]]:
        state = m.sense.state or "happened"
        fixed = bool(m.sense.state)
        effects: list[str] = []
        if m.verb:
            state = self.tense(s, m.group, m.start, clause, state)
            if m.sense.kind in OFFICIAL:  # "mulls law", "blocks bill": the verb is both
                own = self.operators["v"].at(s.forms, m.start)
                if own and own[0][1] in ("plan", "decide", "deny", "delay"):
                    state = self.apply("happened", own[0][1], state, m)
                elif m.sense.kind == "supply" and BACK & set(s.forms[m.start]) and state in REAL:
                    state = "ended"  # what ends is the loss of output
        for i, effect, kind in chain:
            if effect == "not":
                if m.verb and i >= m.group:
                    continue
                state = "denied"
                continue
            effects.append(effect)
            if kind == "v" and effect not in ("say", "law"):
                g = i
                while g > clause.start and (
                    s.tags[g - 1] in ("R", "X", "T") or s.low[g - 1] in AUX
                ):
                    g -= 1
                mood = self.tense(s, g, i, clause, "happened")
            else:
                mood = "happened"
            state = self.apply(state, effect, mood, m)
            if effect == "react":
                break
        if not m.verb and m.path == "subject" and root >= 0:
            state = self.predicate(s, clause, m, root, state, effects)
        if not m.verb and m.path in ("object", "inner") and state in REAL and root >= 0:
            g = root  # "may complicate the plan", "likely to meet the target"
            while g > clause.start and (s.tags[g - 1] in ("R", "X", "T") or s.low[g - 1] in AUX):
                g -= 1
            if self.tense(s, g, root, clause, "") == "possible":
                state = "possible"
        if (
            m.verb
            and s.fine[m.start] == "VBG"
            and state in REAL
            and any(
                {"see", "expect", "predict"} & set(s.forms[k])
                for k, _, kind in chain
                if kind == "v"
            )
        ):
            state = "possible"  # "Goldman sees Brent easing"
        if state in REAL and any(
            "past" == e
            for k in range(m.end, clause.end)
            if s.tags[k] == "V"
            for _, e in self.operators["v"].at(s.forms, k)[:1]
        ):
            state = "past"  # "family hurt in airport attack returns home"
        for c in clauses:  # "... but will let it become law"
            if (
                c.role in ("coord", "next", "main")
                and any(
                    e == "law"
                    for k in range(c.start, c.end)
                    for _, e in self.operators["v"].at(s.forms, k)
                )
                and m.sense.kind in LEGAL
            ):
                state = "decided"
        if clause.mark == "if" and clause.role == "side" or s.low[clause.start] == "if":
            state = "possible"
        if fixed and m.sense.state in ("ended", "ongoing", "happened") and state in REAL:
            state = m.sense.state
        if s.question and state in REAL and clause.role in ("main", "next"):
            state = "possible"
        return state, tuple(effects)

    def tense(self, s: Sentence, g: int, i: int, clause: Clause, state: str) -> str:
        """The mood of a verb from the small words in front of it."""
        words = s.low[g:i]
        if g > clause.start and s.low[g - 1] == "likely" and "to" in words:
            return "possible"
        if any(s.tags[k] == "X" for k in range(g, i)):
            return "denied"
        for low in words:
            if low in ("could", "may", "might", "can", "would"):
                return "possible"
            if low in ("will", "shall", "must", "should", "'ll", "to"):
                return "planned"
        if s.fine[i] == "VBG" and any(
            w in ("is", "are", "'s", "'re", "still", "am") for w in words
        ):
            return "ongoing"
        return state

    @staticmethod
    def apply(state: str, effect: str, mood: str, m: Mention) -> str:
        """One governing word on the state so far. Only-said and only-planned win over done."""
        if effect in ("say", "law"):
            return state
        if effect == "react":
            return state
        if effect == "past":
            return "past" if state in REAL else state
        if effect == "do":
            return mood if mood != "happened" else state
        if effect == "decide":
            if mood == "denied" or state == "denied":
                return "denied"
            if mood in ("possible", "planned"):
                return mood
            return "decided" if state in ("happened", "planned", "decided", "ongoing") else state
        if effect == "plan":
            return (
                "denied"
                if mood == "denied"
                else ("possible" if state == "possible" else "planned")
                if state != "denied"
                else state
            )
        if effect == "threat":
            return "threatened"
        if effect == "possible":
            return "possible"
        if effect == "deny":
            return "denied" if mood in ("happened", "ongoing", "denied") else mood
        if effect == "delay":
            return "planned"
        if effect == "end":
            if state in ("denied", "planned", "possible", "threatened"):
                return state
            return "ended" if mood in ("happened", "ongoing") else mood
        return state

    def predicate(
        self, s: Sentence, clause: Clause, m: Mention, root: int, state: str, effects: list[str]
    ) -> str:
        """ "Ban lifted", "talks fail", "deal to boost trade": the verb after the event."""
        found = self.operators["v"].at(s.forms, root)
        if {"stay", "remain"} & set(s.forms[root]) and state in REAL:
            return "ongoing"
        g = root
        while g > clause.start and (s.tags[g - 1] in ("R", "X", "T") or s.low[g - 1] in AUX):
            g -= 1
        mood = self.tense(s, g, root, clause, "happened")
        passive = self.is_past(s, root)
        if found:
            effect = found[0][1]
            effects.append("/" + effect)
            if effect in ("end", "deny", "delay", "possible"):
                strong = (
                    passive
                    or self.never_passive(s, root)
                    or root + 1 >= clause.end
                    or s.tags[root + 1] in ("P", "S", ",", "R", ":")
                )
                if strong:
                    return self.apply(state, effect, mood, m)
            if effect in ("plan", "decide", "threat") and passive:
                return self.apply(state, effect, mood, m)
        if mood in ("denied", "possible") and state in REAL:
            return mood if not self.verbs.at(s.forms, root) or mood == "possible" else state
        if mood == "planned" and state in REAL and m.sense.kind not in ("disaster", "accident"):
            return "planned"
        if "be" in s.forms[root] and root + 1 < clause.end and "end" in s.forms[root + 1]:
            return "ended"
        return state

    # ------------------------------------------------------------ countries

    def codes(self, s: Sentence, a: int, b: int, types: set[str] | None = None) -> list[str]:
        out: list[str] = []
        for name in s.names:
            if (
                name.start >= a
                and name.end <= b
                and name.codes
                and name.type != "linked"
                and (types is None or name.type in types)
            ):
                out += [c for c in name.codes if c not in out]
        return out

    def frames(self, draft: Draft) -> list[Frame]:
        out: list[Frame] = []
        for m in draft.mentions:
            frame = self.frame(draft, m)
            if frame is None or any(f.kind == frame.kind for f in out):
                continue
            out.append(frame)
            if len(out) == 3:
                break
        if not out:
            out = [self.bare(draft, "other", "happened")]
        return out

    def bare(self, draft: Draft, kind: str, state: str) -> Frame:
        """A frame for a kind that no word in the headline carries: only the countries are known."""
        s = draft.sentence
        clause = next((c for c in draft.clauses if c.role == "main"), None)
        named = self.codes(s, 0, len(s.words))
        lead = self.codes(s, clause.start, clause.end) if clause else []
        first = lead[:1] or named[:1] or list(s.context[:1])
        actor, target, place = [], [], []
        if (s.musing or s.opinion) and state in REAL:
            state = "past"
        if kind in ("disaster", "accident", "outbreak", "price", "cyber"):
            place = named[:1] or list(s.context[:1])
        elif kind == "attack":
            actor, target = first, [c for c in named if c not in first][:1]
            place = target
        elif kind == "unrest":
            actor = place = first
        else:
            actor = first
            if kind in TWO_SIDED | {"sanction", "tariff", "trade_limit", "threat"}:
                target = [c for c in named if c not in first][:1]
        return self.make(draft, None, kind, state, actor, target, place)

    def frame(self, draft: Draft, m: Mention, kind: str = "", state: str = "") -> Frame | None:
        s = draft.sentence
        kind, state = kind or m.sense.kind, state or m.state
        kind, state = self.adjust(draft, m, kind, state)
        actor, target, place = self.sides(draft, m, kind)
        return self.make(draft, m, kind, state, actor, target, place) if s else None

    def adjust(self, draft: Draft, m: Mention, kind: str, state: str) -> tuple[str, str]:
        """Rules of the guide on what counts as what."""
        s = draft.sentence
        if kind == "attack" and state in ("planned", "threatened", "possible"):
            effects = [e.strip("/") for e in m.chain]
            state = "happened" if state == "threatened" or "threat" in effects else "possible"
            kind = "threat"
        elif (
            kind == "threat"
            and "warn" in s.forms[m.start]
            and any(p in ("of", "about", "over") for p, _, _ in m.parts)
            and not self.codes(s, *m.obj)[1:]
            and self.has(s, ("attack", "strike", "war", "invasion"), [x[1:] for x in m.parts])
        ):
            state = "possible"  # a warning that somebody else may attack
        elif kind == "diplomacy" and m.verb and state in REAL:
            a, b = self.codes(s, *m.subj), self.codes(s, *m.obj)
            if a and b and set(a) == set(b):
                kind = "politics"  # "Shah slams Gandhi": both are at home in one country
        elif (
            kind in LEGAL
            and m.verb
            and state in ("decided", "happened")
            and ONE_HOUSE.search(s.text)
        ):
            state = "planned"  # one house alone does not make a law
        elif kind == "clash" and state == "possible":
            kind = "threat"
        comment = (s.musing or s.opinion) and kind != "sanction"
        old = kind in ("attack", "clash", "truce", "disaster") and OLD_YEAR.search(s.text)
        if state in REAL and (comment or old):
            state = "past"
        return kind, state

    def sides(self, draft: Draft, m: Mention, kind: str) -> tuple[list, list, list]:
        s = draft.sentence
        clause = draft.clauses[m.clause]
        actor: list[str] = []
        target: list[str] = []
        place: list[str] = []
        own = self.codes(s, *m.subj)
        by = [c for p, a, b in m.parts if p == "by" for c in self.codes(s, a, b)]
        objects = self.codes(s, *m.obj) if m.verb else []
        toward = [c for p, a, b in m.parts if p in TOWARD for c in self.codes(s, a, b)]
        spots = self.spots(s, draft, m)
        ruler = self.governor(s, draft, m)
        everyone = self.codes(s, 0, len(s.words)) + [c for c in s.context]
        speaker = set(self.speaking(s, draft))
        if m.verb and not own and s.low[m.subj[0] : m.subj[1]] in PRONOUNS:
            own = self.speaking(s, draft)[:1]
            speaker.clear()
        accused = self.accused(s, m)
        if accused:
            speaker.clear()
        if m.verb and m.passive:
            target, actor = own, by
        elif m.verb:
            actor, target = own, objects or toward
        else:
            actor, target = self.noun_sides(s, m, kind, ruler)
            actor = by or actor
        if m.verb and DEFENDS & set(s.forms[m.start]) and kind == "attack":
            defender = own if not m.passive else by  # "Kuwait shoots down drones"
            others = [c for c in everyone if c not in defender]
            actor = [c for c in self.codes(s, *(m.subj if m.passive else m.obj)) if c in others][:1]
            return (
                actor or [c for c in others if c not in speaker][:1],
                defender[:1],
                (spots or defender)[:1],
            )
        if accused:
            target = [c for c in target if c not in accused] or [
                c for c in everyone if c not in accused
            ]
            actor = accused
        if kind in ("attack", "clash", "threat"):
            actor, target, place = self.force_sides(
                draft, m, kind, actor, target, spots, everyone, speaker, ruler
            )
        elif kind == "cyber":
            hitter = next(
                (
                    o
                    for o in draft.mentions
                    if o.verb
                    and o is not m
                    and o.sense.kind in ("attack", "threat")
                    and o.clause == m.clause
                ),
                None,
            )
            actor = (
                accused
                or (own if m.verb and not m.passive else [])
                or (self.codes(s, *hitter.subj) if hitter and not hitter.passive else [])
            )
            its = [c for c in self.speaking(s, draft) if {"its", "their", "his"} & set(s.low)]
            target = [
                c
                for c in its or toward + spots + (self.codes(s, *hitter.obj) if hitter else [])
                if c not in actor
            ] or [c for c in everyone if c not in actor]
            actor, target = actor[:1], target[:1]
            place = target
        elif kind in ("disaster", "accident", "outbreak", "price"):
            help_ = next((o for o in draft.mentions if o.sense.kind == "aid" and o.clause != m.clause), None)
            helped = self.codes(s, help_.end, len(s.words)) if help_ else []
            # "Brazil sends aid to Paraguay as floods kill 25": the floods are in Paraguay.
            place = self.where(s, clause, m, helped or list(s.context) + everyone)
            if kind == "price" and {
                "oil",
                "crude",
                "brent",
                "gold",
                "silver",
                "copper",
            } & self.word_set(s):
                place = spots[:1] or self.codes(s, *m.subj)[:1]  # a world price
            actor = target = []
        elif kind == "unrest":
            place = spots[:1] or self.where(s, clause, m, everyone)
            actor = own[:1] or place
            actor, target = (actor or place), []
            place = place or actor
        elif kind == "other":
            measured = m.sense.obj or self.has(s, ("measure",), [m.subj, m.obj])
            economy = "economy" in self.word_set(s) or (
                measured and self.has(s, ("measure",), [(0, len(s.words))])
            )
            if economy:
                place, actor, target = (list(s.context) + everyone)[:1], [], []
            else:
                actor, target = (own or everyone)[:1], []
        elif (
            kind == "route_closed"
            and "blockade" not in s.forms[m.end - 1]
            and (
                other := next(
                    (
                        o
                        for o in draft.mentions
                        if "blockade" in s.forms[o.end - 1] and o.sense.kind == kind and not o.verb
                    ),
                    None,
                )
            )
        ):
            return self.sides(draft, other, kind)
        elif kind == "route_closed":
            actor = [c for c in (ruler or actor or by) if c][:1]
            under = [
                x.codes[0]
                for x in s.names
                if x.end == m.start and x.type == "country" and x.codes[0] not in ("US", "GB", "EU")
            ]
            if under and "blockade" in s.forms[m.end - 1]:  # "the Iran blockade" is one of Iran
                actor = [c for c in [*speaker, *everyone] if c not in under][:1]
                target = under
            told = [c for c in objects + spots + toward + target if c not in actor][:1]
            if not told and "blockade" in self.word_set(s):
                told = [c for c in everyone if c not in actor][:1]
                actor = actor or [c for c in everyone if c not in told][:1]
            place = told or self.where(s, clause, m, everyone)
            target = [c for c in place if c not in actor]
            if not target:
                place = place or actor
        elif kind == "supply":
            place = spots[:1] or (own[:1] if self.has(s, ("goods_site",), [m.subj]) else [])
            actor = (own or ruler or everyone)[:1]
            target = [] if m.verb else target
            if place:
                actor = [c for c in actor if c not in place]
            target = []
        else:
            if m.verb and m.passive and not by and kind in ("politics", "policy", "central_bank"):
                actor = own
            actor = (ruler or actor or by)[: 2 if kind in TWO_SIDED else 1]
            target = [c for c in (target or objects or toward) if c not in actor]
            if not actor and kind not in ("aid",):
                actor = [c for c in everyone if c not in target][:1]
            if kind in TWO_SIDED and len(actor) > 1:
                target = target or actor[1:]
                actor = actor[:1]
            if not actor and kind in TWO_SIDED and len(target) > 1:
                actor, target = target[:1], target[1:]
            if not target and kind in TWO_SIDED | {"sanction", "tariff", "trade_limit", "aid"}:
                target = [c for c in everyone if c not in actor][:1]
            if kind == "military_move" and not target:
                target = [c for c in [*spots, *everyone] if c not in actor][:1]
            if kind in ("policy", "politics", "central_bank", "export_control"):
                target = []
            if kind == "diplomacy":
                target = self.blamed(draft, m, actor, target)
            if kind in ("military_move", "aid"):
                place = [c for c in spots if c not in actor][:1]
        return actor, target, place

    def spots(self, s: Sentence, draft: Draft, m: Mention) -> list[str]:
        """Countries behind "in", "near" and so on. "In a Houthi attack" is not a place."""
        out: list[str] = []
        for p, a, b in m.parts:
            if out:
                break  # the nearest place. It can be a list: "off Oman, Iraq and the UAE"
            if (
                p in LOCATIVE
                and p != "from"
                and not any(
                    not o.verb and o is not m and a <= o.start < b and o.sense.kind in FORCE
                    for o in draft.mentions
                )
            ):
                out += [c for c in self.codes(s, a, b) if c not in out]
        return out

    def accused(self, s: Sentence, m: Mention) -> list[str]:
        """In "Romania accuses Russia of attacking ships" the one who attacks is Russia."""
        for i in range(m.start - 1, -1, -1):
            if s.tags[i] == "V" and {"accuse", "blame", "fault"} & set(s.forms[i]):
                k = i + 1
                while k < m.start and s.tags[k] in ("N", "A", "D", "G"):
                    k += 1
                return self.codes(s, i, k)[:1]
        return []

    @staticmethod
    def word_set(s: Sentence) -> set[str]:
        return {f for forms in s.forms for f in forms}

    def speaking(self, s: Sentence, draft: Draft) -> list[str]:
        """Countries that are only named as the ones who say it."""
        out: list[str] = []
        for c in draft.clauses:
            if c.role == "source":
                out += self.codes(s, c.start, c.end)
            for i in range(c.start, c.end):
                if self.is_say(s, i):
                    out += self.codes(s, *self.subject(s, draft.clauses, draft.clauses.index(c), i))
                    break
        return out

    def governor(self, s: Sentence, draft: Draft, m: Mention) -> list[str]:
        """The countries of the subject of the verb that the event depends on."""
        clause = draft.clauses[m.clause]
        verb = next((i for i in range(m.group - 1, clause.start - 1, -1) if s.tags[i] == "V"), -1)
        if verb < 0:
            return []
        g = verb
        while g > clause.start and (s.tags[g - 1] in ("R", "X", "T") or s.low[g - 1] in AUX):
            g -= 1
        if self.is_past(s, verb) and verb + 1 < clause.end and s.low[verb + 1] == "by":
            return []
        return self.codes(s, *self.subject(s, draft.clauses, m.clause, g))

    def noun_sides(
        self, s: Sentence, m: Mention, kind: str, ruler: list[str]
    ) -> tuple[list[str], list[str]]:
        """ "Russian drone strikes on Kyiv", "Riyadh airport attack", "Iran sanctions"."""
        actor: list[str] = []
        target: list[str] = []
        names = [
            x for x in s.names if m.subj[0] <= x.start < m.end and x.codes and x.type != "linked"
        ]
        for name in names:
            owner = name.type in ("nation", "leader", "group") or (
                name.end < len(s.words) and s.tags[name.end] == "G"
            )
            hit = name.type == "city" or (
                name.end < m.start
                and self.has(s, ("site", "vehicle", "ship"), [(name.end, m.start)])
                and not self.has(s, ("weapon",), [(name.end, m.start)])
            )
            if (
                kind in ("sanction", "tariff", "trade_limit")
                and (ruler or name.type == "country")
                or kind in FORCE
                and hit
                and not (name.type == "nation" and actor)
                or kind in FORCE
                and name.type == "country"
                and ruler
                and not owner
                and ruler[0] not in name.codes
                and kind in ("attack", "threat")
                or actor
                and name.codes[0] not in actor
                and kind not in TWO_SIDED
            ):
                target += name.codes
            else:
                actor += name.codes
            if owner and name.type == "city":
                pass
        for p, a, b in m.parts:
            if p in TOWARD or (
                p in ("of", "between") and not (kind == "attack" and p == "between")
            ):
                target += [c for c in self.codes(s, a, b) if c not in target]
        if not actor and ruler:
            actor = ruler
        if kind in TWO_SIDED and len(actor) > 1:
            target = target + [c for c in actor[1:] if c not in target]
            actor = actor[:1]
        return actor, target

    def force_sides(
        self,
        draft: Draft,
        m: Mention,
        kind: str,
        actor: list[str],
        target: list[str],
        spots: list[str],
        everyone: list[str],
        speaker: set[str],
        ruler: list[str],
    ) -> tuple[list, list, list]:
        """Joins what every word about the same fighting tells: "19 killed in strikes in X"."""
        s = draft.sentence
        for o in draft.mentions:
            if o is m or o.sense.kind not in ("attack", "threat", "clash", "route_closed"):
                continue
            if o.verb:
                a = (
                    [c for p, x, y in o.parts if p == "by" for c in self.codes(s, x, y)]
                    if o.passive
                    else self.codes(s, *o.subj)
                )
                t = self.codes(s, *(o.subj if o.passive else o.obj))
            else:
                a, t = self.noun_sides(s, o, "attack", [])
            actor = actor or a
            target = target or [c for c in t if c not in actor]
            spots = spots or self.spots(s, draft, o)
        if (
            not target
            and m.verb
            and any(
                s.low[k] in ("it", "its")
                for p, x, y in [("", *m.obj), *m.parts]
                for k in range(x, y)
            )
        ):
            target = list(speaker)[:1]  # "Kuwait says drones were launched at it"
        source = [
            c
            for o in draft.mentions
            if o.sense.kind == "attack"
            for p, x, y in o.parts
            if p == "from"
            for c in self.codes(s, x, y)
        ]
        actor = actor or [c for c in source if c not in target]  # "launched from Iraq"
        if not actor and speaker and self.has(s, ("force",), [m.subj, m.obj]):
            actor = [c for c in speaker if c not in target and c not in spots]
        actor = actor[:1]
        target = list(dict.fromkeys(target))
        claims = actor and actor[0] in speaker
        if actor and target == actor and len(actor) == 1:
            others = [c for c in everyone if c not in actor and c not in speaker]
            target = others[:1] or (target if spots == target else [])
        if not target and kind != "threat" and spots:
            target = [c for c in spots if c not in actor] or spots
            if self.has(s, ("ship",), [(0, len(s.words))]) and not self.codes(s, *m.obj):
                target = []
        if not target:
            rest = [c for c in everyone if c not in actor and c not in speaker and c not in spots]
            target = rest[:1] if actor else []
        if kind == "clash" and not target:
            target = [c for c in everyone if c not in actor][:1]
        target = target[:3]
        place = [c for c in spots if c not in speaker or c in target or not claims] or target
        place = place[:3] if kind != "threat" else []
        if CRIMEA.search(s.text) and actor == ["UA"]:
            target, place = ["RU"], ["UA"]
        return actor, target, place

    def where(self, s: Sentence, clause: Clause, m: Mention, everyone: list[str]) -> list[str]:
        """The place of something that has no attacker: in the same phrase, then the clause, then
        anywhere in the headline."""
        for p, a, b in m.parts:
            if p in LOCATIVE or p in ("of", "to"):
                found = self.codes(s, a, b)
                if found:
                    return found[:1]
        for a, b in (m.subj, m.obj, (clause.start, clause.end)):
            found = self.codes(s, a, b)
            if found:
                return found[:1]
        return everyone[:1]

    def blamed(self, draft: Draft, m: Mention, actor: list[str], target: list[str]) -> list[str]:
        """Who is condemned: for "condemns US strikes on Cuba" the US, not Cuba."""
        s = draft.sentence
        for o in draft.mentions:
            if (
                o is not m
                and o.sense.kind in ("attack", "threat", "sanction", "tariff")
                and o.start > m.start
            ):
                doer, _, _ = (
                    self.force_sides(
                        draft, o, "attack", *self.noun_sides(s, o, "attack", []), [], [], set(), []
                    )
                    if not o.verb
                    else (self.codes(s, *o.subj), [], [])
                )
                doer = [c for c in doer if c not in actor]
                if doer:
                    return doer[:1]
        return target[:1]

    # ------------------------------------------------------------ the frame

    def make(
        self,
        draft: Draft,
        m: Mention | None,
        kind: str,
        state: str,
        actor: list[str],
        target: list[str],
        place: list[str],
    ) -> Frame:
        s = draft.sentence
        route = next((x.extra for x in s.names if x.type == "route"), "")
        firms = tuple(
            dict.fromkeys(
                t
                for x in s.names
                if x.extra and x.type not in ("route", "linked")
                for t in x.extra.split()
            )
        )
        goods: tuple[str, ...] = ()
        if self.goods[0].search(s.text):
            goods = tuple(name for name, pattern in self.goods[1] if pattern.search(s.text))
        site = ""
        for i in range(len(s.words)):
            found = self.sites.at(s.forms, i)
            if found and (not site or found[0][1] != "ship"):
                site = str(found[0][1])
                if site != "city":
                    break
        return Frame(
            kind,
            state,
            tuple(sorted(set(actor))),
            tuple(sorted(set(target))),
            tuple(sorted(set(place))),
            goods,
            site,
            route,
            firms,
            dead(s),
            rate(s) if kind in ("tariff", "central_bank", "trade_deal") else None,
            0.5,
            " ".join(s.words[m.start : m.end]) if m else "",
        )


NOTHING = Sense("", "", (), (), (), (), 0.0, -1)
ROLE = {
    "main": 0.0,
    "next": -1.5,
    "coord": -1.0,
    "side": -4.0,
    "reason": -2.5,
    "relative": -3.0,
    "source": -8.0,
    "quote": -2.0,
    "topic": -1.5,
    "partic": -2.5,
}
OFFICIAL = {
    "policy",
    "export_control",
    "tariff",
    "sanction",
    "trade_limit",
    "trade_deal",
    "central_bank",
    "supply",
    "aid",
    "other",
}
LEGAL = {"policy", "export_control", "tariff", "sanction", "trade_limit"}
PARTICIPLES = {
    "hit",
    "struck",
    "shot",
    "sunk",
    "cut",
    "shut",
    "held",
    "found",
    "sent",
    "sold",
    "put",
    "set",
    "hurt",
    "seen",
    "taken",
    "given",
    "frozen",
    "stolen",
    "broken",
    "slain",
    "torn",
    "blown",
    "driven",
    "thrown",
    "made",
    "lost",
    "won",
    "left",
    "kept",
    "sworn",
}
INTRANSITIVE = {
    "die",
    "fall",
    "rise",
    "collapse",
    "explode",
    "sink",
    "erupt",
    "resign",
    "protest",
    "rally",
    "crash",
    "clash",
    "surge",
    "soar",
    "drop",
    "plunge",
    "slump",
    "jump",
    "climb",
    "march",
    "expire",
    "fail",
    "arrive",
    "retaliate",
    "respond",
    "gain",
    "slip",
    "tumble",
    "slide",
    "ease",
    "resume",
    "end",
    "retreat",
    "escape",
    "stall",
    "recover",
    "vanish",
    "agree",
    "vow",
    "warn",
    "decline",
    "withdraw",
    "edge",
    "dip",
    "rebound",
    "vote",
    "meet",
    "accuse",
    "walk",
    "capsize",
    "derail",
    "collide",
    "happen",
    "begin",
    "start",
}
DEAD_AFTER = {"kill", "dead", "die", "death", "claim", "leave", "drown", "perish", "slay"}
ONE_HOUSE = re.compile(
    r"^(?!.*\b(?:Congress|both houses|into law)\b).*\b(?:US House|House (?:votes|passes|"
    r"approves|backs|clears)|Senate|[Cc]ommittee|[Ll]ower [Hh]ouse|Bundestag|Lok Sabha)\b"
)
PRONOUNS = (["it"], ["he"], ["she"], ["they"], ["we"], ["i"])
DEFENDS = {
    "respond",
    "intercept",
    "repel",
    "down",
    "foil",
    "thwart",
    "counter",
    "neutralise",
    "neutralize",
}
BACK = {"resume", "restart", "recover", "restore", "reopen", "rebound"}
LINKS = {"of", "over", "about", "for", "on", "to", "against", "from", "at"}
PER_CENT = re.compile(r"(\d+(?:\.\d+)?)\s*(?:%|per ?cent|pct|pc\b)", re.IGNORECASE)


def dead(s: Sentence) -> int | None:
    """How many died: "kills 28", "19 terrorists killed", "death toll climbs to 50"."""
    n = len(s.words)
    for i in range(n):
        forms = s.forms[i]
        if not (
            {"kill", "dead", "die", "death", "drown", "perish"} & set(forms)
            or (
                {"claim", "leave"} & set(forms)
                and {"dead", "life"} & {f for k in range(i, min(n, i + 6)) for f in s.forms[k]}
            )
        ):
            continue
        toll = "death" in forms
        order = [*range(i + 1, min(n, i + 6 + 4 * toll)), *range(i - 1, max(-1, i - 7), -1)]
        if ({"dead", "die"} & set(forms)) or (
            "kill" in forms and (i + 1 >= n or s.tags[i + 1] in ("P", ",", "C", ":", "S", "R"))
        ):
            order = [*range(i - 1, max(-1, i - 7), -1), *range(i + 1, min(n, i + 5))]
        best = None
        for k in order:
            if k > i and s.tags[k] in (",", ":", "S", "C") and not toll and best is None:
                continue
            value = number(s.low[k])
            if value is None or not value.is_integer() or 1900 <= value <= 2100:
                continue
            nearby = {f for j in range(k + 1, min(n, k + 3)) for f in s.forms[j]}
            if nearby & {
                "injure",
                "wound",
                "hurt",
                "rescue",
                "%",
                "percent",
                "year",
                "day",
                "hour",
                "miss",
                "missing",
                "billion",
                "million",
                "month",
                "week",
                "airstrike",
                "drone",
                "missile",
                "other",
            } and not nearby & {"kill", "dead", "die"}:
                continue
            best = int(value)
            if best == 200 and s.low[k] == "hundreds":
                best = 200
            break
        if best is not None:
            return best
    return None


def rate(s: Sentence) -> float | None:
    found = PER_CENT.findall(s.text)
    return float(found[0]) if found else None


__all__ = ["MODAL", "Draft", "Mention", "Name", "Reader"]
