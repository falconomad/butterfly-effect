"""SQLite store. Documents are append-only, and the database itself enforces that."""

from __future__ import annotations

import hashlib
import json
import sqlite3
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

SCHEMA = """
CREATE TABLE IF NOT EXISTS document (
    id           INTEGER PRIMARY KEY,
    source       TEXT NOT NULL,
    source_key   TEXT NOT NULL,
    version      INTEGER NOT NULL,
    url          TEXT NOT NULL,
    title        TEXT NOT NULL,
    published_at TEXT NOT NULL,            -- as stated by the source; date or UTC time
    received_at  TEXT NOT NULL,            -- UTC, when this program first saw this version
    backfilled   INTEGER NOT NULL,         -- 1: loaded from an archive, so received_at is not evidence
    fingerprint  TEXT NOT NULL,
    payload      TEXT NOT NULL,            -- the source record as received, JSON
    UNIQUE (source, source_key, version)
);
CREATE INDEX IF NOT EXISTS document_published ON document (published_at);
CREATE TABLE IF NOT EXISTS job_run (
    id INTEGER PRIMARY KEY, job TEXT NOT NULL, started_at TEXT NOT NULL,
    finished_at TEXT, seen INTEGER, added INTEGER, error TEXT
);
CREATE TRIGGER IF NOT EXISTS document_no_update BEFORE UPDATE ON document
BEGIN SELECT RAISE(ABORT, 'documents are append-only'); END;
CREATE TRIGGER IF NOT EXISTS document_no_delete BEFORE DELETE ON document
BEGIN SELECT RAISE(ABORT, 'documents are append-only'); END;
"""


@dataclass(frozen=True)
class Document:
    source: str
    source_key: str
    url: str
    title: str
    published_at: str
    payload: dict

    @property
    def fingerprint(self) -> str:
        body = json.dumps(self.payload, sort_keys=True, ensure_ascii=False)
        return hashlib.sha256(body.encode()).hexdigest()


def utcnow() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


class Store:
    def __init__(self, path: str | Path) -> None:
        self.db = sqlite3.connect(path)
        self.db.row_factory = sqlite3.Row
        self.db.execute("PRAGMA journal_mode=WAL")
        self.db.executescript(SCHEMA)

    def add(self, doc: Document, *, backfilled: bool, received_at: str | None = None) -> bool:
        """Store doc unless its newest stored version is identical. True if a row was added."""
        last = self.db.execute(
            "SELECT version, fingerprint FROM document WHERE source=? AND source_key=?"
            " ORDER BY version DESC LIMIT 1",
            (doc.source, doc.source_key),
        ).fetchone()
        if last and last["fingerprint"] == doc.fingerprint:
            return False
        with self.db:
            self.db.execute(
                "INSERT INTO document (source, source_key, version, url, title, published_at,"
                " received_at, backfilled, fingerprint, payload) VALUES (?,?,?,?,?,?,?,?,?,?)",
                (
                    doc.source, doc.source_key, last["version"] + 1 if last else 1, doc.url,
                    doc.title, doc.published_at, received_at or utcnow(), int(backfilled),
                    doc.fingerprint, json.dumps(doc.payload, ensure_ascii=False),
                ),
            )
        return True

    def latest(self, source: str | None = None) -> list[sqlite3.Row]:
        return self.db.execute(
            "SELECT * FROM document d WHERE version = (SELECT max(version) FROM document"
            " WHERE source=d.source AND source_key=d.source_key)"
            " AND (?1 IS NULL OR source=?1) ORDER BY published_at, source_key",
            (source,),
        ).fetchall()

    def run(self, job: str, docs, *, backfilled: bool) -> tuple[int, int]:
        """Store an iterable of documents and log the run, including a failed one."""
        with self.db:
            run_id = self.db.execute(
                "INSERT INTO job_run (job, started_at) VALUES (?,?)", (job, utcnow())
            ).lastrowid
        seen = added = 0
        error = None
        try:
            for doc in docs:
                seen += 1
                added += self.add(doc, backfilled=backfilled)
        except Exception as exc:
            error = f"{type(exc).__name__}: {exc}"
            raise
        finally:
            with self.db:
                self.db.execute(
                    "UPDATE job_run SET finished_at=?, seen=?, added=?, error=? WHERE id=?",
                    (utcnow(), seen, added, error, run_id),
                )
        return seen, added
