"""OFAC sanctions: today's lists, and the dated history of additions, removals and changes.

The history has two parts that meet without overlap. The yearly text files name the changes to the
SDN list from 2016. The structured archive starts with the full state of all lists on BASELINE and
then has one file for each publication.
"""

from __future__ import annotations

import csv
import hashlib
import io
import re
import xml.etree.ElementTree as ET
from collections.abc import Iterable, Iterator, Mapping
from datetime import date, datetime

from ..http import Client
from ..store import Document
from .screening_list import MAX_REMOVED, with_removals
from .white_house import parse_xml

SERVICE = "https://sanctionslistservice.ofac.treas.gov"
LISTS = {"ofac_sdn": "SDN.CSV", "ofac_consolidated": "CONS_PRIM.CSV"}
COLUMNS = [
    "ent_num", "name", "type", "programs", "title", "call_sign", "vessel_type", "tonnage",
    "gross_registered_tonnage", "vessel_flag", "vessel_owner", "remarks",
]
CHANGE = "ofac_change"
ARCHIVE_START = date(2023, 9, 29)  # when the archive's first file was put online
BASELINE = date(2022, 9, 22)
NS = "{https://www.treasury.gov/ofac/DeltaFile/1.0}"

TEXT = "ofac_change_text"
TEXT_URL = "https://www.treasury.gov/ofac/downloads/sdnnew{:%y}.txt"
ACTIONS = {"added": "add", "removed": "remove", "changed": "change"}
SECTION = re.compile(
    r"^(\d\d/\d\d/\d\d):\s*$|^The following ((?:\[[^\]]+\]\s*)+)entries\s+have\s+been\s+"
    r"(added|removed|changed)(?:\s+(?:to|from)\s+OFAC's\s+SDN\s+List)?:\s*$", re.MULTILINE)
TAGS = r"((?:\[[^\[\]]+\]\s*)+)(?:\((?:Linked To: .*)?\))?\s*\.?"
ALIASES = re.compile(  # inside a "changed" section: names that an entity gained or lost
    r"^resulting\s+in\s+the\s+(?:following\s+new|removal\s+of\s+the\s+following)\s+"
    r"(?:\[[^\]]+\]\s*)+entries:\s*$", re.MULTILINE)
ENTRY_END = re.compile(TAGS + "$", re.DOTALL)


# Today's lists

def fetch_list(client: Client, source: str, stored: Iterable[Mapping],
               max_removed: float = MAX_REMOVED) -> Iterator[Document]:
    """Every entry of a list in LISTS now, and removals against stored = store.latest(source)."""
    url = f"{SERVICE}/api/PublicationPreview/exports/{LISTS[source]}"
    text = client.get(url).content.decode("utf-8-sig").rstrip("\x1a\r\n ")
    docs = []
    for values in csv.reader(io.StringIO(text, newline="")):
        if len(values) != len(COLUMNS) or not values[0].isdigit():
            raise RuntimeError(f"unexpected line after {len(docs)} entries: {values[:2]}")
        row = {k: v.strip() for k, v in zip(COLUMNS, values) if v.strip() not in ("", "-0-")}
        row["programs"] = row.get("programs", "").split("] [")
        docs.append(Document(source, row["ent_num"], url, row["name"], "", row))
    yield from with_removals(docs, stored, max_removed)


# The structured archive

def _text(element: ET.Element, path: str) -> str | None:
    return element.findtext("/".join(NS + step for step in path.split("/")))


def _items(entity: ET.Element, group: str, build) -> list[dict]:
    """build() of each child of a group, with the child's own action if it states one."""
    items = []
    for child in entity.iterfind(f"{NS}{group}/*"):
        item = {k: v for k, v in build(child).items() if v not in (None, [], "")}
        if child.get("action"):
            item["action"] = child.get("action")
        if item:  # in a change, a child without content only gives an id for context
            items.append(item)
    return items


def _value(child: ET.Element) -> dict:
    return {
        "name": child.text, "date_published": child.get("datePublished"),
        "old_date_published": child.get("oldDatePublished"),
    }


def _name(child: ET.Element) -> dict:
    return {
        "primary": _text(child, "isPrimary") == "true",
        "alias_type": _text(child, "aliasType"),
        "forms": [
            {k: v for k, v in (
                ("name", _text(t, "formattedFullName")), ("script", _text(t, "script")),
                ("action", t.get("action")),
            ) if v}
            for t in child.iterfind(f"{NS}translations/{NS}translation")
        ],
    }


def _address(child: ET.Element) -> dict:
    return {
        "country": _text(child, "country"),
        "parts": [
            {k: v for k, v in (
                ("type", _text(p, "type")), ("value", _text(p, "value")),
                ("action", p.get("action")),
            ) if v}
            for p in child.iter(NS + "addressPart")
        ],
    }


def _feature(child: ET.Element) -> dict:
    return {"type": _text(child, "type"), "value": _text(child, "value")}


def _identity(child: ET.Element) -> dict:
    return {
        "type": _text(child, "type"), "number": _text(child, "documentNumber"),
        "country": _text(child, "issuingCountry"),
    }


