"""Official news feeds (RSS and Atom): governments, the EU, the United Nations, central banks.

We store the title, the link, the time and the feed's own short description. We never store the page.
What each site allows is in docs/news.md.
"""

from __future__ import annotations

import re
import xml.etree.ElementTree as ET
from collections.abc import Iterator
from dataclasses import dataclass
from datetime import UTC, datetime
from email.utils import parsedate_to_datetime

import httpx

from ..event_rules import clean
from ..http import Client
from ..store import Document
from .white_house import parse_xml

LIMIT = 600                        # characters of the description that we keep
ATOM = "{http://www.w3.org/2005/Atom}"


@dataclass(frozen=True)
class Feed:
    name: str                      # the document source, "feed_<name>"
    url: str
    publisher: str
    language: str = "en"
    country: str | None = None     # whose acts the feed reports
    reports: bool = False          # True: an official newsroom that also reports other people's acts
    params: tuple[tuple[str, str], ...] = ()


_UN = "https://news.un.org/feed/subscribe/{}/news/all/rss.xml"
_UK = "https://www.gov.uk/government/organisations/{}.atom"
FEEDS = [
    *(Feed(f"un_{code}", _UN.format(code), "United Nations News", code, None, True)
      for code in ("en", "fr", "es", "ar", "zh", "ru")),
    Feed("uk_fcdo", _UK.format("foreign-commonwealth-development-office"),
         "UK Foreign, Commonwealth and Development Office", country="GB"),
    Feed("uk_treasury", _UK.format("hm-treasury"), "UK Treasury", country="GB"),
    Feed("uk_trade", _UK.format("department-for-business-and-trade"),
         "UK Department for Business and Trade", country="GB"),
    Feed("uk_energy", _UK.format("department-for-energy-security-and-net-zero"),
         "UK Department for Energy Security and Net Zero", country="GB"),
    Feed("uk_sanctions", _UK.format("office-of-financial-sanctions-implementation"),
         "UK Office of Financial Sanctions Implementation", country="GB"),
    Feed("uk_defence", _UK.format("ministry-of-defence"), "UK Ministry of Defence", country="GB"),
    Feed("eu_council", "https://www.consilium.europa.eu/en/rss/pressreleases.ashx",
         "Council of the EU", country="EU"),
    Feed("eu_commission", "https://ec.europa.eu/commission/presscorner/api/rss",
         "European Commission", country="EU", params=(("language", "EN"), ("pagesize", "50"))),
    Feed("fed", "https://www.federalreserve.gov/feeds/press_all.xml", "US Federal Reserve",
         country="US"),
    Feed("ecb", "https://www.ecb.europa.eu/rss/press.html", "European Central Bank", country="EU"),
]
BY_SOURCE = {f"feed_{feed.name}": feed for feed in FEEDS}
_MOVED = {"/feed/view/": "/"}      # the UN feed links to a redirect; this is where it leads


def moment(text: str) -> datetime:
    """A feed's time in UTC. A time without a zone is refused, because we would have to guess."""
    text = text.strip()
    try:
        found = datetime.fromisoformat(text)
    except ValueError:
        found = parsedate_to_datetime(text)
    if found.tzinfo is None:
        raise ValueError(f"time without a zone: {text}")
    return found.astimezone(UTC)


def _text(node: ET.Element, *names: str) -> str:
    for name in names:
        if (value := node.findtext(name)) and value.strip():
            return value.strip()
    return ""


def items(data: bytes) -> list[dict]:
    """The entries of a feed as title, link, time, description and categories."""
    root = parse_xml(data.lstrip(b"\xef\xbb\xbf \r\n"))
    found = []
    for node in root.iter():
        if node.tag == "item":
            link, when = _text(node, "link", "guid"), _text(node, "pubDate", f"{ATOM}updated")
            words = _text(node, "description")
            tags = [c.text.strip() for c in node.findall("category") if c.text]
        elif node.tag == f"{ATOM}entry":
            links = [x.get("href") for x in node.findall(f"{ATOM}link")
                     if x.get("rel", "alternate") == "alternate"]
            link = links[0] if links else ""
            when = _text(node, f"{ATOM}published", f"{ATOM}updated")
            words, tags = _text(node, f"{ATOM}summary"), []
        else:
            continue
        title = clean(_text(node, "title", f"{ATOM}title"))
        if title and when and link.startswith("https://"):
            found.append({"title": title, "link": link, "time": when, "tags": tags,
                          "description": clean(re.sub(r"<[^>]*>", " ", words))[:LIMIT]})
    return found


def fetch(client: Client, feed: Feed) -> Iterator[Document]:
    response = client.get(feed.url, dict(feed.params) or None)
    found = items(response.content)
    if not found:
        raise RuntimeError(f"the feed {feed.name} has no entries")
    for item in found:
        link = re.sub(r"(?<!:)//+", "/", item["link"])
        for old, new in _MOVED.items():
            link = link.replace(old, new)
        yield Document(
            source=f"feed_{feed.name}", source_key=link, url=link, title=item["title"],
            published_at=moment(item["time"]).isoformat(timespec="seconds"),
            payload={"title": item["title"], "description": item["description"],
                     "tags": item["tags"], "publisher": feed.publisher, "language": feed.language})


def fetch_all(client: Client, store, report: dict | None = None) -> dict[str, str]:
    """Read every feed. One broken feed is reported and does not stop the others."""
    result = {} if report is None else report
    for feed in FEEDS:
        name = f"feed_{feed.name}"
        try:
            seen, added = store.run(name, fetch(client, feed), backfilled=False)
            result[name] = f"{seen} seen, {added} added"
        except (httpx.HTTPError, ET.ParseError, ValueError, RuntimeError) as exc:
            result[name] = f"FAILED {type(exc).__name__}: {str(exc)[:200]}"
        except Exception as exc:  # noqa: BLE001 - a new kind of fault must not stop the others
            result[name] = f"FAILED {type(exc).__name__}: {str(exc)[:200]}"
    return result
