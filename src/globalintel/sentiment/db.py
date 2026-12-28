"""HOME/sentiment.db: opening it, and bringing its tables up to date step by step."""

from __future__ import annotations

import contextlib
import re
import sqlite3
from collections.abc import Iterator
from datetime import UTC, datetime
from pathlib import Path

FILE = "sentiment.db"
STEPS = Path(__file__).parent / "migrations"


def utcnow() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


def steps() -> list[tuple[int, Path]]:
    found = sorted((int(re.match(r"\d+", p.name)[0]), p) for p in STEPS.glob("[0-9]*.sql"))
    if [n for n, _ in found] != list(range(1, len(found) + 1)):
        raise RuntimeError("The steps in sentiment/migrations must be numbered 1, 2, 3 without a gap.")
    return found


def migrate(db: sqlite3.Connection) -> int:
    """Apply the steps that are missing. Each one is done in full or not at all."""
    have = db.execute("PRAGMA user_version").fetchone()[0]
    todo = steps()
    if have > len(todo):
        raise RuntimeError(f"The database is at step {have}, this program knows only {len(todo)}.")
    for number, path in todo[have:]:
        try:
            db.executescript(f"BEGIN IMMEDIATE;\n{path.read_text(encoding='utf-8')}\nPRAGMA user_version={number};\nCOMMIT;")
        except sqlite3.Error:
            if db.in_transaction:
                db.execute("ROLLBACK")
            raise
    return len(todo)


def connect(data: Path) -> sqlite3.Connection:
    data = Path(data)
    data.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(data / FILE, timeout=60)
    db.row_factory = sqlite3.Row
    db.execute("PRAGMA journal_mode=WAL")
    db.execute("PRAGMA synchronous=NORMAL")
    migrate(db)
    return db


def read_only(data: Path) -> sqlite3.Connection:
    db = sqlite3.connect(f"file:{Path(data) / FILE}?mode=ro", uri=True, timeout=30, check_same_thread=False)
    db.row_factory = sqlite3.Row
    return db


class Count:
    seen = added = 0


@contextlib.contextmanager
def job(db: sqlite3.Connection, name: str) -> Iterator[Count]:
    """Notes a run of one part, also a failed one."""
    with db:
        number = db.execute("INSERT INTO job (name, begun_at) VALUES (?,?)", (name, utcnow())).lastrowid
    count, error = Count(), None
    try:
        yield count
    except BaseException as exc:
        error = f"{type(exc).__name__}: {str(exc)[:300]}"
        raise
    finally:
        with db:
            db.execute("UPDATE job SET ended_at=?, seen=?, added=?, error=? WHERE id=?",
                       (utcnow(), count.seen, count.added, error, number))
