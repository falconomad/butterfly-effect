"""The client. One method per operation of openapi/v1.json, with the same names."""

from __future__ import annotations

import ipaddress
import os
import random
import re
import secrets
import ssl
import threading
import time
from collections import OrderedDict
from collections.abc import Callable, Iterable, Iterator, Sequence
from datetime import UTC, datetime
from email.utils import parsedate_to_datetime
from enum import Enum
from typing import Any, Self, TypeVar
from urllib.parse import quote, urlencode, urlsplit

import httpx
from pydantic import ValidationError

from . import models as m
from .errors import (
    ApiError,
    AuthenticationError,
    BadAnswer,
    CircuitOpen,
    DataChanged,
    DeadlineExceeded,
    InvalidRequest,
    NetworkError,
    NotAssessed,
    NotFound,
    PartUnavailable,
    PermissionDenied,
    RateLimited,
    ServerError,
    StaleData,
)
from .transport import Breaker, Reply, Wire

A = TypeVar("A", bound=m.Answer)
VERSION = "0.1.0"
PREFIX = "/api/v1"
RETRY = {429, 502, 503, 504}
BY_STATUS = {401: AuthenticationError, 403: PermissionDenied, 404: NotFound, 409: DataChanged,
             429: RateLimited}
BY_CODE = {"not_assessed": NotAssessed, "stale_data": StaleData,
           "part_unavailable": PartUnavailable}
TICKER = re.compile(r"[A-Za-z][A-Za-z0-9.-]{0,9}")
EVENT = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,119}")
EVIDENCE = re.compile(r"(src|lnk)_[0-9a-f]{16}")
SECTOR = re.compile(r"[A-Za-z][A-Za-z &-]{0,59}")
REQUEST_ID = re.compile(r"[A-Za-z0-9._-]{1,64}")
TRACE = re.compile(r"00-([0-9a-f]{32})-[0-9a-f]{16}-([0-9a-f]{2})")
KEPT_ANSWERS, KEPT_BYTES = 256, 32_000_000


class _Key:
    """Holds the key so that no repr, log or crash report shows it by accident."""

    __slots__ = ("header",)

    def __init__(self, key: str | None) -> None:
        if not key:
            raise ValueError("There is no key. Give api_key or set KAIBO_INTEL_API_KEY.")
        if not re.fullmatch(r"[\x21-\x7e]+", key):
            raise ValueError("The key has a space or another character that no key can have.")
        self.header = f"Bearer {key}"

    def __repr__(self) -> str:
        return "(hidden)"

    def __reduce__(self) -> tuple:
        raise TypeError("A key is not saved.")

    def hide(self, text: str) -> str:
        return text.replace(self.header[7:], "(hidden)")


def _loopback(host: str) -> bool:
    try:
        return ipaddress.ip_address(host).is_loopback
    except ValueError:
        return host == "localhost"


def _base(url: str) -> tuple[str, bool]:
    """The checked address, and whether it is this machine."""
    parts = urlsplit(url)
    if parts.scheme not in ("https", "http") or not parts.hostname:
        raise ValueError("base_url must look like https://host.")
    if parts.username is not None or parts.query or parts.fragment:
        raise ValueError("base_url must not hold a user, a query or a fragment.")
    here = _loopback(parts.hostname)
    if parts.scheme == "http" and not here:
        raise ValueError("base_url must use https, unless it is this machine.")
    path = parts.path.rstrip("/").removesuffix(PREFIX)
    return f"{parts.scheme}://{parts.netloc}{path}{PREFIX}", here


def _wait(value: str | None) -> float | None:
    """Seconds from a Retry-After header: a number or a date."""
    if value is None:
        return None
    if re.fullmatch(r"\d{1,9}", value.strip()):
        return float(value)
    try:
        return max(0.0, (parsedate_to_datetime(value) - datetime.now(UTC)).total_seconds())
    except (ValueError, TypeError):
        return None


def _plain(value: Any) -> Any:
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, Enum):
        return value.value
    if isinstance(value, datetime):
        if value.tzinfo is None:
            raise InvalidRequest("A time needs a zone.")
        return value.isoformat()
    if isinstance(value, (list, tuple)):
        return [_plain(v) for v in value]
    return value


