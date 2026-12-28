"""Word tables of the reader and the small tools that look words up: base forms, names, classes.

All tables are plain files in data/reader. Nothing here calls the network.
"""

from __future__ import annotations

import csv
import re
from functools import lru_cache
from pathlib import Path

from .. import places

ROOT = Path(__file__).resolve().parents[3]
TABLES = ROOT / "data" / "reader"
IRREGULAR = {
    "struck": "strike",
    "stricken": "strike",
    "hit": "hit",
    "shot": "shoot",
    "sank": "sink",
    "sunk": "sink",
    "fell": "fall",
    "fallen": "fall",
    "rose": "rise",
    "risen": "rise",
    "said": "say",
    "told": "tell",
    "held": "hold",
    "kept": "keep",
    "left": "leave",
    "cut": "cut",
    "shut": "shut",
    "set": "set",
    "let": "let",
    "put": "put",
    "won": "win",
    "lost": "lose",
    "met": "meet",
    "made": "make",
    "took": "take",
    "taken": "take",
    "gave": "give",
    "given": "give",
    "went": "go",
    "gone": "go",
    "came": "come",
    "began": "begin",
    "begun": "begin",
    "broke": "break",
    "broken": "break",
    "blew": "blow",
    "blown": "blow",
    "flew": "fly",
    "flown": "fly",
    "froze": "freeze",
    "frozen": "freeze",
    "grew": "grow",
    "grown": "grow",
    "shrank": "shrink",
    "shrunk": "shrink",
    "saw": "see",
    "seen": "see",
    "sent": "send",
    "sold": "sell",
    "bought": "buy",
    "sought": "seek",
    "slain": "slay",
    "slew": "slay",
    "stood": "stand",
    "swept": "sweep",
    "swore": "swear",
    "sworn": "swear",
    "withdrew": "withdraw",
    "withdrawn": "withdraw",
    "withstood": "withstand",
    "wrote": "write",
    "written": "write",
    "overthrew": "overthrow",
    "overthrown": "overthrow",
    "led": "lead",
    "fought": "fight",
    "found": "find",
    "burnt": "burn",
    "died": "die",
    "dies": "die",
    "dying": "die",
    "lay": "lie",
    "laid": "lay",
    "paid": "pay",
    "drew": "draw",
    "drawn": "draw",
    "drove": "drive",
    "driven": "drive",
    "ate": "eat",
    "spoke": "speak",
    "spoken": "speak",
    "stole": "steal",
    "stolen": "steal",
    "threw": "throw",
    "thrown": "throw",
    "chose": "choose",
    "hurt": "hurt",
    "spread": "spread",
    "burst": "burst",
    "cast": "cast",
    "ran": "run",
    "overran": "overrun",
    "slid": "slide",
    "bled": "bleed",
    "leapt": "leap",
    "dealt": "deal",
    "felt": "feel",
    "swung": "swing",
    "clung": "cling",
    "bid": "bid",
    "quit": "quit",
    "was": "be",
    "were": "be",
    "is": "be",
    "are": "be",
    "been": "be",
    "being": "be",
    "am": "be",
    "has": "have",
    "had": "have",
    "having": "have",
    "did": "do",
    "does": "do",
    "done": "do",
    "becomes": "become",
    "became": "become",
    "mice": "mouse",
    "men": "man",
    "women": "woman",
    "children": "child",
    "people": "people",
    "lives": "life",
    "crises": "crisis",
    "refineries": "refinery",
    "countries": "country",
    "gunmen": "gunman",
    "policemen": "policeman",
    "fishermen": "fisherman",
    "servicemen": "serviceman",
    "militiamen": "militiaman",
    "bus": "bus",
    "buses": "bus",
    "gas": "gas",
    "crisis": "crisis",
    "gases": "gas",
    "troops": "troop",
    "talks": "talk",
    "tariffs": "tariff",
    "lying": "lie",
    "tying": "tie",
    "ties": "tie",
    "tied": "tie",
    "virus": "virus",
    "viruses": "virus",
    "series": "series",
    "vetoes": "veto",
    "species": "species",
    "halves": "half",
    "thieves": "thief",
    "gdp": "gdp",
    "measles": "measles",
    "economics": "economics",
    "politics": "politics",
    "us": "us",
    "arms": "arms",
    "goods": "goods",
    "supplies": "supply",
    "census": "census",
    "focus": "focus",
    "wounded": "wound",
    "bound": "bound",
    "need": "need",
    "fed": "fed",
    "injured": "injure",
    "news": "news",
    "savings": "savings",
    "airstrikes": "airstrike",
    "sanctions": "sanction",
    "duties": "duty",
    "axe": "axe",
    "axes": "axe",
    "axed": "axe",
}
VOWELS = "aeiou"