def _relationship(child: ET.Element) -> dict:
    related = child.find(NS + "relatedEntity")
    return {
        "type": _text(child, "type"),
        "entity_id": None if related is None else related.get("entityId"),
        "name": None if related is None else related.text,
    }


def _updates(entity: ET.Element) -> list[dict]:
    """Every single value that was corrected in place, with the old one."""
    return [
        {"field": e.tag.removeprefix(NS), "old": e.get("oldValue"), "new": e.text}
        for e in entity.iter() if e.get("action") == "update"
    ]


def _moved(items: list[dict], whole: str) -> tuple[list[str], list[str]]:
    """Names in items that were added and removed, alone or with the whole entity.

    OFAC sometimes removes and adds the same name in one step; that is no change.
    """
    added, removed = (
        [i["name"] for i in items if "name" in i and i.get("action", whole) == action]
        for action in ("add", "remove")
    )
    return [n for n in added if n not in removed], [n for n in removed if n not in added]


def changes(publication: int, archived_at: str, root: ET.Element) -> Iterator[Document]:
    """One document for each entity that a publication added, removed or changed."""
    stated = _text(root, "publicationInfo/datePublished")[:10]
    seen: set[str] = set()
    for entity in root.iterfind(f"{NS}entities/{NS}entity"):
        key = entity.get("id")
        if key in seen:
            raise RuntimeError(f"publication {publication} has entity {key} twice")
        seen.add(key)
        action = entity.get("action", "change")
        if action not in ("add", "remove", "change"):
            raise RuntimeError(f"publication {publication} has the unknown action {action!r}")
        if stated == BASELINE.isoformat() and publication == 1:
            action = "baseline"
        names = _items(entity, "names", _name)
        lists = _items(entity, "sanctionsLists", _value)
        programs = _items(entity, "sanctionsPrograms", _value)
        added, removed = _moved(programs, action)
        payload = {
            "publication_id": publication, "archived_at": archived_at, "date_published": stated,
            "publication_type": _text(root, "publicationInfo/publicationType"),
            "entity_id": key, "action": action,
            "entity_type": _text(entity, "generalInfo/entityType"),
            "title": _text(entity, "generalInfo/title"),
            "remarks": _text(entity, "generalInfo/remarks"),
            "lists": lists, "programs": programs,
            "programs_added": added,
            "programs_removed": removed,
            "sanctions_types": _items(entity, "sanctionsTypes", _value),
            "legal_authorities": _items(entity, "legalAuthorities", _value),
            "names": names,
            "addresses": _items(entity, "addresses", _address),
            "features": _items(entity, "features", _feature),
            "identity_documents": _items(entity, "identityDocuments", _identity),
            "relationships": _items(entity, "relationships", _relationship),
            "updates": _updates(entity),
        }
        primary = [f["name"] for n in names if n["primary"] for f in n["forms"] if "name" in f]
        yield Document(
            source=CHANGE,
            source_key=f"{publication}:{key}",
            url=f"{SERVICE}/changes/{publication}",
            title=f"{action}: {primary[0] if primary else f'OFAC entity {key}'}",
            published_at=stated,
            payload=payload,
        )


def fetch_changes(client: Client, since: date = ARCHIVE_START, today: date | None = None
                  ) -> Iterator[Document]:
    """Changes in the files that OFAC archived from since on, oldest first.

    The first file is not a change but the state of all lists on BASELINE; its action is
    "baseline". Do not count it as additions.
    """
    today = today or date.today()
    index = []
    for year in range(max(since, ARCHIVE_START).year, today.year + 1):
        index += client.get(f"{SERVICE}/changes/history/{year}").json()
    if since <= ARCHIVE_START and 1 not in {row["publicationID"] for row in index}:
        raise RuntimeError("the archive no longer has its first file")
    for row in sorted(index, key=lambda row: row["publicationID"]):
        if row["datePublished"][:10] >= since.isoformat():
            number = row["publicationID"]
            root = parse_xml(client.get(f"{SERVICE}/changes/{number}").content)
            yield from changes(number, row["datePublished"], root)


# The yearly text files

def _join(lines: list[str]) -> str:
    """Undo the line wrap. A line that ends in a hyphen was cut inside a word."""
    text = ""
    for line in lines:
        line = line.strip()
        cut = not text or (text.endswith("-") and not text.endswith(" -"))
        text += line if cut else f" {line}"
    return text


def entries(body: str) -> list[str]:
    """The entries of one section. Each ends with its programs and perhaps its links."""
    found: list[str] = []
    lines: list[str] = []
    for line in body.splitlines():
        if not line.strip():
            continue
        if not lines and found and re.match(r"-\s?to-|\(Linked To: ", line):
            lines = [found.pop()]
        lines.append(line)
        if line.rstrip().endswith(".") and ENTRY_END.search(_join(lines)):
            found.append(_join(lines))
            lines = []
    if lines:
        raise RuntimeError(f"an entry has no end: {_join(lines)[:200]!r}")
    return found


