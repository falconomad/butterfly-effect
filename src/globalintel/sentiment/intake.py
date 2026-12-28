"""From news files to records: the article, the companies in its headline, and the tone of the words."""

from __future__ import annotations

import csv
import hashlib
import json
import re
import sqlite3
from collections import defaultdict
from collections.abc import Iterable, Iterator
from datetime import UTC, datetime, timedelta
from functools import cache

from . import RULES, TABLES
from .collect import SKIP, Article
from .db import Count, job, utcnow
from .mentions import assign
from .names import LANGUAGES, Names
from .tone import ToneModel

SAME_TEXT = timedelta(days=3)      # a copy comes within three days
SAME_MARKS = 4                     # of at most 8 marks of a text, see gdelt.text_sketch
GIVE_UP = timedelta(days=1)        # a file that is missing for a day will not come


def number(text: str) -> int:
    """A text as a number that fits a database column. The same in every run."""
    return int.from_bytes(hashlib.blake2b(text.encode(), digest_size=8).digest(), "big", signed=True)


def title_key(title: str) -> int:
    return number(re.sub(r"[\W_]+", "", title.lower())[:100])


@cache
def company_ids() -> dict[str, str]:
    with (TABLES / "full_names.csv").open(encoding="utf-8", newline="") as f:
        return {r["ticker"]: r["cik"] for r in csv.DictReader(f) if r["cik"]}


class Copies:
    """Finds the first article with the same text. Holds the last three days in memory."""

    def __init__(self, db: sqlite3.Connection, start: str, end: str) -> None:
        self.titles: dict[int, tuple[str, int]] = {}
        self.marks: dict[int, dict[int, str]] = defaultdict(dict)
        for row in db.execute("SELECT text_id, title_key, sketch, seen_at FROM article WHERE seen_at BETWEEN ? AND ?"
                              " ORDER BY id", (start, end)):
            self.add(row["text_id"], row["title_key"], json.loads(row["sketch"]), row["seen_at"])

    def add(self, text_id: int, key: int, sketch: list[int], seen: str) -> None:
        self.titles.setdefault(key, (seen, text_id))
        for mark in sketch:
            self.marks[mark].setdefault(text_id, seen)

    def find(self, key: int, sketch: list[int], seen: str) -> int | None:
        at = datetime.fromisoformat(seen)

        def near(other: str) -> bool:
            return abs(at - datetime.fromisoformat(other)) <= SAME_TEXT

        if (held := self.titles.get(key)) and near(held[0]):
            return held[1]
        votes: dict[int, int] = defaultdict(int)
        for mark in sketch:
            for text_id, when in self.marks.get(mark, {}).items():
                if near(when):
                    votes[text_id] += 1
        best = max(votes, key=lambda n: (votes[n], -n), default=None)
        return best if best is not None and votes[best] >= SAME_MARKS else None


def store(db: sqlite3.Connection, names: Names, copies: Copies, slot: str, articles: list[Article],
          count: Count, *, backfilled: bool) -> None:
    """One news file in one step: either all of it is stored, or nothing and it is read again."""
    now, ids = utcnow(), company_ids()
    with db:
        kept = 0
        for a in articles:
            count.seen += 1
            if a.domain in SKIP:
                continue
            found = names.find(a.title, a.language, a.organisations)
            if not found or db.execute("SELECT 1 FROM article WHERE url=?", (a.url,)).fetchone():
                continue
            key = title_key(a.title)
            text_id = copies.find(key, a.sketch, a.seen_at)
            at = datetime.fromisoformat(a.published_at).astimezone(UTC)
            new = db.execute("SELECT coalesce(max(id), 0) + 1 FROM article").fetchone()[0]
            db.execute("INSERT INTO article VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)", (
                new, a.url, a.domain, a.title, LANGUAGES[a.language], at.isoformat(), a.seen_at, now, int(backfilled),
                f"{at:%Y-%m-%d}", text_id or new, key, json.dumps(a.sketch), json.dumps(names.ours(a.organisations), ensure_ascii=False)))
            copies.add(text_id or new, key, a.sketch, a.seen_at)
            _mentions(db, new, a.title, found, ids, now)
            kept += 1
            count.added += 1
        db.execute("INSERT OR IGNORE INTO slot VALUES (?,?,?,?)", (slot, "read", kept, now))