def base_forms(word: str) -> tuple[str, ...]:
    """Every base form that a small-letter word can have, the word itself first."""
    if word in IRREGULAR:
        return (word, IRREGULAR[word]) if IRREGULAR[word] != word else (word,)
    out = [word]
    n = len(word)
    if n > 3 and word.endswith("s") and not word.endswith(("ss", "us", "is")):
        out.append(word[:-1])
        if word.endswith("ies"):
            out.append(word[:-3] + "y")
        elif word.endswith(("ches", "shes", "sses", "xes", "zes", "oes")):
            out.append(word[:-2])
    for end in ("ed", "ing"):
        if n > len(end) + 2 and word.endswith(end):
            stem = word[: -len(end)]
            if not any(c in VOWELS + "y" for c in stem):
                continue
            out += [stem, stem + "e"]
            if len(stem) > 2 and stem[-1] == stem[-2]:
                out.append(stem[:-1])
            if end == "ed" and stem.endswith("i"):
                out.append(stem[:-1] + "y")
    return tuple(out)


def rows(name: str) -> list[dict[str, str]]:
    with (TABLES / name).open(encoding="utf-8", newline="") as f:
        return list(csv.DictReader(line for line in f if not line.startswith("#")))


def words_of(cell: str) -> list[tuple[str, ...]]:
    return [tuple(w.split()) for w in cell.split("|") if w]


class Lexicon(dict):
    """First word -> [(all words, value)], longest first. Finds phrases in a row of base forms."""

    def put(self, phrase: tuple[str, ...], value: object) -> None:
        self.setdefault(phrase[0], []).append((phrase, value))

    def ready(self) -> Lexicon:
        for found in self.values():
            found.sort(key=lambda entry: -len(entry[0]))
        return self

    def at(self, forms: list[tuple[str, ...]], i: int) -> list[tuple[int, object]]:
        """(end, value) of each phrase that starts at i, longest first."""
        out, n = [], len(forms)
        for form in forms[i]:
            for phrase, value in self.get(form, ()):
                end = i + len(phrase)
                if end <= n and all(phrase[k] in forms[i + k] for k in range(1, len(phrase))):
                    out.append((end, value))
        if len(out) > 1:
            out.sort(key=lambda found: -found[0])
        return out


ADJECTIVE = re.compile(
    r"(?:[a-z](?:ian|ean|ese|ish|ani|aqi|abi|udi|iti|aeli|eni|uwaiti|assian|gali|stani|ari)s?|"
    r"French|Dutch|Swiss|Greek|Thai|Czech|Afghan|Omani|Cuban|Mexican|American|African|German|"
    r"Kazakh|Uzbek|Turkmen|Tajik|Kyrgyz|Icelandic|Filipino|Nepali|Moroccan|Turkish|Welsh|Swede|"
    r"Kosovar|Bahraini|Emirati|Qatari|Yemeni|Iraqi|Israeli|Saudi|Kiwi)s?$"
)


@lru_cache(maxsize=50_000)
def country_name(text: str) -> str:
    """The code if the text is one name of a country in places.py, otherwise nothing."""
    for code, pattern in places.NAMES.items():
        if pattern.fullmatch(text):
            return code
    return ""


@lru_cache(maxsize=50_000)
def is_adjective(text: str) -> bool:
    return bool(ADJECTIVE.search(text))


def number(word: str) -> float | None:
    """The value of "28", "1,400", "six" or "dozens" (as 24), or nothing."""
    if word in NUMBERS:
        return NUMBERS[word]
    plain = word.replace(",", "")
    try:
        return float(plain) if re.fullmatch(r"\d+(?:\.\d+)?", plain) else None
    except ValueError:
        return None


NUMBERS = {
    w: float(n)
    for n, w in enumerate(
        [
            "zero",
            "one",
            "two",
            "three",
            "four",
            "five",
            "six",
            "seven",
            "eight",
            "nine",
            "ten",
            "eleven",
            "twelve",
            "thirteen",
            "fourteen",
            "fifteen",
            "sixteen",
            "seventeen",
            "eighteen",
            "nineteen",
            "twenty",
        ]
    )
} | {
    "thirty": 30.0,
    "forty": 40.0,
    "fifty": 50.0,
    "dozen": 12.0,
    "dozens": 24.0,
    "hundreds": 200.0,
    "scores": 40.0,
    "hundred": 100.0,
}
