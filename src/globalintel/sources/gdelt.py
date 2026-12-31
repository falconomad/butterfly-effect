"""GDELT 2.0: worldwide news metadata, every 15 minutes, in two streams.

One stream covers English pages, the other covers 65 languages that GDELT machine-translates for
its own coding. We read two files per slot and stream: the "gkg" file (page title, names, places)
and the "export" file (who did what to whom, as CAMEO codes). We never fetch the articles, and we
store no article text. Terms: free for any use, with a citation and a link (docs/news.md).

Only pages whose headline matches a word rule in event_rules.py are kept, about 4 in 100.
"""

from __future__ import annotations

import csv
import io
import re
import zipfile
import zlib
from collections import defaultdict
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from itertools import pairwise

import httpx

from .. import event_rules as rules
from .. import places
from ..http import Client
from ..store import Document

SOURCE = "gdelt"
BASE = "https://data.gdeltproject.org/gdeltv2/"
STREAMS = {"english": "", "translated": ".translation"}
SLOT = timedelta(minutes=15)
LATE = timedelta(hours=3)          # the translated stream comes one to two hours after the slot
MAX_UNZIPPED = 400_000_000         # far above any real file (about 40 MB); stops a zip bomb
LEAD = 700                         # characters from the start of the page that we call its lead
LANGUAGE = {
    "eng": "en", "spa": "es", "fra": "fr", "deu": "de", "ita": "it", "por": "pt", "nld": "nl",
    "rus": "ru", "ukr": "uk", "pol": "pl", "ces": "cs", "slk": "sk", "slv": "sl", "hrv": "hr",
    "srp": "sr", "bos": "bs", "bul": "bg", "mkd": "mk", "ron": "ro", "hun": "hu", "ell": "el",
    "tur": "tr", "axe": "az", "aze": "az", "sqi": "sq", "ara": "ar", "fas": "fa", "heb": "he",
    "urd": "ur", "hin": "hi", "ben": "bn", "tam": "ta", "tel": "te", "mal": "ml", "kan": "kn",
    "mar": "mr", "guj": "gu", "pan": "pa", "nep": "ne", "sin": "si", "zho": "zh", "jpn": "ja",
    "kor": "ko", "vie": "vi", "tha": "th", "ind": "id", "msa": "ms", "fil": "tl", "swe": "sv",
    "nor": "no", "dan": "da", "fin": "fi", "isl": "is", "est": "et", "lav": "lv", "lit": "lt",
    "kaz": "kk", "hye": "hy", "kat": "ka", "mon": "mn", "cat": "ca", "glg": "gl", "eus": "eu",
    "afr": "af", "swa": "sw", "som": "so", "amh": "am"}
THEMES = {  # the few GDELT themes that say something about the economy or a conflict
    "SANCTIONS", "BLOCKADE", "ECON_TRADE_DISPUTE", "EPU_CATS_TRADE_POLICY", "ECON_CENTRALBANK",
    "ECON_INTEREST_RATES", "EPU_CATS_MONETARY_POLICY", "ECON_INFLATION", "ECON_OILPRICE", "ENV_OIL",
    "ENV_NATURALGAS", "WB_2299_PIPELINES", "WB_698_TRADE", "WB_167_PORTS", "MARITIME_INCIDENT",
    "MARITIME", "ARMEDCONFLICT", "CEASEFIRE", "DRONES", "ELECTION", "RESIGNATION", "PROTEST",
    "STATE_OF_EMERGENCY", "NEGOTIATIONS", "POWER_OUTAGE", "NATURAL_DISASTER_EARTHQUAKE",
    "NATURAL_DISASTER_FLOOD", "CYBER_ATTACK", "ECON_DEBT", "ECON_TAXATION", "ECON_BANKRUPTCY",
    "EPU_CATS_REGULATION", "WB_509_NUCLEAR_ENERGY", "TERROR", "MILITARY"}
NEEDS_COUNTRY = {"politics", "election", "diplomacy", "conflict", "disaster", "economic_policy",
                 "regulation"}
LOCAL_STILL_COUNTS = {"infrastructure_attack", "export_control", "sanctions", "tariff", "shipping",
                      "trade_agreement", "technology"}