def _in_path(value: str, rule: re.Pattern, name: str) -> str:
    if not isinstance(value, str) or not rule.fullmatch(value):
        raise InvalidRequest(f"This is not a valid {name}.")
    return quote(value, safe="")


class Client:
    """Reads the Kaibo Intel API. It can be used from several threads.

    `deadline` is the time for a whole call in seconds, with all tries and waits. Every method also
    takes its own `deadline`. `require_fresh=True` gives `StaleData` instead of old data.
    """

    def __init__(self, base_url: str, api_key: str | None = None, *, deadline: float = 10.0,
                 connect_timeout: float = 3.0, read_timeout: float = 5.0, retries: int = 2,
                 backoff: float = 0.2, max_response_bytes: int = 8_000_000,
                 breaker_failures: int = 5, breaker_seconds: float = 30.0,
                 trace: Callable[[], str | None] | None = None,
                 ssl_context: ssl.SSLContext | None = None,
                 transport: httpx.AsyncBaseTransport | None = None) -> None:
        self._key = _Key(api_key if api_key is not None else os.environ.get("KAIBO_INTEL_API_KEY"))
        self.base_url, here = _base(base_url)
        self._deadline, self._retries, self._backoff = deadline, retries, backoff
        self._trace = trace
        self._breaker = Breaker(breaker_failures, breaker_seconds)
        self._sleep: Callable[[float], None] = time.sleep
        self._kept: OrderedDict[str, tuple[str, bytes]] = OrderedDict()
        self._lock = threading.Lock()
        self._wire = Wire(lambda: httpx.AsyncClient(
            timeout=httpx.Timeout(read_timeout, connect=connect_timeout), follow_redirects=False,
            verify=ssl_context or True, transport=transport,
            # A proxy from the environment must not see calls to this machine.
            trust_env=not here), max_response_bytes)

    def __repr__(self) -> str:
        return f"Client({self.base_url!r})"

    def __enter__(self) -> Self:
        return self

    def __exit__(self, *_: object) -> None:
        self.close()

    def close(self) -> None:
        self._wire.close()

    @property
    def circuit(self) -> str:
        """closed, open or half_open."""
        return self._breaker.state

    # ------------------------------------------------------------ one call

    def _get(self, shape: type[A], path: str, params: dict[str, Any] | None = None, *,
             deadline: float | None = None, key: bool = True) -> A:
        asked = {k: _plain(v) for k, v in (params or {}).items() if v is not None}
        url = self.base_url + path + (f"?{urlencode(asked, doseq=True)}" if asked else "")
        seconds = self._deadline if deadline is None else deadline
        if not seconds > 0:
            raise DeadlineExceeded("There was no time left for this call.")
        end = time.monotonic() + seconds
        wait = self._breaker.enter()
        if wait is not None:
            raise CircuitOpen("Not sent: the last calls failed.", retry_after=wait)
        good = False
        try:
            found = self._tries(shape, url, end, key)
            # Old or missing data and refusals come from a server that works.
            good = not isinstance(found, NetworkError | ServerError) or isinstance(
                found, StaleData | PartUnavailable)
        finally:
            self._breaker.leave(good)
        if isinstance(found, ApiError):
            raise found
        return found

    def _tries(self, shape: type[A], url: str, end: float, key: bool) -> A | ApiError:
        request_id, (trace_id, flags) = secrets.token_hex(12), self._trace_id()
        attempt = 0
        while True:
            attempt += 1
            span = f"00-{trace_id}-{secrets.token_hex(8)}-{flags}"
            headers = {"Accept": "application/json", "Accept-Encoding": "identity",
                       "User-Agent": f"kaibo-intel-client/{VERSION}",
                       "X-Request-Id": request_id, "traceparent": span}
            if key:
                headers["Authorization"] = self._key.header
            with self._lock:
                kept = self._kept.get(url)
            if kept:
                headers["If-None-Match"] = kept[0]
            reply = self._wire.get(url, headers, end - time.monotonic())
            if isinstance(reply, Reply):
                about = m.Call(self._id(reply, request_id), reply.headers.get("traceparent", span),
                               attempt, reply.status == 304)
                found = self._read(shape, url, reply, kept, about)
            else:
                found = reply
                found.request_id = request_id
            if not isinstance(found, ApiError):
                return found
            again = found.status in RETRY or (
                isinstance(found, NetworkError) and found.status is None)
            if not again or attempt > self._retries:
                return found
            pause = self._backoff * 2 ** (attempt - 1) * random.uniform(0.5, 1)
            pause += found.retry_after or 0
            if time.monotonic() + pause >= end:
                return found
            self._sleep(pause)

    def _trace_id(self) -> tuple[str, str]:
        """The id of the caller's trace, if there is one, else a new one."""
        given = TRACE.fullmatch((self._trace() if self._trace else None) or "")
        return (given[1], given[2]) if given else (secrets.token_hex(16), "01")

    @staticmethod
    def _id(reply: Reply, sent: str) -> str:
        given = reply.headers.get("x-request-id", "")
        return given if REQUEST_ID.fullmatch(given) else sent

    def _read(self, shape: type[A], url: str, reply: Reply, kept: tuple[str, bytes] | None,
              about: m.Call) -> A | ApiError:
        """The answer in its shape, or the error that it stands for."""
        status, body = reply.status, reply.body

        def bad(text: str) -> BadAnswer:
            return BadAnswer(text, status=status, request_id=about.request_id)

        if status == 304 and kept:
            body = kept[1]
        elif status == 304:
            return bad("The server said 'not changed', but we have no copy.")
        elif 300 <= status < 400:
            return bad("The server sent a redirect. Redirects are not followed.")
        elif status >= 400:
            return self._refusal(reply, about)
        elif status != 200:
            return bad("The server gave an answer that this client does not know.")
        elif reply.headers.get("content-encoding", "identity") != "identity":
            return bad("The answer is compressed, but we did not ask for that.")
        wrong = None
        try:
            answer = shape.model_validate_json(body)
        except ValidationError as exc:
            # Places and rules only, never values.
            first = exc.errors(include_input=False, include_url=False)[0]
            place = ".".join(map(str, first["loc"])) or "the whole answer"
            wrong = f"The answer does not have the agreed shape: {place}: {first['type']}."
        except RecursionError:
            wrong = "The answer is nested too deeply."
        if wrong:
            return bad(wrong)
        answer._call = about
        if status == 200 and (tag := reply.headers.get("etag")):
            self._keep(url, tag, body)
        return answer

    def _keep(self, url: str, tag: str, body: bytes) -> None:
        with self._lock:
            self._kept.pop(url, None)
            self._kept[url] = tag, body
            while len(self._kept) > KEPT_ANSWERS or (
                    sum(len(b) for _, b in self._kept.values()) > KEPT_BYTES):
                self._kept.popitem(last=False)

    def _refusal(self, reply: Reply, about: m.Call) -> ApiError:
        try:
            told = m.ErrorAnswer.model_validate_json(reply.body).error
        except (ValidationError, RecursionError):
            told = None  # for example a page from a proxy
        status, code = reply.status, told.code if told else None
        kind = BY_CODE.get(code or "") or BY_STATUS.get(status) or (
            ServerError if status >= 500 else InvalidRequest)
        words = told.message if told else f"The server answered with HTTP {status}."
        text = self._key.hide("".join(c for c in words if c.isprintable()))[:500]
        return kind(text, status=status, code=code and self._key.hide(code)[:60],
                    request_id=about.request_id,
                    retry_after=_wait(reply.headers.get("retry-after")),
                    details=[self._key.hide(d)[:300] for d in told.details[:10]] if told else (),
                    freshness=told.freshness if told else None)

    # ------------------------------------------------------------ pages

    def iterate(self, method: Callable[..., Any], *args: Any, **filters: Any) -> Iterator[Any]:
        """Every item of a method that gives pages, for example
        `client.iterate(client.list_events, region="europe")`.

        Raises `DataChanged` if the data changes in between. A `deadline` counts for each page.
        """
        cursor, version, seen = None, None, set()
        while True:
            answer = method(*args, **filters, cursor=cursor)
            if version not in (None, answer.meta.data_version):
                raise DataChanged("The data changed between two pages.")
            version = answer.meta.data_version
            yield from answer.data.rows if isinstance(answer, m.MatrixAnswer) else answer.data
            cursor = answer.page.next_cursor
            if cursor is None:
                return
            if cursor in seen:
                raise BadAnswer("The pages go in a circle.")
            seen.add(cursor)

    def collect(self, method: Callable[..., Any], *args: Any, restarts: int = 2,
                deadline: float | None = None, **filters: Any) -> list[Any]:
        """The same as a list, all from one version of the data. If the data changes in between, it
        drops what it has and starts again. `deadline` is for all pages together."""
        end = time.monotonic() + (self._deadline if deadline is None else deadline)

        def page(*a: Any, **k: Any) -> Any:
            return method(*a, **k, deadline=end - time.monotonic())

        while True:
            try:
                return list(self.iterate(page, *args, **filters))
            except DataChanged:
                if restarts <= 0:
                    raise
                restarts -= 1

    # ------------------------------------------------------------ events

    def list_events(
            self, *, type: str | None = None, category: str | None = None,
            country: str | None = None, region: str | None = None, status: str | None = None,
            min_severity: float | None = None, min_economic_significance: float | None = None,
            since: str | datetime | None = None, until: str | datetime | None = None,
            min_confidence: str | None = None, industry: str | None = None,
            company: str | None = None, has_figures: bool | None = None, sort: str | None = None,
            limit: int | None = None, cursor: str | None = None, require_fresh: bool = False,
            deadline: float | None = None) -> m.Many[m.EventSummary]:
        """World events, and measures with figures per company. Newest first."""
        return self._get(m.Many[m.EventSummary], "/events", {
            "type": type, "category": category, "country": country, "region": region,
            "status": status, "min_severity": min_severity,
            "min_economic_significance": min_economic_significance, "since": since, "until": until,
            "min_confidence": min_confidence, "industry": industry, "company": company,
            "has_figures": has_figures, "sort": sort, "limit": limit, "cursor": cursor,
            "require_fresh": require_fresh or None}, deadline=deadline)

    def get_event(self, event_id: str, *, require_fresh: bool = False,
                  deadline: float | None = None) -> m.One[m.EventDetail]:
        """One event with its sources."""
        return self._get(m.One[m.EventDetail], f"/events/{_in_path(event_id, EVENT, 'event id')}",
                         {"require_fresh": require_fresh or None}, deadline=deadline)

    def get_event_timeline(self, event_id: str, *, limit: int | None = None,
                           cursor: str | None = None, require_fresh: bool = False,
                           deadline: float | None = None) -> m.Many[m.Development]:
        """How an event developed, oldest first."""
        return self._get(m.Many[m.Development],
                         f"/events/{_in_path(event_id, EVENT, 'event id')}/timeline",
                         {"limit": limit, "cursor": cursor, "require_fresh": require_fresh or None},
                         deadline=deadline)

    def get_event_impact(self, event_id: str, *, require_fresh: bool = False,
                         deadline: float | None = None) -> m.One[m.EventImpact]:
        """Totals of an event and its sectors. `NotAssessed` if it has no figures."""
        return self._get(m.One[m.EventImpact],
                         f"/events/{_in_path(event_id, EVENT, 'event id')}/impact",
                         {"require_fresh": require_fresh or None}, deadline=deadline)

    def list_event_companies(
            self, event_id: str, *, direction: str | None = None, min_magnitude: int | None = None,
            max_magnitude: int | None = None, min_confidence: str | None = None,
            time_horizon: str | None = None, sector: str | None = None,
            exposure_type: str | None = None, include_unknown: bool = False,
            sort: str | None = None, limit: int | None = None, cursor: str | None = None,
            require_fresh: bool = False, deadline: float | None = None
    ) -> m.Many[m.CompanyImpact]:
        """The companies that an event touches, largest first."""
        return self._get(m.Many[m.CompanyImpact],
                         f"/events/{_in_path(event_id, EVENT, 'event id')}/companies", {
                             "direction": direction, "min_magnitude": min_magnitude,
                             "max_magnitude": max_magnitude, "min_confidence": min_confidence,
                             "time_horizon": time_horizon, "sector": sector,
                             "exposure_type": exposure_type,
                             "include_unknown": include_unknown or None, "sort": sort,
                             "limit": limit, "cursor": cursor,
                             "require_fresh": require_fresh or None}, deadline=deadline)

    def get_event_graph(self, event_id: str, *, include: str | None = None,
                        min_confidence: str | None = None, relationship: str | None = None,
                        require_fresh: bool = False, deadline: float | None = None
                        ) -> m.One[m.Graph]:
        """The paths from an event to companies."""
        return self._get(m.One[m.Graph], f"/events/{_in_path(event_id, EVENT, 'event id')}/graph",
                         {"include": include, "min_confidence": min_confidence,
                          "relationship": relationship, "require_fresh": require_fresh or None},
                         deadline=deadline)

    def get_evidence(self, evidence_id: str, *, require_fresh: bool = False,
                     deadline: float | None = None) -> m.One[m.Evidence]:
        """The document or the sentence behind an evidence id."""
        return self._get(m.One[m.Evidence],
                         f"/evidence/{_in_path(evidence_id, EVIDENCE, 'evidence id')}",
                         {"require_fresh": require_fresh or None}, deadline=deadline)

    # ------------------------------------------------------------ companies

    def list_companies(self, *, q: str | None = None, sector: str | None = None,
                       limit: int | None = None, cursor: str | None = None,
                       require_fresh: bool = False, deadline: float | None = None
                       ) -> m.Many[m.CompanyRef]:
        """Search by part of the name or by ticker."""
        return self._get(m.Many[m.CompanyRef], "/companies", {
            "q": q, "sector": sector, "limit": limit, "cursor": cursor,
            "require_fresh": require_fresh or None}, deadline=deadline)

    def get_company(self, ticker: str, *, require_fresh: bool = False,
                    deadline: float | None = None) -> m.One[m.CompanyProfile]:
        """What a company does, where it sells, its accounts and debt."""
        return self._get(m.One[m.CompanyProfile],
                         f"/companies/{_in_path(ticker, TICKER, 'ticker')}",
                         {"require_fresh": require_fresh or None}, deadline=deadline)

    def get_scorecard(self, ticker: str, *, require_fresh: bool = False,
                      deadline: float | None = None) -> m.One[m.Scorecard]:
        """One score from 0 to 100 for all current events, and how it is made. A size, not a
        probability. None is unknown."""
        return self._get(m.One[m.Scorecard],
                         f"/companies/{_in_path(ticker, TICKER, 'ticker')}/scorecard",
                         {"require_fresh": require_fresh or None}, deadline=deadline)

    def list_past_scores(self, ticker: str, *, limit: int | None = None, cursor: str | None = None,
                         require_fresh: bool = False, deadline: float | None = None) -> m.Many[m.PastScore]:
        """Past scores as they were made, newest first. Compare only the same `method_version`."""
        return self._get(m.Many[m.PastScore], f"/companies/{_in_path(ticker, TICKER, 'ticker')}/scorecard/history",
                         {"limit": limit, "cursor": cursor, "require_fresh": require_fresh or None},
                         deadline=deadline)

    def get_company_network(self, ticker: str, *, require_fresh: bool = False,
                            deadline: float | None = None) -> m.One[m.CompanyNetwork]:
        """The events of the scorecard as nodes and lines, ready to draw."""
        return self._get(m.One[m.CompanyNetwork],
                         f"/companies/{_in_path(ticker, TICKER, 'ticker')}/network",
                         {"require_fresh": require_fresh or None}, deadline=deadline)

    def list_event_evidence(self, event_id: str, *, limit: int | None = None, cursor: str | None = None,
                            require_fresh: bool = False, deadline: float | None = None) -> m.Many[m.Evidence]:
        """Every document behind an event, official ones first."""
        return self._get(m.Many[m.Evidence], f"/events/{_in_path(event_id, EVENT, 'event_id')}/evidence",
                         {"limit": limit, "cursor": cursor, "require_fresh": require_fresh or None},
                         deadline=deadline)

    def list_storylines(self, *, country: str | None = None, limit: int | None = None,
                        cursor: str | None = None, require_fresh: bool = False,
                        deadline: float | None = None) -> m.Many[m.Storyline]:
        """Events that belong together, the latest development first."""
        return self._get(m.Many[m.Storyline], "/storylines", {
            "country": country, "limit": limit, "cursor": cursor,
            "require_fresh": require_fresh or None}, deadline=deadline)

    def get_storyline(self, storyline_id: str, *, require_fresh: bool = False,
                      deadline: float | None = None) -> m.One[m.Storyline]:
        """One storyline with its events and developments."""
        return self._get(m.One[m.Storyline], f"/storylines/{_in_path(storyline_id, EVENT, 'storyline_id')}",
                         {"require_fresh": require_fresh or None}, deadline=deadline)

    def get_freshness(self, *, require_fresh: bool = False,
                      deadline: float | None = None) -> m.One[m.DataFreshness]:
        """When each step last ran, and whether far fewer reports than usual arrived."""
        return self._get(m.One[m.DataFreshness], "/freshness",
                         {"require_fresh": require_fresh or None}, deadline=deadline)

    def list_scorecards(self, *, sector: str | None = None, min_score: int | None = None,
                        max_score: int | None = None, min_confidence: str | None = None,
                        sort: str | None = None, limit: int | None = None,
                        cursor: str | None = None, require_fresh: bool = False,
                        deadline: float | None = None) -> m.Many[m.ScoreRow]:
        """The scores of all companies, lowest first. Those without a score come last."""
        return self._get(m.Many[m.ScoreRow], "/scorecards", {
            "sector": sector, "min_score": min_score, "max_score": max_score,
            "min_confidence": min_confidence, "sort": sort, "limit": limit, "cursor": cursor,
            "require_fresh": require_fresh or None}, deadline=deadline)

    def list_company_exposures(self, ticker: str, *, kind: str | None = None,
                               min_confidence: str | None = None, current_only: bool | None = None,
                               at: str | None = None,
                               limit: int | None = None, cursor: str | None = None,
                               require_fresh: bool = False, deadline: float | None = None
                               ) -> m.Many[m.Dependency]:
        """Suppliers, customers, plants, markets and materials. Empty means none found.
        `at` (YYYY-MM-DD) gives only what was published by that day."""
        return self._get(m.Many[m.Dependency],
                         f"/companies/{_in_path(ticker, TICKER, 'ticker')}/exposures",
                         {"kind": kind, "min_confidence": min_confidence,
                          "current_only": current_only, "at": at, "limit": limit, "cursor": cursor,
                          "require_fresh": require_fresh or None}, deadline=deadline)

    def list_network(self, *, kind: str | None = None, weakest_class: int | None = None,
                     current_only: bool | None = None, at: str | None = None,
                     limit: int | None = None, cursor: str | None = None,
                     require_fresh: bool = False, deadline: float | None = None
                     ) -> m.Many[m.Relation]:
        """Every relation between companies, places and goods, with evidence and dates."""
        return self._get(m.Many[m.Relation], "/network", {
            "kind": kind, "weakest_class": weakest_class, "current_only": current_only, "at": at,
            "limit": limit, "cursor": cursor, "require_fresh": require_fresh or None},
            deadline=deadline)

    def list_company_events(self, ticker: str, *, include_inactive: bool = False,
                            limit: int | None = None, cursor: str | None = None,
                            require_fresh: bool = False, deadline: float | None = None
                            ) -> m.Many[m.EventSummary]:
        """Measures with a figure for the company, then news that names it."""
        return self._get(m.Many[m.EventSummary],
                         f"/companies/{_in_path(ticker, TICKER, 'ticker')}/events",
                         {"include_inactive": include_inactive or None, "limit": limit,
                          "cursor": cursor, "require_fresh": require_fresh or None},
                         deadline=deadline)

    def get_company_impact(self, ticker: str, *, include_inactive: bool = False,
                           include_unknown: bool = False, require_fresh: bool = False,
                           deadline: float | None = None) -> m.One[m.CompanyAggregate]:
        """All assessments of a company. There is no sum: events overlap."""
        return self._get(m.One[m.CompanyAggregate],
                         f"/companies/{_in_path(ticker, TICKER, 'ticker')}/impact",
                         {"include_inactive": include_inactive or None,
                          "include_unknown": include_unknown or None,
                          "require_fresh": require_fresh or None}, deadline=deadline)

    def get_company_event_impact(self, ticker: str, event_id: str, *, require_fresh: bool = False,
                                 deadline: float | None = None) -> m.One[m.CompanyImpact]:
        """One company and one event."""
        return self._get(m.One[m.CompanyImpact],
                         f"/companies/{_in_path(ticker, TICKER, 'ticker')}/impact/"
                         f"{_in_path(event_id, EVENT, 'event id')}",
                         {"require_fresh": require_fresh or None}, deadline=deadline)

    def get_company_event_history(self, ticker: str, event_id: str, *,
                                  require_fresh: bool = False, deadline: float | None = None
                                  ) -> m.One[m.ImpactHistory]:
        """Every saved version of an assessment."""
        return self._get(m.One[m.ImpactHistory],
                         f"/companies/{_in_path(ticker, TICKER, 'ticker')}/impact/"
                         f"{_in_path(event_id, EVENT, 'event id')}/history",
                         {"require_fresh": require_fresh or None}, deadline=deadline)

    def get_company_event_exposure(self, ticker: str, *, include_inactive: bool = False,
                                   require_fresh: bool = False, deadline: float | None = None
                                   ) -> m.One[m.CompanyEventExposure]:
        """A short row per event, also for unknown ones."""
        return self._get(m.One[m.CompanyEventExposure],
                         f"/companies/{_in_path(ticker, TICKER, 'ticker')}/event-exposure",
                         {"include_inactive": include_inactive or None,
                          "require_fresh": require_fresh or None}, deadline=deadline)

    def list_sector_event_exposure(self, sector: str, *, include_inactive: bool = False,
                                   limit: int | None = None, cursor: str | None = None,
                                   require_fresh: bool = False, deadline: float | None = None
                                   ) -> m.Many[m.SectorEventExposure]:
        """A sector across active events."""
        return self._get(m.Many[m.SectorEventExposure],
                         f"/sectors/{_in_path(sector, SECTOR, 'sector')}/event-exposure",
                         {"include_inactive": include_inactive or None, "limit": limit,
                          "cursor": cursor, "require_fresh": require_fresh or None},
                         deadline=deadline)

    def get_impact_matrix(self, *, event_id: Sequence[str] | None = None,
                          ticker: Sequence[str] | None = None, sector: str | None = None,
                          min_magnitude: int | None = None, include_inactive: bool = False,
                          limit: int | None = None, cursor: str | None = None,
                          require_fresh: bool = False, deadline: float | None = None
                          ) -> m.MatrixAnswer:
        """Events against companies. A cell that is left out is unknown, not zero."""
        def listed(values: Iterable[str] | None) -> list[str] | None:
            if values is None:
                return None
            found = [values] if isinstance(values, str) else list(values)
            if not found:  # the server would read this as "all"
                raise InvalidRequest("An empty list was given. Leave it out to ask for all.")
            return found

        return self._get(m.MatrixAnswer, "/impact-matrix", {
            "event_id": listed(event_id), "ticker": listed(ticker), "sector": sector,
            "min_magnitude": min_magnitude, "include_inactive": include_inactive or None,
            "limit": limit, "cursor": cursor, "require_fresh": require_fresh or None},
            deadline=deadline)

    # ------------------------------------------------------------ health

    def get_live(self, *, deadline: float | None = None) -> m.Live:
        """Is the server up? Sends no key."""
        return self._get(m.Live, "/health/live", deadline=deadline, key=False)

    def get_health(self, *, deadline: float | None = None) -> m.Health:
        """Is the data complete and fresh? Sends no key."""
        return self._get(m.Health, "/health", deadline=deadline, key=False)

    def get_metrics(self, *, deadline: float | None = None) -> m.Metrics:
        """Requests and answer times. The key needs `ops:read`."""
        return self._get(m.Metrics, "/metrics", deadline=deadline)