def _mentions(db: sqlite3.Connection, article: int, title: str, found: list, ids: dict[str, str], now: str) -> None:
    db.executemany("INSERT OR IGNORE INTO mention VALUES (?,?,?,?,?,?,?,?,?,?,?,?)", [
        (article, m.found.ticker, RULES, ids[m.found.ticker], m.found.name, m.found.proof, m.use,
         m.text or None, number(m.text) if m.text else None, m.sure, m.why, now) for m in assign(title, found)])


def take(db: sqlite3.Connection, files: Iterable[tuple[str, list[Article] | None, str]], *,
         backfilled: bool, name: str = "collect") -> dict:
    """Stores the news files as they come. A stopped run goes on with the files that are missing."""
    names, copies, missing, read = Names(), None, [], 0
    with job(db, name) as count:
        for slot, articles, _error in files:
            at = datetime.strptime(slot[:14], "%Y%m%d%H%M%S").replace(tzinfo=UTC)
            if articles is None:
                missing.append(slot)
                if at < datetime.now(UTC) - GIVE_UP:
                    with db:
                        db.execute("INSERT OR IGNORE INTO slot VALUES (?,?,0,?)", (slot, "missing", utcnow()))
                continue
            if copies is None or read % 200 == 0:    # the days around this file, and no more
                copies = Copies(db, (at - 2 * SAME_TEXT).isoformat(), (at + SAME_TEXT).isoformat())
            store(db, names, copies, slot, articles, count, backfilled=backfilled)
            read += 1
        if not read and missing:
            raise RuntimeError(f"None of the {len(missing)} news files could be read.")
    return {"files_read": read, "files_missing": len(missing), "headlines_seen": count.seen,
            "articles_new": count.added}


def assign_again(db: sqlite3.Connection) -> int:
    """After new name rules: a second record for each article, beside the old one."""
    names, ids, now = Names(), company_ids(), utcnow()
    codes, done = {v: k for k, v in LANGUAGES.items()}, 0
    with job(db, "assign again") as count:
        while rows := db.execute("SELECT id, title, language, organisations FROM article a WHERE id > ? ORDER BY id LIMIT 2000",
                                 (done,)).fetchall():
            with db:
                for row in rows:
                    found = names.find(row["title"], codes[row["language"]], json.loads(row["organisations"]))
                    _mentions(db, row["id"], row["title"], found, ids, now)
            count.seen += len(rows)
            done = rows[-1]["id"]
    return count.seen


def _pieces(rows: list, size: int) -> Iterator[list]:
    for start in range(0, len(rows), size):
        yield rows[start:start + size]


def read_tones(db: sqlite3.Connection, model: ToneModel, *, most: int | None = None, piece: int = 512) -> dict:
    """The tone of every text that this model has not read yet, newest first. Saved piece by piece."""
    todo = db.execute("""SELECT m.said_key, m.said, max(a.published_at) AS at FROM mention m JOIN article a ON a.id = m.article_id
        WHERE m.use = 'about' AND m.rules = ? AND NOT EXISTS
          (SELECT 1 FROM tone t WHERE t.said_key = m.said_key AND t.model = ?)
        GROUP BY m.said_key ORDER BY at DESC, m.said_key LIMIT ?""", (RULES, model.version, most or -1)).fetchall()
    with job(db, "tone") as count:
        for rows in _pieces(todo, piece):
            tones = model.read([r["said"] for r in rows])
            now = utcnow()
            with db:
                db.executemany("INSERT OR IGNORE INTO tone VALUES (?,?,?,?,?,?,?)", [
                    (r["said_key"], model.version, t.negative, t.neutral, t.positive, t.label, now)
                    for r, t in zip(rows, tones, strict=True)])
            count.seen += len(rows)
            count.added += len(rows)
    return {"texts_read": count.added}


def flag(db: sqlite3.Connection, url: str, ticker: str, should_be: str, by: str, note: str | None = None) -> int:
    """A person says that a reading is wrong. It is kept for the next check of the model, no more."""
    row = db.execute("SELECT article_id, label, model FROM reading WHERE url=? AND ticker=? AND label IS NOT NULL"
                     " ORDER BY read_at DESC LIMIT 1", (url, ticker)).fetchone()
    if row is None:
        raise ValueError("There is no reading of this article for this company.")
    with db:
        return db.execute("INSERT INTO flag (article_id, ticker, model, was, should_be, note, said_by, said_at)"
                          " VALUES (?,?,?,?,?,?,?,?)", (row["article_id"], ticker, row["model"], row["label"],
                                                       should_be, note, by, utcnow())).lastrowid
