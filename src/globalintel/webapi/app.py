"""The HTTP side: addresses, filters, pages, errors, keys, limits, tracing and caching.

    uv run python -m globalintel.webapi serve --environment development

GET only. The body never holds the request id, so the same data gives the same bytes and ETag.
"""

from __future__ import annotations

import base64
import contextlib
import hashlib
import inspect
import json
import re
import secrets
import time
import traceback
from collections import Counter, OrderedDict, deque
from collections.abc import Callable, Iterable
from datetime import datetime
from pathlib import Path
from typing import Annotated, Literal

from fastapi import Depends, FastAPI, Query, Request, Response
from fastapi import Path as InPath
from fastapi.exceptions import RequestValidationError
from fastapi.openapi.utils import get_openapi
from fastapi.responses import JSONResponse
from fastapi.security import HTTPBearer
from starlette.exceptions import HTTPException

from ..health import moment, stamp, utcnow
from . import models as m
from .auth import SCOPES, Audit, Caller, Denied, Keys, Limiter
from .domain import RELEASE_STAGE, Problem, Snapshot, Store, digest

BASE = "/api/v1"
VERSION = "1.0.0-preview.1"  # of the contract; see docs/api/changelog.md
TRACE = re.compile(r"00-([0-9a-f]{32})-([0-9a-f]{16})-[0-9a-f]{2}")
REQUEST_ID = re.compile(r"(?!.*kbi_(?:dev|live)_)[A-Za-z0-9._-]{8,64}")  # never one of our keys
UNKNOWN_CALLERS_PER_MINUTE = 60
KEPT_ANSWERS, KEPT_BYTES = 256, 2_000_000
ABOUT = """Economic impact of world events and trade measures on S&P 500 companies. Read-only.

**Preview.** The engine has not passed its own validation. Use it as context, never to trade.

- Start with `/companies/{ticker}/scorecard`: one score from 0 to 100 per company.
- Figures are yearly dollars before a company reacts. They are not price forecasts.
- Magnitudes from 0 to 100 are sizes, never probabilities.
- Gains and losses are always shown apart. `unknown` is not zero.
- Look at `meta.freshness` and `meta.gaps` in every answer.
"""
ERRORS = {
    400: "The request is not valid", 401: "No valid key", 403: "The key may not read this",
    404: "Not found, or not assessed yet", 409: "The data changed while you were paging",
    429: "Too many requests", 500: "The request failed on our side",
    503: "A part is missing, or too old for require_fresh"}
HEADERS = {name: {"description": text, "schema": {"type": "string"}} for name, text in {
    "X-Request-Id": "Yours, or one we made. Name it when you report a problem.",
    "Retry-After": "Seconds to wait before you ask again.",
    "ETag": "Send it as If-None-Match to get 304 when nothing changed.",
    "X-Data-Freshness": "fresh, stale or unknown", "X-Data-Version": "Same as meta.data_version",
    "RateLimit-Limit": "Requests a minute", "RateLimit-Remaining": "Requests left now",
    "RateLimit-Reset": "Seconds until the full number is back",
    "traceparent": "W3C trace context"}.items()}
ANSWER_HEADERS = {k: v for k, v in HEADERS.items() if k != "Retry-After"}

EventId = Annotated[str, InPath(pattern=r"^[A-Za-z0-9][A-Za-z0-9._-]{0,119}$",
                                examples=["hormuz-oil-shock-2026"])]
Ticker = Annotated[str, InPath(pattern=r"^[A-Za-z][A-Za-z0-9.-]{0,9}$", examples=["DAL"])]
Limit = Annotated[int, Query(ge=1, le=200)]
At = Annotated[str | None, Query(pattern=r"^\d{4}-\d{2}-\d{2}$", examples=["2026-01-31"])]
Cursor = Annotated[str | None, Query(max_length=300, description="`page.next_cursor` of the page"
                                                                 " before. Keep all filters.")]
Fresh = Annotated[bool, Query(description="Answer 503 `stale_data` when the data is too old.")]
Size = Annotated[int | None, Query(ge=0, le=100)]
Part = Annotated[float | None, Query(ge=0, le=1)]
RANK = {"insufficient": 0, "low": 1, "medium": 2, "high": 3}
bearer = HTTPBearer(auto_error=False, scheme_name="ApiKey",
                    description="`Authorization: Bearer KEY`. See docs/api/authentication.md.")


def cut(items: list, limit: int, cursor: str | None, version: str, request: Request
        ) -> tuple[list, m.Page]:
    """One page. The cursor holds the data version, so pages of two runs are never mixed."""
    asked = digest([request.url.path, sorted((k, v) for k, v in request.query_params.multi_items()
                                             if k not in ("cursor", "limit"))], 12)
    start = 0
    if cursor:
        try:
            start, was, about = json.loads(base64.urlsafe_b64decode(cursor.encode()))
            valid = isinstance(start, int) and start >= 0 and about == asked
        except (ValueError, TypeError):
            valid = False
        if not valid:
            raise Problem(400, "invalid_cursor", "This cursor does not belong to this request.")
        if was != version:
            raise Problem(409, "data_changed", "The data changed. Start again without a cursor.",
                          retryable=True)
    end = start + limit
    after = base64.urlsafe_b64encode(json.dumps([end, version, asked]).encode()).decode(
        ) if end < len(items) else None
    return items[start:end], m.Page(total=len(items), limit=limit, next_cursor=after)


