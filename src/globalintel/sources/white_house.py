"""White House presidential actions, from the site's RSS feed. Current administration only."""

from __future__ import annotations

import re
import xml.etree.ElementTree as ET
from collections.abc import Iterator
from datetime import UTC
from email.utils import parsedate_to_datetime
from html.parser import HTMLParser
from xml.parsers import expat

import httpx

from ..http import Client
from ..store import Document

SOURCE = "white_house"
URL = "https://www.whitehouse.gov/presidential-actions/feed/"
CONTENT = "{http://purl.org/rss/1.0/modules/content/}encoded"
VOID = {"area", "br", "col", "embed", "hr", "img", "input", "link", "meta", "source", "wbr"}
BLOCK = {"p", "div", "li", "tr", "table", "ul", "ol", "br", "h1", "h2", "h3", "h4", "h5", "h6"}
HIDDEN = {"nav", "script", "style", "svg", "form"}


def parse_xml(data: bytes) -> ET.Element:
    """Parse XML, refusing any DOCTYPE, so no entity can be declared or fetched."""
    def refuse(*_):
        raise ValueError("the XML has a DOCTYPE; refused")

    check = expat.ParserCreate()
    check.StartDoctypeDeclHandler = refuse
    check.Parse(data, True)
    return ET.fromstring(data)


class _Text(HTMLParser):
    """The words of a post without the site's own header and menus, whose ids change."""

    def __init__(self) -> None:
        super().__init__()
        self.parts: list[str] = []
        self.hidden: list[str] = []  # open tags since the hidden element started

    def handle_starttag(self, tag, attrs):
        if tag in VOID:
            if tag == "br" and not self.hidden:
                self.parts.append("\n")
        elif self.hidden:
            self.hidden.append(tag)
        elif tag in HIDDEN or "wp-block-whitehouse-topper" in (dict(attrs).get("class") or ""):
            self.hidden = [tag]
        elif tag in BLOCK:
            self.parts.append("\n")

    def handle_endtag(self, tag):
        if tag in self.hidden:
            while self.hidden.pop() != tag:
                pass
        elif not self.hidden and tag in BLOCK:
            self.parts.append("\n")

    def handle_data(self, data):
        if not self.hidden:
            self.parts.append(data)


def body_text(markup: str) -> str:
    parser = _Text()
    parser.feed(markup)
    parser.close()
    lines = (" ".join(line.split()) for line in "".join(parser.parts).split("\n"))
    lines = [line for line in lines if line]
    if lines and re.fullmatch(r"The post .* appeared first on The White House\s?\.", lines[-1]):
        lines.pop()
    return "\n".join(lines)


def to_document(item: ET.Element) -> Document:
    row = {
        "guid": item.findtext("guid"),
        "title": item.findtext("title"),
        "link": item.findtext("link"),
        "pubDate": item.findtext("pubDate"),
        "categories": [c.text for c in item.findall("category")],
        "text": body_text(item.findtext(CONTENT) or ""),
    }
    published = parsedate_to_datetime(row["pubDate"]).astimezone(UTC)
    return Document(
        source=SOURCE,
        source_key=row["guid"],
        url=row["link"],
        title=row["title"],
        published_at=published.isoformat(timespec="seconds"),
        payload=row,
    )


def fetch(client: Client, pages: int | None = None) -> Iterator[Document]:
    """Posts from newest to oldest: the first few pages, or with no number all of them."""
    seen: set[str] = set()
    page = 0
    while pages is None or page < pages:
        page += 1
        try:
            response = client.get(URL, {"paged": page} if page > 1 else None)
        except httpx.HTTPStatusError as exc:
            if page > 1 and exc.response.status_code == 404:  # how the feed says "no more pages"
                return
            raise
        items = parse_xml(response.content).findall("channel/item")
        if not items:
            raise RuntimeError(f"page {page} of the feed has no items")
        for item in items:
            doc = to_document(item)
            if doc.source_key not in seen:  # a new post during the run pushes older ones on a page
                seen.add(doc.source_key)
                yield doc
