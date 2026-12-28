"""Reads GDELT's news files and keeps headlines that may name an S&P 500 company.

The engine's own collection (events_collect.py) keeps headlines on world events and drops nearly all
company news, so this module reads the files itself. It works when the engine's reader does not run.
Only the page title, address, time, language and the list of organisations are read. No article text.
"""

from __future__ import annotations

import gzip
import json
import re
import time
import zipfile
from collections.abc import Iterable, Iterator
from concurrent.futures import ProcessPoolExecutor
from dataclasses import asdict, dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path

import httpx

from .. import event_rules
from ..http import Client
from ..sources import gdelt
from .names import LANGUAGES, Names

STREAMS = {"english": "", "translated": ".translation"}
FEW = {  # the English stream also holds pages in other languages. Two of these words give it away.
    "eng": "the of and to for in on with is as at after from by its",
    "deu": "der die das und für mit von auf ist im dem den nach bei ein eine",
    "fra": "le la les des et du pour dans une est sur avec au aux",
    "spa": "el la los las de y para con por una en del al que su",
    "ita": "il lo gli di e per con una della nel che alla dal sul",
    "por": "o os as do da e para com uma no na em ao que dos",
    "nld": "de het een en van voor met op is niet bij naar uit"}
SKIP = {"digg.com", "motorward.com"}    # link lists and offers of machine parts, thousands of them
FEW = {k: set(v.split()) for k, v in FEW.items()}


@dataclass(frozen=True)
class Article:
    url: str
    domain: str
    title: str
    language: str             # three letters, as GDELT writes it
    published_at: str
    seen_at: str              # when GDELT saw it
    organisations: list[str]  # named on the page, by GDELT
    sketch: list[int]         # a fingerprint of the text, see sources/gdelt.py


def language_of(title: str, stated: str) -> str:
    """The stated language, unless the small words of an "English" headline say another one."""
    if stated != "eng":
        return stated
    words = set(re.findall(r"[^\W\d_]+", title.lower()))
    votes = {k: len(words & v) for k, v in FEW.items()}
    best = max(votes, key=votes.get)
    return best if votes[best] >= 2 and votes[best] >= votes["eng"] + 2 else "eng"


def to_article(row: list[str], names: Names) -> Article | None:
    if len(row) < 27 or row[2] != "1" or not (found := gdelt._TITLE.search(row[26])):
        return None
    language = row[25][6:9] if row[25].startswith("srclc:") else "eng"
    if language not in LANGUAGES or not row[4].startswith(("http://", "https://")):
        return None
    title = event_rules.clean(found[1])
    if not names.possible(title, language):
        return None
    domain, seen = row[3].lower(), gdelt._time(row[1])
    title = event_rules.strip_site(title, domain)
    if not (8 if language == "jpn" else 15) <= len(title) <= 300 or not names.possible(title, language):
        return None
    stamp = gdelt._STAMP.search(row[26])
    try:
        printed = gdelt._time(stamp[1]) if stamp else None
        if gdelt.stale(row[4], stamp[1] if stamp else None, seen):
            return None
    except ValueError:
        printed = None
    use = printed if printed and seen - timedelta(days=3) <= printed <= seen else seen
    organisations = list(dict.fromkeys(n for n, _ in gdelt._offsets(row[14])))[:25]
    return Article(row[4], domain, title, language_of(title, language), use.isoformat(),
                   seen.isoformat(), organisations, gdelt.text_sketch(gdelt._offsets(row[23])))


def read_slot(name: str, client: Client | None = None) -> list[Article]:
    """The kept pages of one file. name: "20261228120000/english"."""
    slot, _, stream = name.partition("/")
    data = (client or Client(spacing=0.05)).get(f"{gdelt.BASE}{slot}{STREAMS[stream]}.gkg.csv.zip").content
    names = _names()
    return [a for row in gdelt.rows(data) if (a := to_article(row, names))]


_KEPT: list[Names] = []


def _names() -> Names:
    if not _KEPT:
        _KEPT.append(Names())
    return _KEPT[0]


def _job(job: tuple[str, str | None]) -> tuple[str, list[Article] | None, str]:
    """One file, in a process of its own. With a folder, what was kept is also written there."""
    name, folder = job
    held = Path(folder) / f"{name.replace('/', '-')}.json.gz" if folder else None
    if held and held.exists():
        with gzip.open(held, "rt", encoding="utf-8") as f:
            return name, [Article(**a) for a in json.load(f)], ""
    try:
        found = read_slot(name)
    except (httpx.HTTPError, zipfile.BadZipFile, ValueError) as exc:
        return name, None, type(exc).__name__
    if held:
        part = held.with_suffix(".part")
        with gzip.open(part, "wt", encoding="utf-8") as f:
            json.dump([asdict(a) for a in found], f, ensure_ascii=False)
        part.replace(held)
    return name, found, ""


def slots(start: datetime, end: datetime) -> list[str]:
    """Names of all files from start to end, newest first, so that a stopped run has the latest."""
    return [f"{at:%Y%m%d%H%M%S}/{stream}" for at in reversed(gdelt.slots(start, end))
            for stream in STREAMS]


def fetch(wanted: Iterable[str], *, workers: int = 4, folder: Path | None = None,
          stop_after: float | None = None) -> Iterator[tuple[str, list[Article] | None, str]]:
    """(name, articles, error) for each file. A missing file gives None and does not stop the rest."""
    if folder:
        folder.mkdir(parents=True, exist_ok=True)
    begun, jobs = time.monotonic(), [(n, str(folder) if folder else None) for n in wanted]
    with ProcessPoolExecutor(workers) as pool:
        for start in range(0, len(jobs), workers * 8):
            if stop_after and time.monotonic() - begun > stop_after:
                return
            yield from pool.map(_job, jobs[start:start + workers * 8], chunksize=2)


def now() -> datetime:
    return datetime.now(UTC)
