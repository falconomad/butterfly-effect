"""What news says about one named company: a fine, a hack, a ban, a lawsuit. See docs/scorecard.md.

Only headlines in English that name the company as the one it happens to. Several must say the same.
A fine or settlement with a stated amount has a size: that amount against the sales of a year. For
everything else only the direction is known. It is shown with the company and never counted."""

from __future__ import annotations

import csv
import re
from pathlib import Path
from statistics import median

BRANDS = Path(__file__).resolve().parents[2] / "data" / "brand_names.csv"
SAME = 2            # so many headlines must tell the same thing
PART = 0.2          # and this part of the headlines that name the company
SPREAD = 5          # years over which a one-off cost is spread, to compare it with yearly effects
NEAR = 0.2          # amounts this close to the middle one are the same amount

AMOUNT = r"(?:US)?\$\s?(?P<n>\d[\d,]*(?:\.\d+)?)[\s-]?(?P<unit>billion|million|bn|mn|b|m)\b"
MONEY = re.compile(AMOUNT, re.IGNORECASE)
_BREACH = r"(?:cyber[- ]?(?:attack|incident|breach|event)\w*|data breach\w*|ransomware|hack(?:ed|ers?|ing)?|breach\w*)"
_AGENT = (r"(?:courts?|judge|jury|regulators?|watchdog|commission|EU|European Union|FTC|SEC|DOJ|FCC|CMA|Ofcom"
          r"|authority|agency|ministry|government|attorneys?[- ]general|AGs?|states?|senators?|prosecutors?|police"
          r"|Netherlands|India|China|Russia|France|Italy|Germany|UK|Australia|Brazil|Turkey|Turkiye|Indonesia"
          r"|Japan|Korea|Canada|Spain|US|Congress|House|Senate|parliament)")
_COURT = r"courts?|judge|regulators?|watchdog|UK|EU|FTC|CMA|commission|government|ministry"
RULES = [  # (kind, why, forms); X stands for the company
    ("fine", "It pays a fine or settlement", (
        r"\bX(?:'s \w+)? (?:is |was |has been |gets? |been )?(?:fined|penali[sz]ed|hit with .{0,40}(?:fine|penalty))",
        r"\b(?:fines?|fined|penali[sz]es?) (?:\w+ )?X\b",
        (r"\bX (?:has )?(?:agree[sd]? to|to|will|must|ordered to) (?:pay|settle)\b(?=.*\b(?:settle\w*|fine|penalty"
        r"|damages|case|lawsuit|claims?|suit|allegations?|FTC|SEC|DOJ)\b)"),
        r"\bX (?:has )?agree[sd]? to (?:a )?[^ ]+ (?:billion|million) .{0,30}settlement",
        r"\bX (?:[\w-]+ ){0,3}settlement\b", r"\bfine (?:on|against|for) X\b")),
    ("hack", "Hackers reached its systems or data", (
        (rf"\bX(?:'s)? .{{0,45}}\b(?:hit|suffer\w*|confirm\w*|reveal\w*|disclos\w*|report\w*|say\w*|admit\w*|blam\w*"
        rf"|investigat\w*|after|in|by)\b.{{0,40}}\b{_BREACH}"),
        r"\bX (?:was |is |has been |been |system |systems )?(?:hacked|breached|cyber[- ]?attack|data breach)",
        rf"\b(?:hackers?|{_BREACH})\b.{{0,40}}\b(?:hits?|breach\w*|stole|steals?|on|at|against|target\w*|affect\w*)\b.{{0,15}}\bX\b")),
    ("ban", "It may not sell or run something", (
        rf"\b{_AGENT}\b.{{0,25}}\b(?:bans?|blocks?|bars?|halts?|suspends?)\b.{{0,40}}\bX\b",
        rf"\b(?:{_COURT})\b.{{0,25}}\borders?\b.{{0,40}}\bX\b.{{0,15}}\bto\b",
        rf"\b(?:{_COURT})\b.{{0,25}}\borders? .{{0,20}}\bhalt\b.{{0,10}}\bX\b",
        r"\bX(?:'s)? .{0,40}\b(?:banned|barred|blocked) (?:in|from|by)\b",
        r"\bX loses?\b.{0,60}\b(?:court|appeal|case|bid|fight|ruling)\b")),
    ("probe", "It is sued or investigated", (
        r"\bsu(?:e|es|ed|ing) .{0,40}\bX\b", r"\bX (?:is |was |has been )?(?:sued|faces? .{0,30}(?:lawsuit|probe|charges))",
        r"\b(?:probes?|investigat\w+|lawsuits? (?:against|over)|subpoenas?)\b.{0,30}\bX\b",
        r"\bX\b.{0,25}\b(?:probe|investigation) (?:widens?|expands?|opened|launched|by)\b",
        r"\b(?:expands?|widens?|opens?|launch(?:es)?) .{0,30}\bX\b.{0,40}\bprobe")),
]
NOT_SO = re.compile(
    r"\b(?:could|may|might|would|if|threat\w*|warns?|faces? up to|up to|seeks?|looks? to|plans? to|demands?|wants?|urged?|calls? (?:for|to)"
    r"|overturn\w*|annul\w*|dismiss\w*|drops?|dropped|wins?|won|scraps?|rejects?|clears?|cleared|denies|avoids?|rumou?r\w*"
    r"|alleg\w+ that|years? ago|largest|biggest|list of|used to|tool|protect\w*|prevent\w*|researchers?|unblock\w*|vs|clos(?:e|es|ed) .{0,15}(?:probe|investigation)|(?:was|were|is|are)(?:n't| not)|strikes)\b|(?:Facebook|Instagram|WhatsApp|YouTube) (?:posts?|video|message|group|page)|\?",
    re.IGNORECASE)
