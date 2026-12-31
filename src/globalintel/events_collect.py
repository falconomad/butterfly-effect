"""Collect news and official documents into DATA/engine.db. See docs/news.md."""

from __future__ import annotations

import sqlite3
from concurrent.futures import ProcessPoolExecutor, as_completed
from datetime import UTC, datetime, timedelta
from pathlib import Path

from .http import Client
from .sources import article_text, feeds, gdelt
from .store import Store, utcnow

INDEX = """
CREATE TABLE IF NOT EXISTS slot (           -- GDELT files that we have read or given up on
    name TEXT PRIMARY KEY, read_at TEXT NOT NULL, state TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS member (         -- which event a document was put in; never changed
    source TEXT NOT NULL, source_key TEXT NOT NULL, event_id TEXT NOT NULL, added_at TEXT NOT NULL,
    PRIMARY KEY (source, source_key));
CREATE TABLE IF NOT EXISTS merged (         -- events later found to be one: old id, the id that stays
    old_id TEXT PRIMARY KEY, event_id TEXT NOT NULL, merged_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS split (          -- documents taken out of a mixed event; the newest row counts
    id INTEGER PRIMARY KEY, source TEXT NOT NULL, source_key TEXT NOT NULL, event_id TEXT NOT NULL,
    from_id TEXT NOT NULL, split_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS fits (           -- answers of the model of meaning, so it is asked once
    model TEXT NOT NULL, headline TEXT NOT NULL, statement TEXT NOT NULL, answer REAL NOT NULL,
    PRIMARY KEY (model, headline, statement)) WITHOUT ROWID;
"""


def index(data: Path) -> sqlite3.Connection:
    """Our own small file beside the document store: slots read, and the event of each document."""
    db = sqlite3.connect(Path(data) / "events_index.db", timeout=30)
    db.executescript(INDEX)
    return db


def _new_only(store: Store, docs):
    """GDELT lists some pages again later. The first sighting is the one we keep."""
    for doc in docs:
        known = store.db.execute(
            "SELECT 1 FROM document WHERE source=? AND source_key=?", (doc.source, doc.source_key))
        if not known.fetchone():
            yield doc


def collect_gdelt(store: Store, db: sqlite3.Connection, client: Client, start: datetime,
                  end: datetime, step: timedelta, *, backfilled: bool) -> dict:
    skip = {name for (name,) in db.execute("SELECT name FROM slot")}
    report: dict = {}
    _, added = store.run(
        "gdelt_backfill" if backfilled else "gdelt",
        _new_only(store, gdelt.fetch(client, start, end, step=step, skip=skip, report=report)),
        backfilled=backfilled)
    now = datetime.now(UTC)
    done = [(name, utcnow(), "read") for name in report["read"]]
    for line in report["missing"]:  # retry a missing file for a day, then stop asking for it
        name = line.split(":")[0]
        if datetime.strptime(name[:14], "%Y%m%d%H%M%S").replace(tzinfo=UTC) < now - timedelta(days=1):
            done.append((name, utcnow(), "missing"))
    with db:
        db.executemany("INSERT OR IGNORE INTO slot VALUES (?,?,?)", done)
    return {"files_read": len(report["read"]), "files_missing": report["missing"],
            "pages_kept": report["pages"], "pages_new": added}


def _read_again(slot: datetime, stream: str, only: frozenset[str]) -> tuple[str, list | None]:
    name = f"{slot:%Y%m%d%H%M%S}/{stream}"
    try:
        found = gdelt.slot_documents(Client(spacing=0.05), slot, stream)
    except Exception:  # noqa: BLE001 - a missing file is counted by the caller
        return name, None
    return name, [d for d in found if not only or d.payload["category"] in only]


def reread(data: Path, *, days: int, only: set[str] = frozenset(), workers: int = 4) -> dict:
    """Read files of the last days again, for headlines that older rules did not keep.

    Needed after a new category is added. only keeps to these categories. Nothing stored is changed.
    """
    now, jobs = datetime.now(UTC), []
    store = Store(Path(data) / "engine.db")
    store.db.execute("PRAGMA busy_timeout=30000")
    for slot in gdelt.slots(now - timedelta(days=days), now, gdelt.SLOT):
        jobs += [(slot, stream, frozenset(only)) for stream in gdelt.STREAMS]
    missing, found = [], []
    with ProcessPoolExecutor(workers) as pool:
        for job in as_completed([pool.submit(_read_again, *j) for j in jobs]):
            name, docs = job.result()
            missing += [name] if docs is None else []
            found += docs or []
    found.sort(key=lambda d: (d.payload["seen"], d.source_key))
    _, added = store.run("gdelt_backfill", _new_only(store, found), backfilled=True)
    return {"files": len(jobs), "files_missing": len(missing), "found": len(found), "new": added}


def hours_missed(db: sqlite3.Connection, now: datetime) -> int:
    """30 hours, or more if the last run is longer ago, but never more than a week."""
    last = db.execute("SELECT max(name) FROM slot WHERE name LIKE '%/english' AND state='read'"
                      ).fetchone()[0]
    if not last:
        return 30
    gap = now - datetime.strptime(last[:14], "%Y%m%d%H%M%S").replace(tzinfo=UTC)
    return min(168, max(30, int(gap / timedelta(hours=1)) + 4))


def collect(data: Path, *, hours: int | None = None, days: int = 0, every: int = 60,
            client: Client | None = None) -> dict:
    """Feeds, then every GDELT file of the last hours, then older days in steps of every minutes."""
    data = Path(data)
    data.mkdir(parents=True, exist_ok=True)
    store, db, client = Store(data / "engine.db"), index(data), client or Client(spacing=0.1)
    store.db.execute("PRAGMA busy_timeout=30000")
    now = datetime.now(UTC)
    if hours is None:
        hours = hours_missed(db, now)
    report: dict = {"started_at": utcnow(), "feeds": feeds.fetch_all(client, store)}
    jobs = {"gdelt": (now - timedelta(hours=hours), now, gdelt.SLOT, False)}
    if days:
        first = (now - timedelta(days=days)).replace(hour=0, minute=0)
        jobs["gdelt_backfill"] = (first, now - timedelta(hours=hours), timedelta(minutes=every), True)
    for name, (start, end, step, old) in jobs.items():
        try:
            report[name] = collect_gdelt(store, db, client, start, end, step, backfilled=old)
        except Exception as exc:  # noqa: BLE001 - one failed part must not stop the others
            report[name] = {"error": f"{type(exc).__name__}: {exc}"}
    try:  # an extra: it confirms what headlines say, and its data set is a pilot
        report["article_text"] = article_text.collect(store, db, client, now - timedelta(hours=hours), now)
    except Exception as exc:  # noqa: BLE001
        report["article_text"] = {"skipped": f"{type(exc).__name__}: {exc}"}
    report["finished_at"] = utcnow()
    return report


