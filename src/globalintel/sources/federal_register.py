"""Federal Register documents. A search shows at most 2,000 results, so ranges are split."""

from __future__ import annotations

from collections.abc import Iterator
from datetime import date, timedelta

from ..http import Client
from ..store import Document

URL = "https://www.federalregister.gov/api/v1/documents.json"
LIMIT = 2000
FIELDS = [
    "document_number", "type", "subtype", "title", "abstract", "action", "dates",
    "publication_date", "effective_on", "signing_date", "agencies", "docket_ids", "citation",
    "cfr_references", "executive_order_number", "proclamation_number", "html_url", "raw_text_url",
    "correction_of", "public_inspection_pdf_url",
]


def to_document(row: dict) -> Document:
    return Document(
        source="federal_register",
        source_key=row["document_number"],
        url=row["html_url"],
        title=row["title"],
        published_at=row["publication_date"],
        payload=row,
    )


def fetch(client: Client, start: date, end: date, conditions: list[tuple[str, str]]
          ) -> Iterator[Document]:
    """Every document published from start to end that matches the conditions."""
    params = [
        *conditions,
        ("conditions[publication_date][gte]", start.isoformat()),
        ("conditions[publication_date][lte]", end.isoformat()),
        ("per_page", "1000"),
        ("order", "oldest"),
        *(("fields[]", field) for field in FIELDS),
    ]
    page = client.get(URL, params).json()
    count = page["count"]
    if count >= LIMIT:
        if start == end:
            raise RuntimeError(f"{count} documents on {start}: the source cannot list them all")
        middle = start + (end - start) // 2
        yield from fetch(client, start, middle, conditions)
        yield from fetch(client, middle + timedelta(days=1), end, conditions)
        return
    got = 0
    while True:
        for row in page.get("results", []):
            got += 1
            yield to_document(row)
        following = page.get("next_page_url")
        if not following:
            break
        page = client.get(following).json()
    if got != count:
        raise RuntimeError(f"the source reported {count} documents and returned {got}")