# The company does it itself, or is only the place where it is said.
OTHERS = r"\bX (?:sues?|blocks?|bans?|investigat\w+|warns?|researchers?|finds?|helps?|appeals?|fires?|fix(?:es|ed)|patch(?:es|ed))\b"


def names(tickers: dict[str, str]) -> dict[str, str]:
    """Name in a headline -> ticker. Brands are added to the names of the companies."""
    with BRANDS.open(encoding="utf-8", newline="") as file:
        return tickers | {row["brand"]: row["ticker"] for row in csv.DictReader(file)}


def dollars(title: str) -> float | None:
    """The one amount in dollars in a headline, in millions. None if there is none or more than one."""
    found = {float(m["n"].replace(",", "")) * (1000 if m["unit"][0] in "bB" else 1) for m in MONEY.finditer(title)}
    return found.pop() if len(found) == 1 else None


def of_title(title: str, known: dict[str, str], pattern: re.Pattern) -> dict[str, str]:
    """ticker -> kind of what happens to the company in this headline."""
    out: dict[str, str] = {}
    for name in dict.fromkeys(m[0] for m in pattern.finditer(title)):
        if known[name] in out or NOT_SO.search(title):
            continue
        text = re.sub(rf"\b{re.escape(name)}\b", "\u25a0", title)
        if _OTHERS.search(text):
            continue
        kind = next((kind for kind, _, forms in _RULES if any(f.search(text) for f in forms)), None)
        if kind:
            out[known[name]] = kind
    return out


def _form(rule: str) -> re.Pattern:
    """X becomes a sign that is no letter, so the word limits around it are looked up by hand."""
    return re.compile(rule.replace(r"\bX\b", "\u25a0").replace(r"\bX", "\u25a0").replace(r"X\b", "\u25a0")
                      .replace("X", "\u25a0"), re.IGNORECASE)


_RULES = [(kind, why, [_form(f) for f in forms]) for kind, why, forms in RULES]
_OTHERS = _form(OTHERS)
WHY = {kind: why for kind, why, _ in RULES}


def read(titles: list[str], known: dict[str, str], pattern: re.Pattern) -> list[dict]:
    """What the headlines on one event say about companies: ticker, kind, why, amount, headline."""
    naming: dict[str, list[str]] = {}
    told: dict[tuple[str, str], list[str]] = {}
    for title in titles:
        for ticker in {known[m[0]] for m in pattern.finditer(title)}:
            naming.setdefault(ticker, []).append(title)
        for ticker, kind in of_title(title, known, pattern).items():
            told.setdefault((ticker, kind), []).append(title)
    out = []
    for (ticker, kind), said in sorted(told.items(), key=lambda t: (t[0][1] != "fine", -len(t[1]), t[0])):
        if len(said) < SAME or len(said) < PART * len(naming[ticker]) or any(o["ticker"] == ticker for o in out):
            continue
        amount = None
        if kind == "fine" and (stated := [d for t in said if (d := dollars(t))]):
            middle = median(stated)
            close = [d for d in stated if abs(d - middle) <= NEAR * middle]
            amount = middle if len(close) >= max(SAME, len(stated) / 2) else None
        out.append({"ticker": ticker, "kind": kind, "why": WHY[kind], "headlines": len(said),
                    "amount_musd": round(amount, 1) if amount else None, "headline": said[0]})
    return out


def cost_pct(amount_musd: float, sales_usd: float) -> list[float]:
    """A stated one-off cost as percent of a year's sales: low, middle and high.

    Every other size in the score is per year. So the middle spreads the cost over SPREAD years, the
    low over twice as many, and the high puts it in one year. The spread is our choice."""
    whole = 100 * amount_musd * 1e6 / sales_usd
    return [whole / (2 * SPREAD), whole / SPREAD, whole]


def finder(known: dict[str, str]) -> re.Pattern:
    longest = sorted(known, key=len, reverse=True)
    return re.compile(r"(?<![\w-])(?:" + "|".join(map(re.escape, longest)) + r")(?![\w-])")