_URL_DATE = re.compile(r"/(20\d\d)[/-]?(0[1-9]|1[0-2])(?:[/-]?(0[1-9]|[12]\d|3[01]))?(?!\d)")
_TITLE = re.compile(r"<PAGE_TITLE>(.*?)</PAGE_TITLE>", re.DOTALL)
_STAMP = re.compile(r"<PAGE_PRECISEPUBTIMESTAMP>(\d{14})</PAGE_PRECISEPUBTIMESTAMP>")

csv.field_size_limit(10_000_000)


def _time(digits: str) -> datetime:
    return datetime.strptime(digits, "%Y%m%d%H%M%S").replace(tzinfo=UTC)


def slots(start: datetime, end: datetime, step: timedelta = SLOT) -> list[datetime]:
    """The quarter hours from start to end, one every step."""
    first = start.replace(minute=start.minute // 15 * 15, second=0, microsecond=0)
    found = []
    while first <= end:
        found.append(first)
        first += step
    return found


def rows(data: bytes) -> Iterator[list[str]]:
    """The lines of a zipped, tab-separated file."""
    with zipfile.ZipFile(io.BytesIO(data)) as box:
        name = box.infolist()[0]
        if name.file_size > MAX_UNZIPPED:
            raise ValueError(f"{name.filename} unpacks to {name.file_size} bytes; refused")
        text = box.read(name).decode("utf-8", "replace")
    for line in text.split("\n"):
        if line:
            yield line.split("\t")


def acts(export: Iterator[list[str]]) -> dict[str, dict]:
    """Per page address: the coded acts. The most mentioned act comes first."""
    found = defaultdict(list)
    for row in export:
        if len(row) >= 61 and row[25] == "1":  # root events: the page's main acts
            pair = [places.FROM_ISO3.get(row[7], ""), places.FROM_ISO3.get(row[17], "")]
            names = [n.title() for n in (row[6], row[16]) if n]
            found[row[60]].append((-int(row[31] or 0), row[26], pair, names, float(row[30] or 0)))
    result = {}
    for url, items in found.items():
        items.sort(key=lambda i: (i[0], i[1]))
        result[url] = {
            "cameo": list(dict.fromkeys(i[1] for i in items))[:4],
            "pairs": [p for p in dict.fromkeys(tuple(i[2]) for i in items) if any(p)][:3],
            "actors": list(dict.fromkeys(n for i in items for n in i[3]))[:5],
            "goldstein": round(sum(i[4] for i in items) / len(items), 1)}
    return result


def _offsets(field: str) -> list[tuple[str, int]]:
    pairs = (part.rpartition(",") for part in field.split(";"))
    return [(name, int(at)) for name, _, at in pairs if name and at.isdigit()]


def text_sketch(names: list[tuple[str, int]]) -> list[int]:
    """A fingerprint of the page's text, built from names and the distances between them.

    Two pages share an entry only if they have the same two names the same number of characters
    apart. That happens when both print the same text, whatever headline each of them puts on it.
    """
    marks = {zlib.crc32(f"{a}|{b}|{j - i}".encode())
             for (a, i), (b, j) in pairwise(names) if a != b}
    return sorted(marks)[:8]


def stale(url: str, stamp: str | None, seen: datetime) -> bool:
    """True if the page's own date, or the date in its address, is more than three days old."""
    if stamp and _time(stamp) < seen - timedelta(days=3):
        return True
    if match := _URL_DATE.search(url):
        year, month, day = int(match[1]), int(match[2]), match[3]
        if day:
            try:
                return datetime(year, month, int(day), tzinfo=UTC) < seen - timedelta(days=4)
            except ValueError:
                return False
        return (seen.year - year) * 12 + seen.month - month > 1
    return False


def to_document(row: list[str], coded: dict[str, dict]) -> Document | None:
    """One line of a gkg file as a document, or None if its headline is not on our subjects."""
    if len(row) < 27 or row[2] != "1" or not (found := _TITLE.search(row[26])):
        return None
    seen, domain, url = _time(row[1]), row[3].lower(), row[4]
    if not url.startswith(("http://", "https://")):
        return None
    language = row[25][6:9] if row[25].startswith("srclc:") else "eng"
    title = rules.strip_site(rules.clean(found[1]), domain)
    if not 20 <= len(title) <= 300 and not (language in ("zho", "jpn", "kor") and len(title) >= 8):
        return None
    if language == "eng" and rules.NOT_NEWS.search(title):
        return None
    kind = rules.category(title, language)
    if not kind:
        return None
    if (language == "eng" and kind not in LOCAL_STILL_COUNTS and rules.US_STATE.search(title)
            and not places.in_title(rules.US_STATE.sub(" ", title))):
        return None
    stamp = _STAMP.search(row[26])
    stamp = stamp[1] if stamp else None
    try:
        if stale(url, stamp, seen):
            return None
        printed = _time(stamp) if stamp else None
    except ValueError:
        printed = None
    where = []
    for block in row[10].split(";"):
        part = block.split("#")
        if len(part) >= 9 and part[8].isdigit() and int(part[8]) < LEAD:
            # A bare "Congo" is coded as the Republic. Headlines nearly always mean the DR Congo.
            code = "CD" if part[1] == "Congo" else places.FROM_FIPS.get(part[2], "")
            where.append((int(part[8]), code, part[1], part[0]))
    where.sort()
    named = places.in_title(title) if language == "eng" else []
    lead = [code for _, code, _, _ in where if code]
    if (kind in NEEDS_COUNTRY or language != "eng") and not named and not lead:
        return None
    spot = next((name for _, _, name, level in where if level in "34"), None)
    names = _offsets(row[23])
    act = coded.get(url, {})
    payload = {
        "domain": domain, "language": LANGUAGE.get(language, language), "seen": seen.isoformat(),
        "category": kind, "commentary": bool(language == "eng" and rules.COMMENTARY.search(title)),
        "title_countries": named, "lead_countries": list(dict.fromkeys(lead))[:6],
        "place": spot,
        "names": list(dict.fromkeys(n for n, at in names if at < LEAD))[:8],
        "people": list(dict.fromkeys(n for n, at in _offsets(row[12]) if at < LEAD))[:5],
        "organisations": list(dict.fromkeys(n for n, at in _offsets(row[14]) if at < LEAD))[:5],
        "themes": sorted({n for n, at in _offsets(row[8]) if at < LEAD} & THEMES),
        "sketch": text_sketch(names), **act}
    if language != "eng":
        payload["concepts"] = sorted(rules.concepts(title, language))
    use = printed if printed and seen - timedelta(days=3) <= printed <= seen else seen
    return Document(source=SOURCE, source_key=url, url=url, title=title,
                    published_at=use.isoformat(), payload=payload)


def slot_documents(client: Client, slot: datetime, stream: str) -> list[Document]:
    """The kept pages of one slot. Pages that repeat a headline are folded into the first one."""
    name = f"{BASE}{slot:%Y%m%d%H%M%S}{STREAMS[stream]}"
    coded = acts(rows(client.get(f"{name}.export.CSV.zip").content))
    found: dict[tuple, Document] = {}
    for row in rows(client.get(f"{name}.gkg.csv.zip").content):
        if doc := to_document(row, coded):
            key = (re.sub(r"\W", "", doc.title.lower()), doc.payload["language"])
            if first := found.get(key):
                also = first.payload.setdefault("copies", [])
                if doc.payload["domain"] not in (*also, first.payload["domain"]) and len(also) < 40:
                    also.append(doc.payload["domain"])
            else:
                found[key] = doc
    return list(found.values())


def fetch(client: Client, start: datetime, end: datetime, *, step: timedelta = SLOT,
          streams: tuple[str, ...] = tuple(STREAMS), skip: set[str] = frozenset(),
          report: dict | None = None) -> Iterator[Document]:
    """Documents from start to end, oldest first. A missing file is counted, not fatal.

    skip holds "<slot>/<stream>" names that are already stored. report collects what was read.
    """
    report = report if report is not None else {}
    report.update(read=[], missing=[], pages=0)
    for slot in slots(start, end, step):
        for stream in streams:
            name = f"{slot:%Y%m%d%H%M%S}/{stream}"
            if name in skip:
                continue
            try:
                docs = slot_documents(client, slot, stream)
            except (httpx.HTTPError, zipfile.BadZipFile, ValueError) as exc:
                report["missing"].append(f"{name}: {type(exc).__name__}")
                continue
            report["read"].append(name)
            report["pages"] += len(docs)
            yield from docs
