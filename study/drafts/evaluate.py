"""Compares automatic drafts with the hand-written files in shocks/.

    PYTHONPATH=src .venv/bin/python study/drafts/evaluate.py --drafts DATA/drafts

Writes recall.csv and the counts in results.json. The figures of the first version, before govinfo.gov
could be read, are kept in results_before.json and recall_before.csv. "Value" is 2024 import value, so a wrong rare code weighs little.
Several extraction rules were written while reading these same orders. So this is a test of whether
the rules do what we meant, not of how they do on orders nobody has seen.
"""

import argparse
import csv
import json
from pathlib import Path

import numpy as np

from globalintel import impact
from globalintel.drafts import judge, load_engine

# Hand file: the documents that set its duties. The first has the main numbers.
PAIRS = {
    "section-232-steel-aluminum-50": ["wh-39203", "wh-14066", "wh-1214", "wh-1251", "wh-42641"],
    "section-232-autos-parts": ["wh-7417", "wh-15646", "wh-22953"],
    "section-232-trucks-buses": ["wh-26832"],
    "reciprocal-tariffs-april-2025": ["wh-7778"],
    "us-tariffs-in-force-august-2025": ["wh-21172", "wh-1021", "wh-1011", "wh-1023", "wh-20949",
                                        "wh-21678", "wh-12114"],
    "section-301-forced-labor-2026": ["wh-45918"],
    "section-301-excess-capacity-2026": ["fr-2026-24542"],
    "russia-oil-buyers-duties-2026": ["wh-52952"],
}

# Hand files written later, from the same official texts, by the author of the rules. One reading
# rule (numbered exemption notes) was written while looking at the Brazil notice.
LATER = {
    "section-232-copper": ["wh-20956"],
    "section-232-wood-2025": ["wh-25862"],
    "section-232-polysilicon-2026": ["wh-47648"],
    "section-232-drones-2026": ["wh-48301"],
    "section-301-brazil-2026": ["fr-2026-14542"],
}
TABLES = ["wh-7778", "wh-21172", "wh-45918"]  # orders with one rate per country


def country_rates(event):
    """The rates of each country on all goods."""
    out = {}
    for channel in event["channels"]:
        if channel["type"] == "import_duty" and channel["hs"] == ["*"]:
            for code in channel["countries"]:
                out.setdefault(code, set()).add(round(channel["rate"], 4))
    return out


def gate(drafts, engine):
    """Drafts that would have been shown on the day itself, with no hand file to compare with."""
    passed = []
    for draft, folder in drafts:
        event = {**draft, "as_of": draft["first_public"]}
        texts = {n: json.loads((folder / "text" / f"{n}.json").read_text())
                 for n in draft["documents"]}
        result = judge(event, texts, [], engine)
        if result["status"] == "passed":
            passed.append(draft["id"])
    return passed


def rate_map(trade, event):
    """Total added rate on each line of trade (channels add up), and which lines are covered."""
    rate, hit = np.zeros(len(trade)), np.zeros(len(trade), bool)
    for channel in event["channels"]:
        if channel["type"] == "import_duty":
            mask = impact.covers(trade, channel)
            rate[mask] += channel["rate"]
            hit |= mask
    return rate, hit


def named(event):
    return {c for x in event["channels"] for c in x.get("countries", [])}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--drafts", type=Path, required=True)
    parser.add_argument("--tables", type=Path, default=Path("/home/user/kgi-data/impact"))
    args = parser.parse_args()
    here = Path(__file__).parent
    trade = impact.load(args.tables).trade
    value = trade["imports"].to_numpy()
    drafts = {}
    for path in args.drafts.glob("2*.json"):
        draft = json.loads(path.read_text())
        drafts |= dict.fromkeys(draft["documents"], draft)
    out = []
    for name, docs in (PAIRS | LATER).items():
        hand = json.loads((Path("shocks") / f"{name}.json").read_text())
        want, wanted = rate_map(trade, hand)
        for doc in docs:
            draft = drafts.get(doc)
            row = {"hand_file": name, "document": doc, "found": bool(draft),
                   "draft": draft["id"] if draft else ""}
            if draft and draft["channels"]:
                got, hit = rate_map(trade, draft)
                both = hit & wanted
                close = np.abs(got - want) < 0.0005
                rates = {c["rate"] for c in hand["channels"]}
                mine = {c["rate"] for c in draft["channels"]}
                codes, hand_codes = (set(trade["hs6"][m]) for m in (hit, wanted))
                row |= {
                    "rates_in_draft": len(mine), "rates_in_hand": len(rates),
                    "rates_shared": len(mine & rates),
                    "countries_in_draft": len(named(draft)), "countries_in_hand": len(named(hand)),
                    "countries_shared": len(named(draft) & named(hand)),
                    "codes_in_draft": len(codes), "codes_in_hand": len(hand_codes),
                    "codes_shared": len(codes & hand_codes),
                    "hand_value_covered": round(value[both].sum() / value[wanted].sum(), 3),
                    "draft_value_in_hand": round(value[both].sum() / value[hit].sum(), 3),
                    "same_rate_where_both": round(value[both & close].sum() / value[both].sum(), 3)
                    if value[both].sum() else "",
                    "duty_draft_bn": round((value * got).sum() / 1e3, 1),
                    "duty_hand_bn": round((value * want).sum() / 1e3, 1)}
            out.append(row)
    fields = max((list(r) for r in out), key=len)
    with (here / "recall.csv").open("w", newline="") as file:
        writer = csv.DictWriter(file, fields)
        writer.writeheader()
        writer.writerows(out)
    every = [json.loads(p.read_text()) for p in sorted(args.drafts.glob("2*.json"))]
    numbers = [d for d in every if d["channels"]]
    same = compared = 0
    for name, docs in PAIRS.items():
        for doc in set(docs) & set(TABLES):
            mine = country_rates(drafts[doc])
            theirs = country_rates(json.loads((Path("shocks") / f"{name}.json").read_text()))
            shared = [c for c in mine if c in theirs]
            compared += len(shared)
            same += sum(mine[c] == theirs[c] for c in shared)
    first = [r for r in out if r["hand_file"] in PAIRS]
    second = [r for r in out if r["hand_file"] in LATER]
    passed = gate([(d, args.drafts) for d in numbers], load_engine(args.tables.parent))
    result = {
        "drafts": {"total": len(every), "with_numbers": len(numbers),
                   "full_text_not_readable": sum(
                       "Only the title and the abstract were read." in d["needs_check"]
                       for d in every),
                   "tied_to_an_earlier_event": sum(
                       any(c.get("events") for c in d["changes"]) for d in every)},
        "first_hand_files": {
            "documents": len(first), "found": sum(r["found"] for r in first),
            "with_numbers": sum("duty_draft_bn" in r for r in first),
            "country_rates_compared": compared, "country_rates_equal": same},
        "later_hand_files": {
            "documents": len(second), "found": sum(r["found"] for r in second),
            "with_numbers": sum("duty_draft_bn" in r for r in second)},
        "gate_as_if_on_the_day_without_hand_files": {"drafts_with_numbers": len(numbers),
                                                     "passed": passed}}
    path = here / "results.json"
    kept = json.loads(path.read_text()) if path.exists() else {}
    path.write_text(json.dumps(kept | result, indent=1) + "\n")
    print(json.dumps(result, indent=1))
    for row in out:
        print({k: v for k, v in row.items() if k != "draft"})


if __name__ == "__main__":
    main()
