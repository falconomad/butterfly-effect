"""Is it working, and how old is what it shows? Written to HOME/health.json after each run."""

from __future__ import annotations

import json
import sqlite3
from datetime import UTC, datetime, timedelta
from pathlib import Path

from . import FIGURES, RULES, figures
from .db import utcnow

OLD = timedelta(hours=30)       # after this the page says that the data is old


def last_model(db: sqlite3.Connection) -> str | None:
    row = db.execute("SELECT model FROM tone ORDER BY read_at DESC LIMIT 1").fetchone()
    return row and row[0]


def state(db: sqlite3.Connection, model: str | None, failed: list[str] | None = None, now: datetime | None = None) -> dict:
    now = now or datetime.now(UTC)
    newest = db.execute("SELECT max(name) FROM slot WHERE state = 'read'").fetchone()[0]
    until = datetime.strptime(newest[:14], "%Y%m%d%H%M%S").replace(tzinfo=UTC) if newest else None
    waiting = db.execute("SELECT count(DISTINCT said_key) FROM mention m WHERE use = 'about' AND rules = ? AND NOT EXISTS"
                         " (SELECT 1 FROM tone t WHERE t.said_key = m.said_key AND t.model = ?)", (RULES, model)).fetchone()[0]
    read = figures.coverage(db)
    week = [read.get(f"{now - timedelta(days=n):%Y-%m-%d}", 0.0) for n in range(1, 8)]
    jobs = {r["name"]: {"begun_at": r["begun_at"], "ended_at": r["ended_at"], "seen": r["seen"], "added": r["added"], "error": r["error"]}
            for r in db.execute("SELECT * FROM job WHERE id IN (SELECT max(id) FROM job GROUP BY name)")}
    problems = [f"{name}: {j['error'] or 'did not end'}" for name, j in jobs.items() if j["error"] or not j["ended_at"]]
    problems += [f"{name} failed in this run" for name in failed or []]
    if until is None or now - until > OLD:
        problems.append("The news is more than 30 hours old.")
    if model is None:
        problems.append("No model has read anything yet.")
    if waiting:
        problems.append(f"{waiting} texts are not read yet.")
    if sum(week) / 7 < .9:
        problems.append(f"Only {sum(week) / 7:.0%} of the news files of the last 7 days were read.")
    return {"at": utcnow(), "state": "good" if not problems else "problems", "problems": problems, "news_until": until and until.isoformat(),
            "model": model, "rules": RULES, "figures": FIGURES, "texts_waiting": waiting, "files_read_of_last_7_days": round(sum(week) / 7, 3),
            "flags": db.execute("SELECT count(*) FROM flag").fetchone()[0], "jobs": jobs}


def write(db: sqlite3.Connection, home: Path, model: str | None, failed: list[str]) -> dict:
    body = state(db, model, failed)
    part = home / "health.json.part"
    part.write_text(json.dumps(body, ensure_ascii=False, indent=1), encoding="utf-8")
    part.replace(home / "health.json")
    return {"state": body["state"], "problems": body["problems"]}