def split_names(entry: str) -> tuple[list[str], str]:
    """All names of an entry, sorted, and the text after them.

    The files repeat an entry under each of its names and do not say which is the main one.
    """
    start = re.search(r" \((?:a|f|n)\.k\.a\. ", entry)
    tail = re.search(r"[,;]? (?:\(individual\)|\(vessel\)|\(aircraft\)|\[)", entry)
    if start and start.start() <= (tail.start() if tail else len(entry)):
        depth = 0
        for end in range(start.start() + 1, len(entry)):
            depth += (entry[end] == "(") - (entry[end] == ")")
            if not depth:
                break
        aliases = re.split(r"; (?=[afn]\.k\.a\. )", entry[start.start() + 2:end])
        names = [entry[:start.start()], *(alias[7:] for alias in aliases)]
        return sorted({name.strip(' "') for name in names}), entry[end + 1:]
    head = entry[:tail.start()] if tail else entry
    pieces = head.split(";")[0].split(", ")
    size = 1
    if "(individual)" in entry:
        size = 3 if pieces[1:2] in (["JR."], ["SR."], ["II"], ["III"], ["IV"]) else 2
    while "(individual)" not in entry and size < len(pieces) and pieces[size].isupper():
        state = pieces[size + 1:][:1] == ["United States"]  # as in "DE, United States"
        if state or re.search(r"\d", pieces[size]):
            break
        size += 1  # company suffixes such as S.A. are in capitals, places are not
    name = ", ".join(pieces[:size])
    if "(vessel)" in entry:  # the name is in capitals; the call sign, ship type and flag follow
        name = re.match(r"\S+(?: [^\sa-z(]+(?!\S))*", name)[0].removesuffix(" LPG")
    return [name.strip(' "')], entry[len(name):]


def programs_of(entry: str) -> list[str]:
    found = ENTRY_END.search(entry)
    return re.findall(r"\[([^\[\]]+)\]", found[1]) if found else []


def text_changes(text: str, url: str) -> Iterator[Document]:
    """One document for each entity in each dated section of a yearly text file."""
    text = text.replace("\r", "").rstrip("\x1a\n ")  # the files end with a DOS end mark
    marks = list(SECTION.finditer(text))
    if len(re.findall(r"^The following \[", text, re.MULTILINE)) != sum(bool(m[2]) for m in marks):
        raise RuntimeError(f"{url} has a section heading that is not understood")
    day = None
    counts: dict[tuple, int] = {}
    for mark, following in zip(marks, [*marks[1:], None]):
        body = text[mark.end():following.start() if following else len(text)]
        if mark[1]:
            day = datetime.strptime(mark[1], "%m/%d/%y").date().isoformat()
            if body.strip():
                raise RuntimeError(f"{url} has text without a heading on {day}")
            continue
        action = ACTIONS[mark[3]]
        groups: dict[tuple, tuple[str, str]] = {}
        body, *aliases = ALIASES.split(body)
        named: set[str] = set()
        for entry in entries(body):
            before, *after = re.split(r"(?<=[\]).])\s*-\s?to-\s*", entry, maxsplit=1)
            if bool(after) != (action == "change"):
                raise RuntimeError(f"{url} has an entry that does not fit its heading: {entry}")
            names, rest = split_names(before)
            named.update(names, *(split_names(text)[0] for text in after))
            groups.setdefault((*names, re.sub(r"\s", "", rest)), (before, *after, "")[:2])
        for entry in (entry for part in aliases for entry in entries(part)):
            if not named & set(split_names(entry)[0]):
                raise RuntimeError(f"{url} has a new name for an entity not in its section: {entry}")
        for (*names, _), (before, after) in groups.items():
            old = programs_of(before)
            new = programs_of(after) if action == "change" else old
            kind = re.search(r"\((individual|vessel|aircraft)\)", before)
            identity = hashlib.sha256("|".join(names).encode()).hexdigest()[:16]
            count = counts[day, action, identity] = counts.get((day, action, identity), 0) + 1
            yield Document(
                source=TEXT,
                source_key=f"{day}:{action}:{identity}:{count}",
                url=url,
                title=f"{action}: {names[0]}",
                published_at=day,
                payload={
                    "date_published": day, "action": action, "names": names,
                    "entity_type": kind[1].capitalize() if kind else "Entity",
                    "programs": new,
                    "programs_added": [] if action == "remove" else new if action == "add"
                    else [p for p in new if p not in old],
                    "programs_removed": [] if action == "add" else old if action == "remove"
                    else [p for p in old if p not in new],
                    "text": before, "text_after": after,
                },
            )


def fetch_text(client: Client, start: date = date(2016, 1, 1), end: date = BASELINE
               ) -> Iterator[Document]:
    """Changes to the SDN list from start to end, by default until the archive takes over."""
    for year in range(start.year, end.year + 1):
        url = TEXT_URL.format(date(year, 1, 1))
        for doc in text_changes(client.get(url).content.decode("ascii"), url):
            if start.isoformat() <= doc.published_at <= end.isoformat():
                yield doc