def at_least(value: str, floor: str | None) -> bool:
    return floor is None or RANK[value] >= RANK[floor]


def day(value: str | None, name: str) -> datetime | None:
    if value is None:
        return None
    found = moment(value)
    if found is None:
        raise Problem(400, "invalid_request", f"{name} must be a date or a time with a zone.")
    return found


class Counts:
    def __init__(self) -> None:
        self.since, self.status, self.routes = stamp(utcnow()), Counter(), Counter()
        self.limited = self.denied = 0
        self.times: deque[float] = deque(maxlen=5000)

    def seen(self) -> m.Metrics:
        times = sorted(self.times)

        def at(part: float) -> float | None:
            return round(times[min(len(times) - 1, int(part * len(times)))], 2) if times else None

        return m.Metrics(since=self.since, requests=sum(self.status.values()),
                         by_status={str(k): v for k, v in sorted(self.status.items())},
                         rate_limited=self.limited, auth_failures=self.denied,
                         latency_ms_p50=at(0.5), latency_ms_p95=at(0.95),
                         by_route=dict(self.routes))


def create_app(data: Path, keys: Keys, audit: Audit | None = None,
               now: Callable[[], datetime] = utcnow, limiter: Limiter | None = None) -> FastAPI:
    store, counts = Store(data, now), Counts()
    limiter, audit = limiter or Limiter(), audit or Audit(None)
    kept: OrderedDict[tuple, tuple[bytes, str]] = OrderedDict()
    app = FastAPI(title="Kaibo Intel API", version=VERSION, description=ABOUT,
                  docs_url="/docs", redoc_url=None, openapi_url=f"{BASE}/openapi.json")

    # ------------------------------------------------------------ every request

    def problem(request: Request, status: int, code: str, text: str, *, retryable: bool = False,
                details: Iterable[str] = (), freshness: m.Freshness | None = None,
                headers: dict | None = None) -> JSONResponse:
        body = m.ErrorAnswer(error=m.ErrorBody(
            code=code, message=text, retryable=retryable, details=list(details)[:10],
            freshness=freshness), request_id=request.state.request_id)
        return JSONResponse(body.model_dump(mode="json"), status, headers)

    @app.middleware("http")
    async def frame(request: Request, call_next):
        began = time.perf_counter()
        given = request.headers.get("x-request-id", "")
        request.state.request_id = given if REQUEST_ID.fullmatch(given) else secrets.token_hex(12)
        trace = TRACE.fullmatch(request.headers.get("traceparent", ""))
        trace_id = trace[1] if trace else secrets.token_hex(16)
        request.state.caller, request.state.limits = None, {}
        try:
            response = await call_next(request)
        except Exception as exc:  # noqa: BLE001 - one bad request must not end the server
            last = traceback.extract_tb(exc.__traceback__)[-1]
            audit.write(kind="failure", request_id=request.state.request_id,
                        error=type(exc).__name__, where=f"{Path(last.filename).name}:{last.lineno}")
            response = problem(request, 500, "internal_error", "This request failed on our side.",
                               retryable=True)
        spent = 1000 * (time.perf_counter() - began)
        route = getattr(request.scope.get("route"), "path", "unknown")
        response.headers.update({
            "X-Request-Id": request.state.request_id, "X-Content-Type-Options": "nosniff",
            "traceparent": f"00-{trace_id}-{secrets.token_hex(8)}-01", **request.state.limits})
        counts.status[response.status_code] += 1
        counts.routes[route] += 1
        counts.times.append(spent)
        caller: Caller | None = request.state.caller
        audit.write(kind="request", request_id=request.state.request_id, trace_id=trace_id,
                    service=caller.service if caller else None,
                    key_id=caller.key_id if caller else None, method=request.method, route=route,
                    status=response.status_code, ms=round(spent, 1))
        return response

    @app.exception_handler(Problem)
    async def refused(request: Request, no: Problem):
        headers = {"Retry-After": "3600"} if no.status == 503 else None
        return problem(request, no.status, no.code, str(no), retryable=no.retryable,
                       details=no.details, freshness=no.freshness, headers=headers)

    @app.exception_handler(RequestValidationError)
    async def wrong(request: Request, exc: RequestValidationError):
        # The place and the rule, not the value: a value could be anything.
        return problem(request, 400, "invalid_request", "A value in the request is not valid.",
                       details=[f"{e['loc'][-1]}: {e['msg']}" for e in exc.errors()])

    @app.exception_handler(HTTPException)
    async def framework(request: Request, exc: HTTPException):
        code, text = {404: ("not_found", "There is nothing at this address."),
                      405: ("read_only", "This API can only be read.")}.get(
            exc.status_code, ("invalid_request", "The request is not valid."))
        return problem(request, exc.status_code, code, text, headers=exc.headers)

    # ------------------------------------------------------------ keys and limits

    def may(scope: str):
        def check(request: Request, _token: Annotated[object, Depends(bearer)]) -> Caller:
            head = request.headers.get("authorization", "")
            kind, _, value = head.partition(" ")
            try:
                caller = keys.check(value.strip() if kind.lower() == "bearer" else None)
            except Denied as no:
                counts.denied += 1
                peer = request.client.host if request.client else "unknown"
                good, _, wait = limiter.take(f"ip:{peer}", UNKNOWN_CALLERS_PER_MINUTE)
                raise Unwelcome(401 if good else 429, no.code if good else "rate_limited",
                                str(no) if good else "Too many failed requests.", wait) from None
            request.state.caller = caller
            good, left, wait = limiter.take(caller.key_id, caller.per_minute)
            request.state.limits = {
                "RateLimit-Limit": str(caller.per_minute), "RateLimit-Remaining": str(left),
                "RateLimit-Reset": str(int(60 * (caller.per_minute - left) / caller.per_minute))}
            if not good:
                counts.limited += 1
                raise Unwelcome(429, "rate_limited", "Too many requests with this key.", wait)
            if scope not in caller.scopes:
                raise Unwelcome(403, "missing_permission", f"This key lacks {scope}.")
            return caller
        return check

    class Unwelcome(Exception):
        def __init__(self, status: int, code: str, text: str, wait: float = 0) -> None:
            super().__init__(text)
            self.status, self.code, self.wait = status, code, wait

    @app.exception_handler(Unwelcome)
    async def unwelcome(request: Request, no: Unwelcome):
        headers = {"WWW-Authenticate": "Bearer"} if no.status == 401 else (
            {"Retry-After": str(int(no.wait) + 1)} if no.status == 429 else None)
        return problem(request, no.status, no.code, str(no), retryable=no.status == 429,
                       headers=headers)

    # ------------------------------------------------------------ the addresses

    def get(path: str, scope: str, summary: str, tag: str):
        """Register one address. The function returns (data, page or None, meta)."""
        def add(function):
            # FastAPI reads the parameters from the signature: ours plus the shared ones.
            signature = inspect.signature(function, eval_str=True)
            shape = signature.return_annotation
            known = set(signature.parameters) - {"request", "snap"}

            def run(request: Request, **values) -> Response:
                if extra := set(request.query_params) - known - {"require_fresh"}:
                    raise Problem(400, "invalid_request", "A parameter is not known here.",
                                  details=[f"{x[:40]}: unknown" for x in sorted(extra)])
                snap = store.current()
                fresh = values.pop("require_fresh")
                # Freshness changes with the clock, so an answer is kept for a minute at most.
                key = (snap.version, int(now().timestamp() // 60), request.url.path,
                       str(request.query_params))
                held = kept.get(key)  # one step: other threads may drop the entry
                if held:
                    raw, state = held
                else:
                    body = shape(**function(request=request, snap=snap, **values))
                    state = body.meta.freshness.state.value
                    raw = body.model_dump_json().encode()
                    if len(raw) < KEPT_BYTES:
                        kept[key] = raw, state
                        with contextlib.suppress(KeyError):
                            while len(kept) > KEPT_ANSWERS:
                                kept.popitem(last=False)
                if fresh and state != "fresh":
                    age = shape.model_validate_json(raw).meta.freshness
                    raise Problem(503, "stale_data", "The data is too old to rely on.",
                                  retryable=True, freshness=age)
                tag_ = f'"{hashlib.sha256(raw).hexdigest()[:32]}"'
                headers = {"ETag": tag_, "Cache-Control": "private, max-age=60",
                           "X-Data-Freshness": state, "X-Data-Version": snap.version,
                           "Vary": "Authorization"}
                asked = [t.strip().removeprefix("W/")
                         for t in request.headers.get("if-none-match", "").split(",")]
                if tag_ in asked:
                    return Response(status_code=304, headers=headers)
                return Response(raw, headers=headers, media_type="application/json")

            shared = inspect.signature(shared_parameters, eval_str=True)
            run.__signature__ = signature.replace(return_annotation=Response, parameters=[
                *shared.parameters.values(),
                *(p.replace(kind=p.KEYWORD_ONLY) for n, p in signature.parameters.items()
                  if n not in ("request", "snap"))])
            run.__name__ = function.__name__
            app.get(BASE + path, response_model=shape, summary=summary, tags=[tag],
                    description=(function.__doc__ or summary) + f"\n\nPermission: `{scope}`.",
                    operation_id=function.__name__, dependencies=[Depends(may(scope))],
                    openapi_extra={"x-permission": scope},
                    responses={200: {"headers": ANSWER_HEADERS}, 304: {
                        "description": "Not changed since the ETag that you sent"}} | {
                        k: {"model": m.ErrorAnswer, "description": v, "headers": {
                            n: HEADERS[n] for n in ("X-Request-Id", *(
                                ("Retry-After",) if k in (429, 503) else ()))}}
                        for k, v in ERRORS.items()})(run)
            return function
        return add

    def shared_parameters(request: Request, *, require_fresh: Fresh = False) -> None:
        """Only its signature is used."""

    def one(data: object, meta: m.Meta) -> dict:
        return {"data": data, "meta": meta}

    def many(items: list, limit: int, cursor: str | None, snap: Snapshot, request: Request,
             *parts: str, make: Callable = lambda x: x, gaps: Iterable[m.Gap] = ()) -> dict:
        shown, page = cut(items, limit, cursor, snap.version, request)
        return {"data": [make(x) for x in shown], "page": page,
                "meta": snap.meta(*parts, gaps=gaps)}

    def summary_of(event: m.EventDetail) -> m.EventSummary:
        return m.EventSummary(**{k: getattr(event, k) for k in m.EventSummary.model_fields})

    def active(snap: Snapshot, everything: bool) -> list[str]:
        """Measures that apply now. Others only on request: they have no effect today."""
        snap.need("impacts")
        return [n for n in snap.numbers if everything or snap.events[n].in_effect]

    # ---- events

    @get("/events", "events:read", "List events", "Events")
    def list_events(
        request: Request, snap: Snapshot,
        type: m.EventType | None = None, category: str | None = Query(None, max_length=40),
        country: str | None = Query(None, pattern="^[A-Za-z]{2}$"), region: m.Region | None = None,
        status: m.EventStatus | None = None, min_severity: Part = None,
        min_economic_significance: Part = None,
        since: str | None = Query(None, description="Last development at or after this time."),
        until: str | None = Query(None, description="Last development at or before this time."),
        min_confidence: m.Confidence | None = None,
        industry: str | None = Query(None, max_length=80, description=(
            "Part of the name of an industry on the event's path, or a whole sector name.")),
        company: str | None = Query(None, pattern="^[A-Za-z][A-Za-z0-9.-]{0,9}$", description=(
            "Ticker that is named in the event or has a figure above the floor.")),
        has_figures: bool | None = None,
        sort: Literal["latest", "severity", "economic_significance", "reach"] = "latest",
        limit: Limit = 50, cursor: Cursor = None,
    ) -> m.Many[m.EventSummary]:
        """World events from reports, and assessed measures with figures per company. A measure has
        no severity or significance score: filters on them leave it out."""
        start, end = day(since, "since"), day(until, "until")
        if "events" not in snap.files and "impacts" not in snap.files:
            snap.need("events")
        ticker = snap.firm(company)["ticker"] if company else None

        def passes(e: m.EventDetail) -> bool:
            at = moment(e.latest_development)
            size, weight = e.dimensions.severity, e.dimensions.economic_significance
            return ((type is None or e.type == type) and (category is None or e.category == category)
                    and (country is None or country.upper() in e.countries)
                    and (region is None or region in e.regions)
                    and (status is None or e.status == status)
                    and (min_severity is None or (size is not None and size >= min_severity))
                    and (min_economic_significance is None or (
                        weight is not None and weight >= min_economic_significance))
                    and (start is None or (at is not None and at >= start))
                    and (end is None or (at is not None and at <= end))
                    and at_least(e.confidence, min_confidence)
                    and (has_figures is None or (e.assessment_id is not None) == has_figures)
                    and (industry is None or on_path(snap, e, industry.lower()))
                    and (ticker is None or ticker in e.named_companies or (
                        e.assessment_id is not None
                        and snap.cell(e.assessment_id, ticker)[0].coverage == "estimated")))

        found = [e for e in snap.events.values() if passes(e)]
        found.sort(key=lambda e: e.event_id)
        order = {"latest": lambda e: e.latest_development or "",
                 "reach": lambda e: -e.reach.rank if e.reach else float("-inf")}
        found.sort(key=order.get(sort, lambda e: getattr(e.dimensions, sort) or 0), reverse=True)
        return many(found, limit, cursor, snap, request, "events", "impacts", make=summary_of)

    def on_path(snap: Snapshot, e: m.EventDetail, words: str) -> bool:
        if not e.assessment_id:
            return False
        nodes = snap.graphs.get(e.assessment_id, {}).get("nodes", [])
        return any(n["kind"] == "industry" and words in n["name"].lower() for n in nodes) or any(
            s[0].lower() == words and any(v[1] for v in s[1:])
            for s in snap.numbers[e.assessment_id]["sectors"])

    @get("/events/{event_id}", "events:read", "One event", "Events")
    def get_event(request: Request, snap: Snapshot, event_id: EventId) -> m.One[m.EventDetail]:
        """Everything known about one event, with sources. An id that was merged into another event
        gives that event."""
        event = snap.event(event_id)
        return one(event, snap.meta("events" if event.type == "news" else "impacts"))

    @get("/events/{event_id}/timeline", "events:read", "How an event developed", "Events")
    def get_event_timeline(request: Request, snap: Snapshot, event_id: EventId,
                           limit: Limit = 100, cursor: Cursor = None) -> m.Many[m.Development]:
        """Oldest first."""
        steps, gaps = snap.timeline(event_id)
        return many(steps, limit, cursor, snap, request, "events", gaps=gaps)

    @get("/events/{event_id}/impact", "impacts:read", "Economic impact of an event", "Impact")
    def get_event_impact(request: Request, snap: Snapshot, event_id: EventId
                         ) -> m.One[m.EventImpact]:
        """Totals for all S&P 500 companies and per sector, with method and assumptions. 404
        `not_assessed` if the event has no figures. That does not mean no effect."""
        return one(snap.event_impact(event_id), snap.meta("impacts"))

    @get("/events/{event_id}/companies", "impacts:read", "Companies touched by an event", "Impact")
    def list_event_companies(
        request: Request, snap: Snapshot, event_id: EventId,
        direction: m.Direction | None = None,
        min_magnitude: Size = None, max_magnitude: Size = None,
        min_confidence: m.Confidence | None = None, time_horizon: m.Horizon | None = None,
        sector: str | None = Query(None, max_length=60), exposure_type: m.ExposureType | None = None,
        include_unknown: bool = Query(False, description=(
            "Also companies without a figure. They are unknown, not zero.")),
        sort: Literal["magnitude", "confidence", "relevance"] = Query("magnitude", description=(
            "`relevance`: magnitude, but a figure from a filing comes before an average.")),
        limit: Limit = 50, cursor: Cursor = None,
    ) -> m.Many[m.CompanyImpact]:
        """Largest first. `direction=unknown` also turns on include_unknown."""
        snap.need("impacts", "companies")
        name = snap.assessed(event_id).event_id
        wide = include_unknown or direction == "unknown"
        found = []
        for ticker in snap.rows[name]:
            if ticker not in snap.firms:
                continue
            a = snap.cell(name, ticker)[0]
            if ((a.coverage in ("no_link_found", "not_assessed") and not wide)
                    or (direction and a.direction != direction)
                    or (min_magnitude is not None and (a.overall_magnitude or 0) < min_magnitude)
                    or (max_magnitude is not None and (a.overall_magnitude or 0) > max_magnitude)
                    or not at_least(a.confidence, min_confidence)
                    or (time_horizon and a.time_horizon != time_horizon)
                    or (sector and snap.firms[ticker]["sector"].lower() != sector.lower())):
                continue
            if exposure_type and exposure_type not in {
                    e.type for e in snap.impact(name, ticker).exposures}:
                continue
            size, sure = a.overall_magnitude or 0, RANK[a.confidence]
            order = {"magnitude": (size, sure), "confidence": (sure, size),
                     "relevance": (size + 15 * (sure >= 2), sure)}[sort]
            found.append((order, ticker))
        found.sort(key=lambda x: x[1])
        found.sort(key=lambda x: x[0], reverse=True)
        return many(found, limit, cursor, snap, request, "impacts", "companies", "links",
                    make=lambda x: snap.impact(name, x[1]))

    @get("/events/{event_id}/graph", "graph:read", "Paths from an event to companies", "Graph")
    def get_event_graph(
        request: Request, snap: Snapshot, event_id: EventId,
        include: Literal["largest", "all_companies"] = "largest",
        min_confidence: m.Confidence | None = None,
        relationship: m.Relationship | None = None,
    ) -> m.One[m.Graph]:
        """Ready to draw. Only the largest paths are traced one by one; `not_shown` counts the rest.
        `all_companies` adds each other company with its total effect, without a traced path."""
        graph = snap.graph(event_id, include == "all_companies")
        gaps = []
        if min_confidence or relationship:
            graph.edges = [e for e in graph.edges if at_least(e.confidence, min_confidence)
                           and relationship in (None, e.relationship)]
            ends = {x for e in graph.edges for x in (e.source, e.target)}
            graph.nodes = [n for n in graph.nodes if n.id in ends or n.kind == "event"]
        if graph.not_shown:
            gaps.append(m.Gap(part="graph", code="truncated", text=(
                "Smaller paths are not traced one by one. See not_shown.")))
        return one(graph, snap.meta("channels", "impacts", gaps=gaps))

    @get("/events/{event_id}/evidence", "events:read", "The evidence for an event", "Events")
    def list_event_evidence(request: Request, snap: Snapshot, event_id: EventId,
                            limit: Limit = 50, cursor: Cursor = None) -> m.Many[m.Evidence]:
        """Every document behind an event and its development, official ones first, then newest first."""
        event = snap.event(event_id)
        steps, gaps = snap.timeline(event_id)
        found = {e.evidence_id: e for held in (event, *steps) for e in held.evidence}
        rows = sorted(found.values(), key=lambda e: (e.published_at or "", e.evidence_id), reverse=True)
        rows.sort(key=lambda e: not e.official)
        return many(rows, limit, cursor, snap, request,
                    "events" if event.type == "news" else "impacts", gaps=gaps)

    @get("/storylines", "events:read", "Events that belong together", "Events")
    def list_storylines(request: Request, snap: Snapshot,
                        country: Annotated[str | None, Query(pattern="^[A-Z]{2}$")] = None,
                        limit: Limit = 20, cursor: Cursor = None) -> m.Many[m.Storyline]:
        """The latest development first. `country` is a code of two letters."""
        rows = [s for s in snap.storylines.values() if country is None or country in s.countries]
        return many(rows, limit, cursor, snap, request, "storylines")

    @get("/storylines/{storyline_id}", "events:read", "One storyline", "Events")
    def get_storyline(request: Request, snap: Snapshot,
                      storyline_id: Annotated[str, InPath(pattern="^[a-zA-Z0-9_-]{3,80}$")],
                      ) -> m.One[m.Storyline]:
        """The events of one storyline and its developments."""
        if not (found := snap.storylines.get(storyline_id)):
            raise Problem(404, "storyline_not_found", f"There is no storyline {storyline_id}.")
        return one(found, snap.meta("storylines"))

    @get("/freshness", "events:read", "How fresh each step is", "Health")
    def get_freshness(request: Request, snap: Snapshot) -> m.One[m.DataFreshness]:
        """When the newest report was published and collected, when events and scores were built, and
        whether far fewer reports than usual arrived. `alarms` says what needs attention."""
        return one(snap.data_freshness(), snap.meta("freshness"))

    @get("/evidence/{evidence_id}", "events:read", "One piece of evidence", "Events")
    def get_evidence(
        request: Request, snap: Snapshot,
        evidence_id: Annotated[str, InPath(pattern="^(src|lnk)_[0-9a-f]{16}$")],
    ) -> m.One[m.Evidence]:
        """The document, or the sentence in a filing, behind an `evidence_id`."""
        found = snap.evidence.get(evidence_id)
        if not found:
            snap.need(*(("links",) if evidence_id.startswith("lnk") else (
                "events", "impacts", "channels")))
            raise Problem(404, "evidence_not_found", f"There is no evidence {evidence_id}.")
        return one(found, snap.meta(*(("links",) if evidence_id.startswith("lnk") else (
            "events", "impacts", "channels"))))

    # ---- companies

    @get("/companies", "companies:read", "Search companies", "Companies")
    def list_companies(
        request: Request, snap: Snapshot,
        q: str | None = Query(None, max_length=60, description="Part of the name, or a ticker."),
        sector: str | None = Query(None, max_length=60), limit: Limit = 50, cursor: Cursor = None,
    ) -> m.Many[m.CompanyRef]:
        snap.need("companies")
        words = (q or "").strip().lower()
        found = [c for c in snap.firms.values()
                 if (not words or words in c["name"].lower() or c["ticker"].lower().startswith(words))
                 and (not sector or c["sector"].lower() == sector.lower())]
        found.sort(key=lambda c: (c["ticker"].lower() != words, c["ticker"]))
        return many(found, limit, cursor, snap, request, "companies", make=snap.company_ref)

    @get("/companies/{ticker}", "companies:read", "One company", "Companies")
    def get_company(request: Request, snap: Snapshot, ticker: Ticker) -> m.One[m.CompanyProfile]:
        """What it does, where it sells, accounts and debt. `missing` says what we do not know."""
        return one(snap.profile(ticker), snap.meta("companies", "links", "impacts"))

    @get("/companies/{ticker}/scorecard", "impacts:read", "One score for a company", "Scorecard")
    def get_scorecard(request: Request, snap: Snapshot, ticker: Ticker) -> m.One[m.Scorecard]:
        """Everything current that reaches the company, combined into one score from 0 to 100: 0 is
        heavy pressure, 50 neutral, 100 strong support. It is a size, not a probability. `drivers`
        shows how the score is made, `could_come_next` what is not in it yet."""
        return one(snap.scorecard(ticker), snap.meta("scorecards", "companies"))

    @get("/companies/{ticker}/scorecard/history", "impacts:read", "Past scores of a company", "Scorecard")
    def list_past_scores(request: Request, snap: Snapshot, ticker: Ticker, limit: Limit = 50,
                         cursor: Cursor = None) -> m.Many[m.PastScore]:
        """Newest first, each as it was made that day. Later runs never change them. Compare only
        scores of the same `method_version`."""
        firm = snap.firm(ticker)
        rows = snap.past.get(firm["ticker"], [])
        gaps = [g for n, g in snap.gaps.items() if n.startswith("archive/")]
        return many(rows, limit, cursor, snap, request, "scorecards", gaps=gaps)

    @get("/companies/{ticker}/network", "graph:read", "All events that reach a company, as a network",
         "Scorecard")
    def get_company_network(request: Request, snap: Snapshot, ticker: Ticker
                            ) -> m.One[m.CompanyNetwork]:
        """The listed drivers of the scorecard, ready to draw. Shared steps are joined."""
        return one(snap.network(ticker), snap.meta("scorecards", "companies"))

    @get("/scorecards", "impacts:read", "Scores of all companies", "Scorecard")
    def list_scorecards(
        request: Request, snap: Snapshot, sector: str | None = Query(None, max_length=60),
        min_score: Size = None, max_score: Size = None,
        min_confidence: m.Confidence | None = None,
        sort: Literal["lowest", "highest", "largest_change", "ticker"] = "lowest",
        limit: Limit = 50, cursor: Cursor = None,
    ) -> m.Many[m.ScoreRow]:
        """Companies without a score come last and are left out by a filter on the score."""
        snap.need("scorecards", "companies")
        found = [c for c in snap.cards.values()
                 if (not sector or c["sector"].lower() == sector.lower())
                 and at_least(c["confidence"], min_confidence)
                 and (min_score is None or (c["score"] is not None and c["score"] >= min_score))
                 and (max_score is None or (c["score"] is not None and c["score"] <= max_score))]
        order = {"lowest": lambda c: c["score"], "highest": lambda c: -c["score"],
                 "largest_change": lambda c: -abs(c["change"] or 0), "ticker": lambda c: 0}[sort]
        found.sort(key=lambda c: (c["score"] is None, order(c) if c["score"] is not None else 0,
                                  c["ticker"]))
        return many(found, limit, cursor, snap, request, "scorecards", "companies",
                    make=lambda c: m.ScoreRow(**snap.score_row(c)))

    @get("/companies/{ticker}/exposures", "companies:read", "What a company depends on",
         "Companies")
    def list_company_exposures(
        request: Request, snap: Snapshot, ticker: Ticker,
        kind: str | None = Query(None, max_length=40), min_confidence: m.Confidence | None = None,
        current_only: bool = True, at: At = None, limit: Limit = 100, cursor: Cursor = None,
    ) -> m.Many[m.Dependency]:
        """Suppliers, customers, plants, markets and materials, each with a quoted sentence. An
        empty list means that we found none, not that there are none. `at` gives only what was
        published by that day."""
        found = [d for d in snap.dependencies(ticker, at)
                 if (kind is None or d.kind == kind) and at_least(d.confidence, min_confidence)
                 and (d.current or not current_only)]
        gaps = [] if found else [m.Gap(part="links", code="not_assessed", text=(
            "We found no matching statement. That does not prove that there is no exposure."))]
        return many(found, limit, cursor, snap, request, "links", "companies", gaps=gaps)

    @get("/network", "companies:read", "The whole network of companies", "Companies")
    def list_network(
        request: Request, snap: Snapshot, kind: str | None = Query(None, max_length=40),
        weakest_class: Annotated[int, Query(ge=1, le=5)] = 5, current_only: bool = True,
        at: At = None, limit: Limit = 100, cursor: Cursor = None,
    ) -> m.Many[m.Relation]:
        """Every relation that the engine holds, with its evidence and dates. `weakest_class=3` leaves
        out industry averages and hypotheses. `at` gives the network as published by that day."""
        found = [r for r in snap.relations(at)
                 if (kind is None or r.kind == kind) and r.evidence_class <= weakest_class
                 and (r.current or not current_only)]
        return many(found, limit, cursor, snap, request, "links")

    @get("/companies/{ticker}/events", "impacts:read", "Events that touch a company", "Companies")
    def list_company_events(
        request: Request, snap: Snapshot, ticker: Ticker, include_inactive: bool = False,
        limit: Limit = 50, cursor: Cursor = None,
    ) -> m.Many[m.EventSummary]:
        """Measures with a figure for it, largest first, then news that names it."""
        snap.need("impacts")
        firm = snap.firm(ticker)["ticker"]
        sized = [(snap.cell(n, firm)[0], n) for n in active(snap, include_inactive)]
        found = [snap.events[n] for a, n in sorted(
            sized, key=lambda x: -(x[0].overall_magnitude or 0)) if a.coverage == "estimated"]
        found += [e for e in snap.events.values()
                  if e.type == "news" and firm in e.named_companies]
        return many(found, limit, cursor, snap, request, "impacts", "companies", "events",
                    make=summary_of)

    @get("/companies/{ticker}/impact", "impacts:read", "All impact assessments of a company",
         "Impact")
    def get_company_impact(request: Request, snap: Snapshot, ticker: Ticker,
                           include_inactive: bool = False, include_unknown: bool = False
                           ) -> m.One[m.CompanyAggregate]:
        """Per event, with gains and losses apart. No sum over events: they overlap."""
        firm = snap.firm(ticker)["ticker"]
        names = [n for n in active(snap, include_inactive) if include_unknown or snap.cell(
            n, firm)[0].coverage in ("estimated", "below_floor")]
        names.sort(key=lambda n: -(snap.cell(n, firm)[0].overall_magnitude or 0))
        return one(snap.aggregate(firm, names), snap.meta("impacts", "companies", "links"))

    @get("/companies/{ticker}/impact/{event_id}", "impacts:read", "One company and one event",
         "Impact")
    def get_company_event_impact(request: Request, snap: Snapshot, ticker: Ticker,
                                 event_id: EventId) -> m.One[m.CompanyImpact]:
        """Answers for all S&P 500 companies. `coverage` tells an effect near zero from missing
        data."""
        snap.need("impacts")
        name = snap.assessed(event_id).event_id
        return one(snap.impact(name, ticker), snap.meta("impacts", "companies", "links"))

    @get("/companies/{ticker}/impact/{event_id}/history", "impacts:read",
         "How an assessment changed", "Impact")
    def get_company_event_history(request: Request, snap: Snapshot, ticker: Ticker,
                                  event_id: EventId) -> m.One[m.ImpactHistory]:
        """Every saved version from a record in which each entry holds the hash of the one before."""
        return one(snap.history(event_id, ticker), snap.meta("impacts", "companies"))

    @get("/companies/{ticker}/event-exposure", "impacts:read", "A company across active events",
         "Cross-event")
    def get_company_event_exposure(request: Request, snap: Snapshot, ticker: Ticker,
                                   include_inactive: bool = False
                                   ) -> m.One[m.CompanyEventExposure]:
        """A short row per event. Also shows unknown ones, so that a gap is visible."""
        firm = snap.firm(ticker)
        names = active(snap, include_inactive)
        rows = [m.EventExposure(event=snap.ref(snap.events[n]), assessment=a, profit_effect_usd=p,
                                sales_at_risk_usd=s)
                for n in names for a, p, s in [snap.cell(n, firm["ticker"])]]
        rows.sort(key=lambda r: -(r.assessment.overall_magnitude or 0))
        used = [r.event.event_id for r in rows if r.assessment.coverage == "estimated"]
        return one(m.CompanyEventExposure(company=snap.company_ref(firm), events=rows,
                                          may_overlap=snap.overlaps(used)),
                   snap.meta("impacts", "companies"))

    @get("/sectors/{sector}/event-exposure", "impacts:read", "A sector across active events",
         "Cross-event")
    def list_sector_event_exposure(
        request: Request, snap: Snapshot,
        sector: Annotated[str, InPath(max_length=60, examples=["Industrials"])],
        include_inactive: bool = False, limit: Limit = 50, cursor: Cursor = None,
    ) -> m.Many[m.SectorEventExposure]:
        snap.need("companies")
        names = {c["sector"].lower(): c["sector"] for c in snap.firms.values()}
        found = names.get(sector.replace("-", " ").lower())
        if not found:
            raise Problem(404, "sector_not_found", f"There is no sector {sector}.",
                          details=sorted(names.values()))

        def weight(name: str) -> float:
            row = next((s for s in snap.numbers[name]["sectors"] if s[0] == found), None)
            return -max(abs(v[1] or 0) for v in row[1:]) if row else 0

        return many(sorted(active(snap, include_inactive), key=weight), limit, cursor, snap,
                    request, "impacts", "companies", make=lambda n: snap.sector_exposure(found, n))

    @get("/impact-matrix", "impacts:read", "Events against companies", "Cross-event")
    def get_impact_matrix(
        request: Request, snap: Snapshot,
        event_id: Annotated[list[str] | None, Query(max_length=30, description="Repeatable.")] = None,
        ticker: Annotated[list[str] | None, Query(max_length=200, description="Repeatable.")] = None,
        sector: str | None = Query(None, max_length=60), min_magnitude: Size = None,
        include_inactive: bool = False, limit: Limit = 50, cursor: Cursor = None,
    ) -> m.MatrixAnswer:
        """Pages over companies. Cells without a figure are left out: ask for the pair to see why.
        With `min_magnitude`, companies without such a cell are left out too."""
        snap.need("impacts", "companies")
        names = [snap.assessed(e).event_id for e in dict.fromkeys(event_id)] if event_id else (
            active(snap, include_inactive))
        names = list(dict.fromkeys(names))
        firms = [snap.firm(t) for t in dict.fromkeys(ticker)] if ticker else list(
            snap.firms.values())
        rows = []
        for firm in firms:
            if sector and firm["sector"].lower() != sector.lower():
                continue
            cells = [n for n in names
                     if (a := snap.cell(n, firm["ticker"])[0]).coverage in ("estimated", "below_floor")
                     and (a.overall_magnitude or 0) >= (min_magnitude or 0)]
            if cells or min_magnitude is None:
                rows.append((firm, cells))
        rows.sort(key=lambda r: r[0]["ticker"])
        shown, page = cut(rows, limit, cursor, snap.version, request)
        return {"data": m.Matrix(
            events=[snap.ref(snap.events[n]) for n in names],
            rows=[m.MatrixRow(company=snap.company_ref(firm), cells=[
                snap.brief(m.MatrixCell, n, firm["ticker"], event_id=n) for n in cells])
                for firm, cells in shown]), "page": page, "meta": snap.meta("impacts", "companies")}

    # ---- health: open to monitors, without data

    @app.get(f"{BASE}/health/live", tags=["Health"], operation_id="get_live",
             summary="Is the server up?")
    def live() -> m.Live:
        return m.Live()

    @app.get(f"{BASE}/health", tags=["Health"], operation_id="get_health",
             summary="Is the data complete and fresh?")
    def healthy() -> m.Health:
        """No key needed. `degraded`: some part is old or missing. `unavailable`: do not use it."""
        try:
            return store.current().health()
        except OSError:
            return m.Health(status="unavailable", release_stage=RELEASE_STAGE, data_version=None,
                            model_version=None, parts={}, gaps=[])

    @app.get(f"{BASE}/metrics", tags=["Health"], operation_id="get_metrics",
             summary="Requests and answer times since the start",
             dependencies=[Depends(may("ops:read"))], openapi_extra={"x-permission": "ops:read"},
             responses={k: {"model": m.ErrorAnswer, "description": ERRORS[k]}
                        for k in (401, 403, 429)})
    def metrics() -> m.Metrics:
        """Permission: `ops:read`."""
        return counts.seen()

    def describe() -> dict:
        if not app.openapi_schema:
            body = get_openapi(title=app.title, version=app.version, description=app.description,
                               routes=app.routes, tags=[{"name": n} for n in (
                                   "Scorecard", "Events", "Impact", "Companies", "Graph",
                                   "Cross-event", "Health")])
            for path in body["paths"].values():
                for operation in path.values():
                    operation["responses"].pop("422", None)  # we answer 400
            for unused in ("HTTPValidationError", "ValidationError"):
                body["components"]["schemas"].pop(unused, None)
            body["x-permissions"] = SCOPES
            app.openapi_schema = body
        return app.openapi_schema

    app.openapi = describe
    app.state.store, app.state.keys = store, keys
    return app
