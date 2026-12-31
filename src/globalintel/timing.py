"""When an effect starts and how long it lasts, per way of working. Shown, never part of the score.

`known_from` says what this rests on: `measured` on past cases, `definition` of the measure, or `judgement`.
Every size in the score is for one year. See docs/scorecard.md."""

from __future__ import annotations

WAR = ("at once", ("two years or more: US trade with the country was 14% lower in the first year and 12% in the"
       " second"), "measured")
UNKNOWN = ("not known", "not known", "judgement")
TIMES = {
    "import duty": ("with the first goods that arrive under it", "as long as it is in force", "definition"),
    "export limit": ("with the first licence that is refused", "as long as it is in force", "definition"),
    "foreign sales limit": ("with the first sale that is refused", "as long as it is in force", "definition"),
    "currency": ("in the sales of the same quarter", "one year, then only new moves of the rate count", "measured"),
    "input price": ("weeks to a year, later where prices are fixed by contract",
                    "as long as the price stays away from that of a year ago", "judgement"),
    "freight": ("with the next contracts, weeks to months", "as long as rates stay high", "judgement"),
    "interest rate": ("at once on cash and floating debt", "as long as rates stay there", "definition"),
    "War or unrest where it does business": WAR,
    "A disaster where it does business": ("at once", "under a year: no effect was left in the trade of 12 months",
                                          "measured"),
    "Fighting stops where it does business": ("slowly", "no clear recovery in the first two years", "measured"),
    "Easier trade with a market or source": ("when it is in force", "lasting, small in the first year", "measured"),
    "Sanctions limit trade with a market or source": ("at once, partly before", "as long as they are in force",
                                                      "judgement"),
    "It pays a fine or settlement": ("when it is paid", "once", "definition"),
}


def of(through: str) -> dict[str, str]:
    starts, lasts, known = TIMES.get(through, UNKNOWN)
    return {"starts": starts, "lasts": lasts, "known_from": known}
