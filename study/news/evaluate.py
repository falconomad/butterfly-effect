"""How good is the grouping of news into events? Sample, label by hand, then score.

    python study/news/evaluate.py pairs  --data DIR               # draws pairs.csv, no labels
    python study/news/evaluate.py events --data DIR --name first  # draws events_first.csv, no labels
    python study/news/evaluate.py score  --data DIR --name first  # compares with the labels

The labels are in pair_labels.csv and event_labels_<name>.csv, written by one reader (an AI, Claude)
who read the headlines only. Each pair is in the development half or the test half, by a hash of its
id. The rules were improved once, on the development half of the pairs and on the first sample of
events. The second sample was drawn after that, and nothing was changed afterwards. But the reader
had seen earlier versions of the same day's list while improving the rules. So events_unseen.csv
holds a cleaner check: all 36 events that the next run of the daily job added to the page.

The story layer came later. It was built on the live list and on hold (25 November to 8 December
2026). hold2 (9 to 22 November) was loaded, built with the old and with the new rules, and labelled
after the rules were frozen. Each file holds every event that the page would have shown. same_as in
the label files numbers the groups of events that are one matter. "stories" in results.json holds the
pairs under the new rules. "edited" is the live list after the editing pass, judged by its editor.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import random
from collections import defaultdict
from datetime import datetime, timedelta
from pathlib import Path

from globalintel import events
from globalintel.events_group import Grouper, similarity
from globalintel.store import Store

HERE = Path(__file__).parent
SEED = 20261226


def half(key: str) -> str:
    return "test" if int(hashlib.sha256(key.encode()).hexdigest(), 16) % 2 else "dev"


def grouped(data: Path, end: datetime) -> Grouper:
    items = events.load(Store(data / "engine.db"), end - timedelta(days=events.WINDOW))
    grouper = events.group([i for i in items if i.seen <= end])
    for step in (grouper.merge, grouper.split, grouper.merge_stories):      # as in events.build
        for _ in range(1 if step == grouper.split else 4):
            if not step():
                break
    return grouper


def write(path: Path, rows: list[dict]) -> None:
    with path.open("w", encoding="utf-8", newline="") as file:
        out = csv.DictWriter(file, list(rows[0]))
        out.writeheader()
        out.writerows(rows)


def sample_pairs(data: Path, end: datetime) -> None:
    grouper, draw = grouped(data, end), random.Random(SEED)
    rows = []

    def add(kind: str, a, b, value: float) -> None:
        key = f"{a.source}|{a.key}||{b.source}|{b.key}"
        code = hashlib.sha256(key.encode()).hexdigest()[:8]
        rows.append({"pair": code, "half": half(code), "stratum": kind,
                     "similarity": round(value, 2), "at_a": a.seen.isoformat()[:16],
                     "title_a": a.title, "site_a": a.publisher, "at_b": b.seen.isoformat()[:16],
                     "title_b": b.title, "site_b": b.publisher, "source_a": a.source, "key_a": a.key,
                     "source_b": b.source, "key_b": b.key})

    # 1. Joined: a random event with two or more stories, then two random stories of it.
    many = sorted((e for e in grouper.events.values() if len(e.stories) > 1), key=lambda e: e.id)
    for event in draw.sample(many, 80):
        a, b = draw.sample(event.stories, 2)
        add("joined", a.first, b.first, similarity(a, b))
    # 2. Apart: a random story and the most similar story of any other event.
    stories = [s for e in sorted(grouper.events.values(), key=lambda e: e.id) for s in e.stories]
    found, posting = 0, grouper.postings()
    for story in draw.sample(stories, 600):
        near = grouper.neighbours(story, posting, 200)
        if near and near[0][0] >= 0.25:
            add("apart", story.first, near[0][1].first, near[0][0])
            found += 1
            if found == 80:
                break
    # 3. Copies: two documents that were called one text although their headlines differ.
    copies = [(s.items[0], i) for s in stories for i in s.items[1:]
              if i.title.lower() != s.items[0].title.lower()]
    for a, b in draw.sample(copies, 30):
        add("copy", a, b, 1.0)
    write(HERE / "pairs.csv", rows)


def sample_events(data: Path, name: str, size: int) -> None:
    draw = random.Random(f"{SEED}{name}")
    result = json.loads((data / "site" / "events.json").read_text(encoding="utf-8"))
    shown = sorted(result["events"], key=lambda e: e["event_id"])
    write(HERE / f"events_{name}.csv", [
        {"event_id": e["event_id"], "category": e["category"], "title": e["title"],
         "countries": " ".join(e["countries"]), "verification": e["verification"],
         "status": e["status"], "history": " // ".join(h["title"] for h in e["history"][1:6])}
        for e in draw.sample(shown, min(size, len(shown)))])


def read(name: str) -> list[dict]:
    with (HERE / name).open(encoding="utf-8", newline="") as file:
        return list(csv.DictReader(file))


def share(good: int, all_: int) -> dict:
    return {"share": round(good / all_, 3) if all_ else None, "of": all_}


def score_pairs(grouper: Grouper) -> dict:
    labels = {r["pair"]: r["same"] for r in read("pair_labels.csv")}
    story = {i.id: s for e in grouper.events.values() for s in e.stories for i in s.items}
    result: dict = {}
    for part in ("dev", "test"):
        cells: dict = defaultdict(lambda: [0, 0, 0, 0])  # both, only ours, only label, neither
        gone = 0
        copies = [0, 0]
        for row in read("pairs.csv"):
            if row["half"] != part or row["pair"] not in labels:
                continue
            a = story.get((row["source_a"], row["key_a"]))
            b = story.get((row["source_b"], row["key_b"]))
            same = labels[row["pair"]] == "1"
            if row["stratum"] == "copy":
                copies[0] += same
                copies[1] += 1
                continue
            if not a or not b:       # one of the two is no longer kept by the relevance rules
                gone += 1
                continue
            ours = a.event_id == b.event_id
            for name in (row["stratum"], "all"):
                cells[name][(0 if same else 1) if ours else (2 if same else 3)] += 1
        both, ours, missed, neither = cells["all"]
        precision = both / (both + ours) if both + ours else None
        recall = both / (both + missed) if both + missed else None
        result[part] = {
            "pairs": both + ours + missed + neither, "not_kept_any_more": gone,
            "precision": round(precision, 3) if precision is not None else None,
            "recall": round(recall, 3) if recall is not None else None,
            "f1": round(2 * precision * recall / (precision + recall), 3)
            if precision and recall else None,
            "nearest_story_wrongly_apart": share(cells["apart"][2], sum(cells["apart"])),
            "copies_that_are_one_story": share(*copies)}
    return result


def score_events(name: str) -> dict:
    """Share of the read events with each quality, for one of the samples of shown events."""
    rows = read(f"event_labels_{name}.csv")
    groups = {r["same_as"] for r in rows if r.get("same_as")}
    extra = sum(1 for r in rows if r.get("same_as")) - len(groups)      # one event per matter is enough
    return {"events": len(rows)} | {
        column: share(sum(r[column] == "1" for r in rows), len(rows))
        for column in ("relevant", "category_right", "duplicate", "title_ok") if column in rows[0]} | (
        {"could_go": share(extra, len(rows))} if "same_as" in rows[0] else {})


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("command", choices=["pairs", "events", "score"])
    parser.add_argument("--data", type=Path, default=events.DATA)
    parser.add_argument("--end", type=datetime.fromisoformat, help="ignore newer documents",
                        default=datetime.fromisoformat("2026-12-26T12:00:00+00:00"))
    parser.add_argument("--name", default="first", help="which sample of events, and row of results.json")
    parser.add_argument("--size", type=int, default=120, help="events: how many to draw")
    args = parser.parse_args()
    if args.command == "pairs":
        sample_pairs(args.data, args.end)
        return
    if args.command == "events":
        sample_events(args.data, args.name, args.size)
        return
    path = HERE / "results.json"
    results = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
    if args.name == "stories":
        results[args.name] = {"pairs": score_pairs(grouped(args.data, args.end))}
    elif args.name == "unseen" or args.name.startswith(("hold", "edited")):     # not in the pairs
        results[args.name] = {"events": score_events(args.name)}
    else:
        results[args.name] = {"pairs": score_pairs(grouped(args.data, args.end)),
                              "events": score_events(args.name)}
    path.write_text(json.dumps(results, indent=1) + "\n", encoding="utf-8")
    print(json.dumps(results[args.name], indent=1))


if __name__ == "__main__":
    main()
