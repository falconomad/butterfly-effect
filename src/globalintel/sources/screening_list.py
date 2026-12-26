"""The US Consolidated Screening List. The file shows only today's state, so each entry is one
document, a changed entry adds a version, and an entry that left the list adds a removal version."""

from __future__ import annotations

import csv
import io
import json
import re
from collections.abc import Iterable, Iterator, Mapping

from ..http import Client
from ..store import Document

SOURCE = "screening_list"
URL = "https://data.trade.gov/downloadable_consolidated_screening_list/v1/consolidated.csv"
COLUMNS = {"_id", "source", "name", "start_date", "federal_register_notice"}
MAX_REMOVED = 0.1


def with_removals(docs: list[Document], stored: Iterable[Mapping], max_removed: float = MAX_REMOVED
                  ) -> Iterator[Document]:
    """The entries on a list now, then a removal for each stored entry that is not among them.

    stored is store.latest(source). A removal has the payload {"removed": true}; the entry as it
    was is the version before. The list states no removal date, so published_at is empty. A list
    that lost more than max_removed of its entries is taken for a broken download: nothing is
    yielded, because a false removal could not be deleted afterwards.
    """
    keys = {doc.source_key for doc in docs}
    if len(keys) != len(docs):
        raise RuntimeError(f"{len(docs) - len(keys)} entries share a key")
    known = [row for row in stored if not json.loads(row["payload"]).get("removed")]
    gone = [row for row in known if row["source_key"] not in keys]
    if not docs or len(gone) > max_removed * len(known):
        raise RuntimeError(f"{len(gone)} of {len(known)} entries are missing: not stored")
    yield from docs
    for row in gone:
        yield Document(
            row["source"], row["source_key"], row["url"], row["title"], "", {"removed": True}
        )


def to_document(row: dict) -> Document:
    code = re.search(r"\(([A-Z-]+)(?: List)?\)", row["source"])
    if not code:
        raise RuntimeError(f"unknown list name {row['source']!r}")
    payload = {key: value for key, value in row.items() if value}
    return Document(
        source=SOURCE,
        source_key=f"{code[1]}:{row['_id']}",  # one entity can be on two lists under one _id
        url=row["source_list_url"],
        title=row["name"].strip() or "(no name)",
        published_at="",  # start_date is when a measure took effect, not when it was published
        payload=payload,
    )


def fetch(client: Client, stored: Iterable[Mapping], max_removed: float = MAX_REMOVED
          ) -> Iterator[Document]:
    """Every entry on the list now, and removals against stored = store.latest(SOURCE)."""
    reader = csv.DictReader(io.StringIO(client.get(URL).content.decode("utf-8-sig"), newline=""))
    if not COLUMNS <= set(reader.fieldnames or []):
        raise RuntimeError(f"unexpected columns: {reader.fieldnames}")
    docs = []
    for row in reader:
        if None in row or None in row.values():
            raise RuntimeError(f"line {reader.line_num} is cut or has extra fields")
        docs.append(to_document(row))
    yield from with_removals(docs, stored, max_removed)
