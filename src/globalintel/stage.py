"""How far a measure has come: proposed, announced, passed, signed, in force, paused, ended, refused.

A proposal must never look like a law. So each headline is read by fixed wording, the headlines of an
event vote, and when two stages have the same number of votes the earlier one wins. The headline that
shows the stage is named. No stage is given where no wording states one. How good it is: study/stage.
"""

from __future__ import annotations

import re
from collections import Counter

MEASURES = frozenset({"tariff", "sanctions", "export_control", "trade_agreement", "regulation",
                      "economic_policy"})
# Subjects that are often no measure at all. There only headlines that name one are read.
SOMETIMES = frozenset({"technology", "resource_disruption", "politics"})
STAGES = {  # from the weakest to the strongest claim. The order settles a tie
    "proposed": "Somebody proposes, drafts, weighs or asks for it. Nothing is decided",
    "announced": "The side that decides says that it will do it",
    "refused": "It was rejected, vetoed or voted down",
    "passed": "A parliament, a government or the two sides agreed. Something is still missing",
    "enacted": "Signed or finally decided. It can take effect later",
    "in_force": "It applies now",
    "paused": "It is suspended or delayed",
    "ended": "It was lifted, struck down or has run out",
}
OPEN = frozenset({"proposed", "announced", "refused"})  # nothing of this may count as done


def _c(words: str) -> re.Pattern[str]:
    return re.compile(rf"\b(?:{words})\b", re.IGNORECASE)


_LAW = (r"(?:\w+[\s-]){0,5}?(?:bill|budget|law|act|ban|legislation|package|deal|agreement|pact|reform|rules?"
        r"|extension|controls|tariffs?|duties|sanctions)")
WORDING = [  # the first that fits decides
    ("proposed", _c(
        r"propos(?:e|es|ed|al|als|ing)|drafts?|mulls?|mulled|weighs?|weighing|considers?|considering"
        r"|consults?|consultation|invites? comment|seeks? comment|request for (?:public )?comments?"
        r"|calls? (?:for|on)|called for|urges?|urged|demands?|pushes for|moves to|mooted|ambitions?|seeks?"
        r"|lays? out|to-do list|begins? review|reviews|submits?|unveils? plan|plan (?:would|could)"
        r"|could|may|might|would|tentative|makes? (?:the )?case|threatens?|talks? stall\w*"
        r"|investigation of|poll|votes? on|to vote")),
    ("refused", _c(rf"rejects? {_LAW}|vetoe[sd]|votes? down|voted down|blocks? {_LAW}|turns? down"
                   r"|fails? to pass|refus(?:es|ed) to (?:sign|approve)")),
    ("announced", _c(
        r"plans?(?: to)?|planning|promis(?:es|ed|ing)|pledges?|pledged|vows?|will|intends?|signals?"
        r"|set to|to (?:introduce|expand|impose|ban|raise|cut|lift|scrap|end|remove|restrict|launch"
        r"|adopt|sign|increase|slash|lower|hike|allow|offer|be signed)|announces? (?:new )?(?:ban|plan)"
        r"|(?:announc(?:es?|ed|ing)|unveil(?:s|ed|ing)?|outlin(?:es?|ed)) (?:[\w$%.'\u2019-]+\s){0,5}?(?:tariffs?|duties|levies"
        r"|restrictions?|controls?|sanctions?|curbs?|limits?|rules?|measures?|bans?|cap|(?:trade )?deal|pact)"
        r"|(?:hik|rais|doubl|tripl)(?:es?|ed|ing) (?:[\w$%.'\u2019-]+\s){0,4}?(?:tariffs?|duties|levies)"
        r"|to (?:set|double|triple) (?:[\w$%.'\u2019-]+\s){0,5}?(?:tariffs?|duties|levies|cap)"
        r"|framework|substantially conclude\w*|expected to|confirms? new")),
    ("paused", _c(r"suspends?|suspended|pauses?|paused|delays?|delayed|postpones?|postponed|puts? on hold"
                  r"|stays?|stayed|halts? (?:\w+\s){0,3}(?:order|rule|law)|temporary pause")),
    ("ended", _c(r"lifts?|lifted|ends?|ended|scraps?|scrapped|repeals?|repealed|revokes?|revoked"
                 r"|strikes? down|struck down|removes?|removed|closes? (?:probe|investigation)|expires?"
                 r"|expired|overturns? (?:\w+\s){0,3}(?:ban|rule|law|tariffs?)|drops?|dropped")),
    ("enacted", _c(
        r"signs?|signed|enacts?|enacted|(?:become|became|into) law|adopts?|adopted|finali[sz]e[sd]?"
        r"|orders?|ordered|fines?|fined|overrides? (?:\w+\s){0,2}veto|overturns? (?:\w+[\s’']+){0,3}veto"
        r"|clears?|cleared|unlocks?|frees?|secures?|disburses?|determination"
        r"|raises? minimum wage|extends?|extended|updates?|updated|rules that")),
    ("passed", _c(
        r"pass(?:es|ed)|approves?|approved|ratif(?:y|ies|ied)|agrees?|agreed|backs?|greenlights?"
        r"|reach(?:es|ed)? (?:\w+\s){0,4}(?:deal|agreement)|agreement reached|avoided in")),
    ("in_force", _c(
        r"impos(?:es|ed|ing)|sanctions (?!on\b|against\b|relief\b|lifted\b)(?:\w+[\s-]){0,5}?(?:firms?|people|network"
        r"|compan\w+|entit\w+|ships?|tankers?|vessels?|executives|individuals|officials|banks?)"
        r"|takes? effect|took effect|(?:come|comes|came|enters?|entered) into (?:force|effect)|in force"
        r"|bans?|banned|bars|barred|restricts?|now (?:in|under)|starts? today|names? added"
        r"|additions .* to the entity list|tightens?|acts? against|slaps?|hits? .* with")),
]
FROM_LATER = _c(r"(?:from|starting|as of|until|by|in|on) (?:Jan\w*|Feb\w*|March|April|May|June|July|Aug\w*"
                r"|Sep\w*|Oct\w*|Nov\w*|Dec\w*|next (?:year|month)|20\d\d)")


