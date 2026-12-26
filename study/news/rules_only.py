"""How close do the fixed rules come to the edits that an AI made? Results in rules_only.json.

    PYTHONPATH=src .venv/bin/python study/news/rules_only.py --data COPY_OF_DATA --end 2026-12-26T14:32+00:00

The edits in DATA/event_edits.json are the labels. A hash of the event id puts each in one of two
halves. The rules in events_auto.py were written on the half "dev". The half "test" was scored once
when they were done. Three small changes came later (see docs/news.md). The AI chose what to edit
and was no perfect judge, so this measures likeness to an editor, not truth.

event_labels_rules_only.csv is another check: all events of the half "test" that the page showed from
rules alone, labelled by one reader (an AI, Claude) from the headlines. It holds ids and no headlines.
The script writes nothing to DATA. It takes about three minutes.
"""

import argparse
import json
from collections import defaultdict
from datetime import datetime, timedelta
from pathlib import Path

from evaluate import HERE, half, score_events, share

from globalintel import events, events_auto, places
from globalintel.events_collect import index
from globalintel.events_group import Grouper, words
from globalintel.store import Store


def labels(data: Path) -> dict[str, dict]:
    """event_id: the fields that hold now, with kind (hide, merge or keep) and half."""
    out = {}
    for key, many in events.read_edits(data).items():
        row: dict = {}
        for edit in sorted(many, key=lambda e: e["at"]):
            row |= edit
        kind = "hide" if row.get("hide") else "merge" if row.get("merge_into") else "keep"
        out[key] = row | {"kind": kind, "half": half(key)}
    return out


def as_built(data: Path, end: datetime) -> tuple[Grouper, dict[str, str]]:
    """The events with the ids of the daily build, and the merges so far."""
    db = index(data)
    known = {(s, k): e for s, k, e in db.execute("SELECT source, source_key, event_id FROM member")}
    parts = db.execute("SELECT source, source_key, event_id, from_id FROM split ORDER BY id").fetchall()
    known |= {(s, k): e for s, k, e, _ in parts}
    links = dict(db.execute("SELECT old_id, event_id FROM merged"))
    final = events.resolver(links, {})
    items = events.load(Store(data / "engine.db"), end - timedelta(days=events.WINDOW))
    grouper = events.group(items, {k: final(e) for k, e in known.items()})
    grouper.apart = {pair for _, _, new, old in parts
                     if len(pair := frozenset((final(new), final(old)))) == 2}
    for step in (grouper.merge, grouper.split, grouper.merge_stories):
        for _ in range(1 if step == grouper.split else 4):
            if not (done := step()):
                break
            if step != grouper.split:
                links |= dict(done)
    return grouper, links


def likeness(wanted: str, title: str) -> float:
    """Share of the words and countries of the editor's title that the title of the rules has."""
    need, has = (set(words(t, "en")) | set(places.in_title(t)) for t in (wanted, title))
    return len(need & has) / max(1, len(need))


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--data", type=Path, required=True)
    parser.add_argument("--end", type=datetime.fromisoformat, required=True)
    args = parser.parse_args()
    grouper, links = as_built(args.data, args.end)
    for old, new in events_auto.same_matter(grouper):
        grouper.absorb(old, new)
        links[old] = new
    final = events.resolver(links, {})
    every = {e.id: events.describe(e, grouper.weights, args.end, None, {})
             for e in grouper.events.values()}
    shown = {e["event_id"] for e in events.choose(list(every.values()), grouper)}
    asked, result = labels(args.data), {}

    def target(key: str) -> str:
        seen = set()
        while asked.get(key, {}).get("kind") == "merge" and key not in seen:
            seen.add(key)
            key = asked[key]["merge_into"]
        return final(key)

    for part in ("dev", "test"):
        mine = defaultdict(list)
        for key, row in asked.items():
            if row["half"] == part and (row["kind"] == "merge" or key in every):
                mine[row["kind"]].append(key)
        keep = mine["keep"]
        merges = [(final(k), target(k)) for k in mine["merge"]]
        result[part] = {
            "hidden_by_editor_and_not_shown": share(sum(k not in shown for k in mine["hide"]),
                                                    len(mine["hide"])),
            "kept_by_editor_and_shown": share(sum(k in shown for k in keep), len(keep)),
            "merged_by_editor_and_joined": share(sum(a == b for a, b in merges), len(merges)),
            "merged_by_editor_and_both_shown": share(
                sum(a != b and a in shown and b in shown for a, b in merges), len(merges)),
            "same_category": share(sum(every[k]["category"] == (
                asked[k].get("category") or asked[k]["original"]["category"]) for k in keep), len(keep)),
            "title_from_a_headline": share(sum(every[k]["title_from"] == "headline" for k in keep),
                                           len(keep)),
            "words_of_the_editors_title": round(sum(
                likeness(asked[k]["title"], every[k]["title"]) for k in keep) / len(keep), 3)}
    result["read_by_hand"] = score_events("rules_only")
    (HERE / "rules_only.json").write_text(json.dumps(result, indent=1) + "\n", encoding="utf-8")
    print(json.dumps(result, indent=1))


if __name__ == "__main__":
    main()
