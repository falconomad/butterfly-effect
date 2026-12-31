"""How fresh each step is, and whether far too little arrives. Writes DATA/site/freshness.json.

    python -m globalintel.freshness --data DATA

A source can answer without an error and still bring nothing, or a rule can throw a subject away. So
the last day is compared with the days before it, for all reports, each stream and each subject."""

from __future__ import annotations

import argparse
import json
import sqlite3
from collections import Counter
from contextlib import closing
from datetime import datetime, timedelta
from pathlib import Path
from statistics import median

from . import health
from .health import DATA, moment, stamp, utcnow

DAYS = 7           # days before the last one that say what is usual
ENOUGH = 4         # of them must have reports, or nothing is compared
LOW = 1 / 3        # less than this part of the usual number is an alarm
SMALL = 20         # below so many reports a day a number swings too much to compare
OLD = 3.0          # hours: a step that is older is late, as a run starts every half hour


def flow(con: sqlite3.Connection, now: datetime) -> list[dict]:
    """Reports of the last 24 hours against the middle of the days before, by when they were seen."""
    start = now - timedelta(days=DAYS + 1)
    days: dict[str, Counter] = {}
    for at, language, kind in con.execute(
            "SELECT json_extract(payload, '$.seen'), json_extract(payload, '$.language'),"
            " json_extract(payload, '$.category') FROM document WHERE source='gdelt' AND published_at >= ?",
            ((start - timedelta(days=3)).date().isoformat(),)):
        seen = moment(at)
        if seen is None or not start < seen <= now:
            continue
        back = int((now - seen) / timedelta(days=1))
        for name in ("all reports", "in English" if language == "en" else "in other languages", f"subject: {kind}"):
            days.setdefault(name, Counter())[back] += 1
    out = []
    for name, count in sorted(days.items()):
        before = [count[d] for d in range(1, DAYS + 1)]
        usual = median(before)
        if sum(n > 0 for n in before) < ENOUGH or usual < SMALL:
            continue
        out.append({"what": name, "last_day": count[0], "usual": usual, "low": count[0] < LOW * usual})
    return out


def build(data: Path, now: datetime | None = None) -> dict:
    now, site = now or utcnow(), data / "site"
    with closing(health.read_only(data / health.DB)) as con:
        published, received = con.execute(
            "SELECT max(published_at), max(received_at) FROM document WHERE source='gdelt' AND published_at <= ?",
            (now.isoformat(),)).fetchone()
        reports = flow(con, now)
        ran = {job for (job,) in con.execute("SELECT DISTINCT job FROM job_run")}
        sources = [s for s in health.source_rows(con, now) if s["job"] in ran]
    steps = {"newest_report": published, "collected": received}
    for name, file in (("events_built", "events.json"), ("scores_built", "scorecards.json")):
        steps[name] = (health.read_json(site / file) or {}).get("generated_at")
    age = {name: health.hours_since(moment(at), now) if at else None for name, at in steps.items()}
    alarms = [f"{name.replace('_', ' ')}: " + ("no time known" if hours is None else f"{hours:.1f} hours ago")
              for name, hours in age.items() if hours is None or hours > OLD]
    alarms += [f"{f['what']}: {f['last_day']} in the last day, usually {f['usual']:g}" for f in reports if f["low"]]
    alarms += [f"{s['name']}: {s['reason']}" for s in sources if s["status"] not in ("ok", "running", "stale")]
    return {"generated_at": stamp(now), "status": "attention" if alarms else "ok", "alarms": alarms,
            "steps": [{"step": name, "at": at, "age_hours": None if age[name] is None else round(age[name], 1)}
                      for name, at in steps.items()],
            "reports": reports,
            "sources": [{k: s[k] for k in ("name", "status", "last_success", "expected_every_hours", "seen",
                                          "newest_item")} for s in sources]}


def main() -> None:
    parser = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    parser.add_argument("--data", type=Path, default=DATA)
    data = parser.parse_args().data
    body = build(data)
    health.save(data / "site" / "freshness.json", body)
    print(json.dumps({"status": body["status"], "alarms": body["alarms"]}, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