A_MEASURE = _c(r"bills?|acts?|laws?|legislation|bans?|banned|embargo\w*|caps?|tariffs?|duties|sanctions?|controls?"
               r"|curbs?|restrictions?|restricts?|rules?|orders?|decrees?|regulations?")


def of_title(title: str) -> str | None:
    """The stage that one English headline states, or None."""
    for stage, words in WORDING:
        if words.search(title):
            if stage == "in_force" and FROM_LATER.search(title):
                return "enacted"    # decided, but it only starts later
            return stage
    return None


def of_event(category: str, titles: list[str], title: str = "") -> dict | None:
    """titles: the English headlines, oldest first. title: the one the event is shown with."""
    if category in SOMETIMES:
        about = [t for t in titles if A_MEASURE.search(t)]
        if len(about) * 3 < len(titles):    # a story about a price or a product that only mentions one
            return None
        titles = about
        title = title if A_MEASURE.search(title) else ""
    elif category not in MEASURES:
        return None
    if not titles:
        return None
    every = list(dict.fromkeys(titles))
    recent = every[-12:]      # a measure moves on, so old headlines fall away
    said = [(t, stage) for t in recent if (stage := of_title(t))]
    if len(said) * 3 < len(recent) and len(every) > 12:   # mostly reactions: look further back
        said = [(t, stage) for t in every[-40:] if (stage := of_title(t))][-6:]
        recent = recent[:9] if len(said) >= 3 else recent
    votes = Counter(stage for _, stage in said)
    if title and (own := of_title(title)):
        votes[own] += 1
        said.insert(0, (title, own))
    if not votes or sum(votes.values()) * 3 < len(recent):
        return None
    order = list(STAGES)
    stage = max(votes, key=lambda s: (votes[s], -order.index(s)))
    if category in SOMETIMES and len({t for t, s in said if s == stage}) < 2:
        return None     # one headline is often an opinion, or a firm that bans something in its own product
    return {"stage": stage, "says": STAGES[stage], "headline": next(t for t, s in reversed(said) if s == stage),
            "votes": votes[stage], "of": sum(votes.values())}
