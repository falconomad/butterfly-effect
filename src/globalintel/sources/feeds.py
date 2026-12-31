"""Official news feeds (RSS and Atom): governments, the EU, the United Nations, central banks.

We store the title, the link, the time and the feed's own short description. We never store the page.
What each site allows is in docs/news.md.
"""

from __future__ import annotations

import re
import xml.etree.ElementTree as ET
from collections import Counter
from collections.abc import Iterator
from dataclasses import dataclass
from datetime import UTC, datetime
from email.utils import parsedate_to_datetime
from zoneinfo import ZoneInfo

import httpx

from ..event_rules import clean
from ..http import Client
from ..store import Document
from .white_house import parse_xml

LIMIT = 600                        # characters of the description that we keep
ATOM = "{http://www.w3.org/2005/Atom}"
RSS1 = "{http://purl.org/rss/1.0/}"                 # the older form, used by banks
DATE = "{http://purl.org/dc/elements/1.1/}date"


@dataclass(frozen=True)
class Feed:
    name: str                      # the document source, "feed_<name>"
    url: str
    publisher: str
    language: str = "en"
    country: str | None = None     # whose acts the feed reports
    reports: bool = False          # True: an official newsroom that also reports other people's acts
    params: tuple[tuple[str, str], ...] = ()
    kind: str = "government"       # what sort of body it is, see docs/sources.md
    only: str = ""                 # keep only titles that match this
    zone: str = ""                 # the site's time zone, where it gives times without one
    quiet_days: float = 14         # no new item for so long means that something may be wrong


_UN = "https://news.un.org/feed/subscribe/{}/news/all/rss.xml"
_UK = "https://www.gov.uk/government/organisations/{}.atom"
_CANADA = ("https://api.io.canada.ca/io-server/gc/news/en/v2?dept={}&sort=publishedDate&orderBy=desc"
           "&pick=30&format=atom")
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
    # Central banks
    Feed("boe", "https://www.bankofengland.co.uk/rss/news", "Bank of England", country="GB",
         kind="central_bank"),
    Feed("boj", "https://www.boj.or.jp/en/rss/whatsnew.xml", "Bank of Japan", country="JP",
         kind="central_bank"),
    Feed("boc", "https://www.bankofcanada.ca/content_type/press-releases/feed/", "Bank of Canada",
         country="CA", kind="central_bank", quiet_days=45),
    Feed("rba", "https://www.rba.gov.au/rss/rss-cb-media-releases.xml", "Reserve Bank of Australia",
         country="AU", kind="central_bank", quiet_days=45),
    Feed("riksbank", "https://www.riksbank.se/en-gb/rss/press-releases/", "Sveriges Riksbank",
         country="SE", kind="central_bank", quiet_days=45),
    Feed("rbi", "https://rbi.org.in/pressreleases_rss.xml", "Reserve Bank of India", country="IN",
         kind="central_bank", zone="Asia/Kolkata"),
    # Trade
    Feed("wto", "https://www.wto.org/library/rss/latest_news_e.xml", "World Trade Organization",
         kind="trade", only=r"^(?!.*(?:\bgives (?:CHF|EUR|USD|SEK|NOK)|takes stock|dataset|Policy Review))", quiet_days=30),
    Feed("ustr", "https://ustr.gov/rss.xml", "US Trade Representative", country="US", kind="trade",
         quiet_days=30),
    Feed("eu_trade", "https://policy.trade.ec.europa.eu/node/2/rss_en", "European Commission, trade",
         country="EU", kind="trade"),
    Feed("uk_remedies", _UK.format("trade-remedies-authority"), "UK Trade Remedies Authority",
         country="GB", kind="trade", only=r"^(?!Research|Corporate)", quiet_days=45),
    Feed("uk_exports", _UK.format("export-control-organisation"), "UK Export Control Joint Unit",
         country="GB", kind="trade", quiet_days=45),
    Feed("ca_affairs", _CANADA.format("departmentofforeignaffairstradeanddevelopment"),
         "Global Affairs Canada", country="CA", kind="trade",
         only=r"^(?!.*(?:diplomatic appointment|speaks with|meets? with|to welcome|will visit))"),
    # Regulator, statistics, disasters
    Feed("us_ftc", "https://www.ftc.gov/feeds/press-release.xml", "US Federal Trade Commission",
         country="US", kind="regulator"),
    Feed("us_bea", "https://apps.bea.gov/rss/rss.xml", "US Bureau of Economic Analysis", country="US",
         kind="statistics", only=r"^(?!.*(?:\bby State|Puerto Rico|Satellite|County|Recreation))",
         quiet_days=30),
    Feed("us_census", "https://www.census.gov/economic-indicators/indicator.xml", "US Census Bureau",
         country="US", kind="statistics"),
    Feed("gdacs", "https://www.gdacs.org/xml/rss.xml", "GDACS disaster alerts", kind="disaster",
         only=r"^(?:Orange|Red)\b", quiet_days=60),
]
BY_SOURCE = {f"feed_{feed.name}": feed for feed in FEEDS}
_MOVED = {"/feed/view/": "/"}      # the UN feed links to a redirect; this is where it leads


def moment(text: str, zone: str = "") -> datetime:
    """A feed's time in UTC. A time without a zone is refused, because we would have to guess, unless
    we know in which zone the site writes."""
    text = text.strip()
    try:
        found = datetime.fromisoformat(text)
    except ValueError:
        found = parsedate_to_datetime(text)
    if found.tzinfo is None and zone:
        found = found.replace(tzinfo=ZoneInfo(zone))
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
            link, when = _text(node, "link", "guid"), _text(node, "pubDate", f"{ATOM}updated", DATE)
            words = _text(node, "description")
            tags = [c.text.strip() for c in node.findall("category") if c.text]
        elif node.tag == f"{RSS1}item":
            link, when = _text(node, f"{RSS1}link"), _text(node, DATE)
            words, tags = _text(node, f"{RSS1}description"), []
        elif node.tag == f"{ATOM}entry":
            links = [x.get("href") for x in node.findall(f"{ATOM}link")
                     if x.get("rel", "alternate") == "alternate"]
            link = links[0] if links else ""
            when = _text(node, f"{ATOM}published", f"{ATOM}updated")
            words, tags = _text(node, f"{ATOM}summary"), []
        else:
            continue
        title = clean(_text(node, "title", f"{ATOM}title", f"{RSS1}title"))
        link = re.sub(r"^http://", "https://", link)  # old addresses of sites that all speak https
        if title and when and link.startswith("https://"):
            found.append({"title": title, "link": link, "time": when, "tags": tags,
                          "description": clean(re.sub(r"<[^>]*>", " ", words))[:LIMIT]})
    return found


def fetch(client: Client, feed: Feed) -> Iterator[Document]:
    response = client.get(feed.url, dict(feed.params) or None)
    found = items(response.content)
    if not found:
        raise RuntimeError(f"the feed {feed.name} has no entries")
    if feed.only:
        found = [item for item in found if re.search(feed.only, item["title"])]
    shared = {link for link, n in Counter(i["link"] for i in found).items() if n > 1}
    for item in found:
        when = moment(item["time"], feed.zone)
        link = re.sub(r"(?<!:)//+", "/", item["link"])
        for old, new in _MOVED.items():
            link = link.replace(old, new)
        yield Document(
            source=f"feed_{feed.name}", url=link,
            # Census links every figure to one page, so there the title and the day tell them apart.
            source_key=f"{link}#{item['title']} {when.date()}" if item["link"] in shared else link, title=item["title"],
            published_at=when.isoformat(timespec="seconds"),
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
