"""Reads the news of the first 36 hours of known events and checks what the engine makes of it. Rules: PLAN.md.

    python study/replay/replay.py read WORK [--part 0/4]    # loads and builds, one folder per event
    python study/replay/replay.py judge WORK                # writes results.csv and prints the table
"""

import argparse
import csv
import json
import re
import shutil
import sqlite3
from collections import Counter
from datetime import UTC, datetime, timedelta
from pathlib import Path

from globalintel import events
from globalintel.events_collect import collect_gdelt, index
from globalintel.http import Client
from globalintel.scorecard import weight
from globalintel.store import Store

HERE = Path(__file__).parent
WINDOW, STEP = timedelta(hours=36), timedelta(hours=3)


def cases(name: str = "events") -> list[dict]:
    with (HERE / f"{name}.csv").open(encoding="utf-8", newline="") as file:
        return list(csv.DictReader(file))


def read(work: Path, case: dict, companies: Path | None) -> None:
    folder = work / case["id"]
    start = datetime.fromisoformat(case["start"]).replace(tzinfo=UTC)
    if (folder / "site" / "events.json").exists():
        return
    (folder / "site").mkdir(parents=True, exist_ok=True)
    if companies:
        shutil.copy(companies, folder / "site" / "companies.json")
    if not (folder / "engine.db").exists():
        got = collect_gdelt(Store(folder / "engine.db"), index(folder), Client(spacing=0.1), start,
                            start + WINDOW, STEP, backfilled=True)
        print(case["id"], got["files_read"], "files", got["pages_kept"], "pages",
              len(got["files_missing"]), "missing", flush=True)
    events.build(folder, now=start + WINDOW)


def judge(work: Path, case: dict) -> dict:
    folder, fits = work / case["id"], re.compile(case["pattern"], re.IGNORECASE)
    titles = [t for (t,) in sqlite3.connect(folder / "engine.db").execute("SELECT title FROM document") if t]
    shown = sorted(json.loads((folder / "site" / "events.json").read_text())["events"],
                   key=weight, reverse=True)
    mine = [(n, e) for n, e in enumerate(shown, 1)
            if any(fits.search(t or "") for t in (e["title"], *(h["title"] for h in e["history"])))]
    subject = [(n, e) for n, e in mine if e["category"] in case["categories"].split()]
    lands = [(n, e) for n, e in subject if set(case["countries"].split()) <= set(e["countries"])]
    best = (lands or subject or mine or [(None, {})])[0]
    stage = ((best[1].get("stage") or {}).get("stage") if isinstance(best[1].get("stage"), dict)
             else best[1].get("stage"))
    return {"id": case["id"], "what": case["what"], "pages": len(titles), "events": len(shown),
            "in_news": sum(bool(fits.search(t)) for t in titles), "shown": len(mine),
            "subject": int(bool(subject)), "countries": int(bool(lands)), "rank": best[0],
            "stage_expected": case["stage"], "stage": stage, "category": best[1].get("category"),
            "title": best[1].get("title")}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("job", choices=("read", "judge"))
    parser.add_argument("work", type=Path)
    parser.add_argument("--list", default="events", choices=("events", "events_b"))
    parser.add_argument("--part", default="0/1")
    parser.add_argument("--companies", type=Path)
    args = parser.parse_args()
    part, parts = map(int, args.part.split("/"))
    if args.job == "read":
        for case in cases(args.list)[part::parts]:
            read(args.work, case, args.companies)
        return
    rows = [judge(args.work, c) for c in cases(args.list)]
    with (HERE / f"{args.list.replace('events', 'results')}.csv").open("w", encoding="utf-8", newline="") as file:
        out = csv.DictWriter(file, fieldnames=list(rows[0]), lineterminator="\n")
        out.writeheader()
        out.writerows(rows)
    total = Counter()
    for r in rows:
        total.update(in_news=r["in_news"] > 0, shown=r["shown"] > 0, subject=r["subject"],
                     countries=r["countries"], top10=bool(r["countries"] and r["rank"] <= 10))
        if r["stage_expected"]:
            total.update(staged=1, stage_right=r["stage"] in r["stage_expected"].split(),
                         stage_none=r["stage"] is None)
        print(f"{r['id']:18} {r['in_news']:4} {r['shown']:3} {r['subject']} {r['countries']}"
              f" {r['rank']!s:>4} {r['stage']!s:9} {r['category']!s:20} {(r['title'] or '')[:80]}")
    print(dict(total), "of", len(rows))


if __name__ == "__main__":
    main()
