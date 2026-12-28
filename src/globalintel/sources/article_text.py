"""Pieces of article text from the GDELT Global Relationship Graph, to confirm what a headline says.

GDELT gives, for part of the English pages, every verb with up to six words before and after it. We
read the pieces of pages that we already keep, and store only what the reader makes of them: country,
effect and in how many pieces. The pieces themselves are thrown away, so no article text is stored.

Tested on 203 labelled headlines (docs/reader.md): alone the pieces are a bad witness, right in about
4 of 10 cases. But when headline and text say the same, it was right every time. So they only confirm.
The data set is a pilot of GDELT. Without it everything works as before.
"""

from __future__ import annotations

import gzip
import json
import zlib
from collections import Counter, defaultdict
from datetime import UTC, datetime, timedelta

import httpx

from ..http import Client

BASE = "https://data.gdeltproject.org/gdeltv3/grg/"
MINUTES = (1, 2)    # after each quarter of an hour. The files of the other minutes hold nearly nothing
MOST_PIECES = 120   # of one page
LEAST_WORDS = 6
TOLD = 0.5          # sureness of the reader from which a piece tells of an effect
MOST_UNZIPPED = 200_000_000  # far above any real file; stops a zip bomb

TABLE = """
CREATE TABLE IF NOT EXISTS article_text (   -- what the text of a page tells, never the text
    url TEXT PRIMARY KEY, read_at TEXT NOT NULL, pieces INTEGER NOT NULL, effects TEXT NOT NULL);
"""


def pieces(data: bytes, wanted: set[str]) -> dict[str, list[str]]:
    """Page address -> its pieces, for the pages that we keep."""
    unzip = zlib.decompressobj(wbits=31)
    text = unzip.decompress(data, MOST_UNZIPPED)
    if unzip.unconsumed_tail:
        raise ValueError("the file unpacks to too much; refused")
    found = defaultdict(list)
    for line in text.decode("utf-8", "replace").split("\n"):
        if '"urls"' not in line:
            continue
        try:
            row = json.loads(line)
        except ValueError:
            continue
        said = " ".join(f"{row.get('pre', '')} {row.get('verb', '')} {row.get('post', '')}".split())
        if len(said.split()) >= LEAST_WORDS:
            for page in row["urls"]:
                if page.get("url") in wanted:
                    found[page["url"]].append(said)
    return found


def collect(store, db, client: Client, start: datetime, end: datetime, stories=None) -> dict:
    """Reads the files of each quarter hour once. stories: the reader (readings.Stories)."""
    from ..readings import Stories
    from .gdelt import slots
    if stories is None:
        if not Stories.ready():
            return {"skipped": "the reader is not installed"}
        stories = Stories(fast=True)
    db.executescript(TABLE)
    done = {name for (name,) in db.execute("SELECT name FROM slot WHERE name LIKE '%/text'")}
    since = (start - timedelta(days=1)).isoformat()
    wanted = {url for (url,) in store.db.execute(
        "SELECT url FROM document WHERE source='gdelt' AND published_at >= ?"
        " AND json_extract(payload, '$.language') = 'en'", (since,))}
    report = {"files_read": 0, "files_missing": 0, "pages": 0}
    for slot in slots(start, end):
        name = f"{slot:%Y%m%d%H%M%S}/text"
        if name in done:
            continue
        held: dict[str, list[str]] = defaultdict(list)
        got = 0
        for minute in MINUTES:
            try:
                answer = client.get(f"{BASE}{slot + timedelta(minutes=minute):%Y%m%d%H%M%S}.grg.vcn.json.gz")
                for url, said in pieces(answer.content, wanted).items():
                    held[url] += said
                got += 1
            except (httpx.HTTPError, ValueError, zlib.error, gzip.BadGzipFile):
                report["files_missing"] += 1
        report["files_read"] += got
        if not got and slot > datetime.now(UTC) - timedelta(hours=6):
            continue    # it may still come
        now, rows = datetime.now(UTC).isoformat(timespec="seconds"), []
        held = {url: list(dict.fromkeys(said))[:MOST_PIECES] for url, said in held.items()}
        stories.learn(piece for said in held.values() for piece in said)
        for url, said in held.items():
            told = Counter(f"{country} {effect}" for piece in said
                           for (country, effect), sure in stories.read[piece][1].items() if sure > TOLD)
            rows.append((url, now, len(said), json.dumps(told, sort_keys=True)))
        stories.read.clear()
        report["pages"] += len(rows)
        with db:
            db.executemany("INSERT OR REPLACE INTO article_text VALUES (?,?,?,?)", rows)
            db.execute("INSERT OR REPLACE INTO slot VALUES (?,?,?)",
                       (name, now, "read" if got else "missing"))
    return report


def told(db) -> dict[str, set[tuple[str, str]]]:
    """Page address -> the effects that its text tells of."""
    db.executescript(TABLE)
    return {url: {tuple(key.split(" ", 1)) for key in json.loads(effects)}
            for url, effects in db.execute("SELECT url, effects FROM article_text WHERE effects != '{}'")}
