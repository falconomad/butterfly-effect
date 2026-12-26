"""What we know about some tickers, for a program that must never depend on us.

`ContextReader.read` never raises and never takes longer than its deadline. It gives background
only. There is no field for an order, a size or a buy or sell signal, and there must never be one.
"""

from __future__ import annotations

import math
import re
import threading
import time
from collections.abc import Callable, Iterable
from dataclasses import asdict, dataclass, replace
from datetime import UTC, datetime
from enum import StrEnum
from typing import Any

from .client import Client
from .errors import (
    ApiError,
    AuthenticationError,
    CircuitOpen,
    NetworkError,
    NotFound,
    PermissionDenied,
    RateLimited,
    StaleData,
)
from .models import CLOCK_SKEW, CompanyImpact, Meta, One, moment

USE = "context only"
MOST_TICKERS = 200
MARGIN = 0.05  # seconds kept for handing over the result
TICKER = re.compile(r"[A-Z][A-Z0-9.-]{0,9}")
RANK = {"insufficient": 0, "low": 1, "medium": 2, "high": 3}


class Status(StrEnum):
    ok = "ok"
    partial = "partial"  # usable, but `reasons` names something that is missing
    stale = "stale"
    not_covered = "not_covered"
    unavailable = "unavailable"
    unauthorised = "unauthorised"


@dataclass(frozen=True)
class Part:
    """One way in which one event touches the company. Yearly dollars before the company reacts."""

    event_id: str
    event_title: str
    kind: str
    mechanism: str
    usd: float | None  # minus is a loss; None is unknown, not zero
    pct_revenue: float | None
    magnitude: int | None  # 0 to 100 on a fixed scale; not a probability
    confidence: str
    evidence_ids: tuple[str, ...]


@dataclass(frozen=True)
class EventNote:
    event_id: str
    event_title: str
    coverage: str


@dataclass(frozen=True)
class Driver:
    """One event in the score, in percent of a year's sales. Central figures."""

    event_id: str
    event_title: str
    kind: str  # measure: figures of the engine; news: a rough rule; chain: by way of a partner
    direction: str
    positive_pct_sales: float | None
    negative_pct_sales: float | None
    path: tuple[str, ...]
    why: str
    basis: str
    confidence: str
    evidence_ids: tuple[str, ...]


@dataclass(frozen=True)
class Coming:
    """Not in the score, because it has not happened. Nobody says how likely it is."""

    event_id: str
    event_title: str
    kind: str
    status: str
    score_if: int | None  # the score if this were in force today
    why: str


@dataclass(frozen=True)
class Age:
    state: str  # fresh, stale or unknown, after our own check
    as_of: str | None
    fresh_until: str | None


@dataclass(frozen=True)
class CompanyContext:
    """`positive` and `negative` are None if we do not know, and empty if we know of nothing.

    `score` tells how large the pressure or the support from all current events is: 0 is heavy
    pressure, 50 neutral, 100 strong support. It is a size, never a probability and no price
    forecast. None if it is unknown or cannot be used, and then all fields of the score are empty.
    """

    ticker: str
    status: Status
    reasons: tuple[str, ...] = ()
    positive: tuple[Part, ...] | None = None
    negative: tuple[Part, ...] | None = None
    near_zero: tuple[EventNote, ...] = ()  # looked at, and below the floor
    unknown: tuple[EventNote, ...] = ()  # no link found or no data: not the same as zero
    confidence: str | None = None  # the lowest of all parts
    score: int | None = None
    score_low: int | None = None
    score_high: int | None = None
    score_without_news: int | None = None  # only measures with figures
    change: int | None = None  # of the score, against the day before
    score_confidence: str | None = None
    drivers: tuple[Driver, ...] = ()  # largest first
    could_come_next: tuple[Coming, ...] = ()
    evidence_ids: tuple[str, ...] = ()
    evidence_basis: tuple[str, ...] = ()
    freshness: Age | None = None
    data_version: str | None = None
    request_id: str | None = None
    use: str = USE

    @property
    def usable(self) -> bool:
        return self.status in (Status.ok, Status.partial)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


class ContextReader:
    def __init__(self, client: Client, *,
                 clock: Callable[[], datetime] = lambda: datetime.now(UTC)) -> None:
        self._client, self._clock = client, clock
        self._busy = threading.Lock()

    def read(self, tickers: Iterable[str], deadline_seconds: float = 5
             ) -> dict[str, CompanyContext]:
        """One result per ticker, under the name that was given. Always returns in time."""
        began, names = time.monotonic(), []
        found: dict[str, CompanyContext] = {}
        try:
            listed = [tickers] if isinstance(tickers, str) else tickers
            names = list(dict.fromkeys(str(t) for t in listed))
            seconds = float(deadline_seconds)
            end = began + (min(seconds, 3600) if math.isfinite(seconds) else 0)
            if not self._busy.acquire(blocking=False):
                return self._filled(names, found, "The last reading has not ended yet.")
            done = threading.Event()
            try:
                threading.Thread(target=self._work, args=(names, end - MARGIN, found, done),
                                 daemon=True, name="butterfly-effect-context").start()
            except BaseException:
                self._busy.release()
                raise
            done.wait(max(0.0, end - time.monotonic()))
            return self._filled(names, found, "There was no answer in time.")
        except Exception as exc:  # noqa: BLE001 - the caller must keep running, whatever happens
            return self._filled(names, found, f"Reading failed ({type(exc).__name__}).")

    @staticmethod
    def _filled(names: list[str], found: dict[str, CompanyContext], why: str
                ) -> dict[str, CompanyContext]:
        """A copy, so that a late answer cannot change it. A ticker without a result says why."""
        have = dict(found)
        return {n: have.get(n) or CompanyContext(n[:20], Status.unavailable, (why,))
                for n in names}

    def _work(self, names: list[str], end: float, found: dict[str, CompanyContext],
              done: threading.Event) -> None:
        try:
            self._read_all(names, end, found)
        except Exception as exc:  # noqa: BLE001 - see read
            for n in names:
                found.setdefault(n, CompanyContext(
                    n[:20], Status.unavailable, (f"Reading failed ({type(exc).__name__}).",)))
        finally:
            self._busy.release()
            done.set()

    def _read_all(self, names: list[str], end: float, found: dict[str, CompanyContext]) -> None:
        good = []
        for n in names:
            if not TICKER.fullmatch(n.upper()):
                found[n] = CompanyContext(n[:20], Status.not_covered, ("This is not a ticker.",))
            elif len(good) >= MOST_TICKERS:
                found[n] = CompanyContext(n, Status.unavailable, (
                    f"Not asked: at most {MOST_TICKERS} tickers in one reading.",))
            else:
                good.append(n)
        if not good:
            return
        stop: CompanyContext | None = None
        for n in good:
            ticker = n.upper()
            if stop is not None:
                found[n] = replace(stop, ticker=ticker)
                continue
            card: One | ApiError | None = None
            try:
                answer = self._client.get_company_impact(
                    ticker, include_unknown=True, deadline=end - time.monotonic())
                result = judge(ticker, answer, self._clock())
                if result.status in (Status.ok, Status.partial, Status.not_covered):
                    try:
                        card = self._client.get_scorecard(ticker, deadline=end - time.monotonic())
                    except ApiError as exc:
                        card = exc
                    result = with_score(result, card, self._clock())
            except ApiError as exc:
                card, result = exc, failed(ticker, exc)
            found[n] = result
            # The next ticker would meet the same problem.
            if isinstance(card, NetworkError | RateLimited | AuthenticationError
                          | PermissionDenied):
                stop = failed("", card)


def failed(ticker: str, exc: ApiError) -> CompanyContext:
    """The status that an error stands for."""
    if isinstance(exc, AuthenticationError | PermissionDenied):
        status = Status.unauthorised
    elif isinstance(exc, StaleData):
        status = Status.stale
    elif isinstance(exc, NotFound) and exc.code == "company_not_found":
        status = Status.not_covered
    else:
        status = Status.unavailable
    why = "Not asked: the server failed several times." if isinstance(
        exc, CircuitOpen) else exc.message
    return CompanyContext(ticker, status, (why,), request_id=exc.request_id)


def too_old(meta: Meta, now: datetime) -> str | None:
    made = moment(meta.generated_at)
    if made and made > now + CLOCK_SKEW:
        return "The data is dated in the future. One of the clocks is wrong."
    return meta.freshness.problem(now)


def judge(ticker: str, answer: One, now: datetime) -> CompanyContext:
    """Turns one answer into a result."""
    meta, impacts = answer.meta, answer.data.impacts
    base = CompanyContext(ticker, Status.unavailable, data_version=meta.data_version,
                          request_id=answer.call.request_id if answer.call else None)
    if answer.data.company.ticker != ticker:
        return replace(base, reasons=("The answer is about another company.",))
    problem = too_old(meta, now)
    state = "fresh" if problem is None else "stale" if meta.freshness.state != "unknown" else (
        "unknown")
    base = replace(base, freshness=Age(state, meta.freshness.as_of, meta.freshness.fresh_until))
    if problem:
        return replace(base, status=Status.stale, reasons=(problem,))

    estimated = [i for i in impacts if i.assessment.coverage == "estimated"]
    small = [i for i in impacts if i.assessment.coverage == "below_floor"]
    rest = [i for i in impacts if i.assessment.coverage not in ("estimated", "below_floor")]
    reasons = [g.text for g in meta.gaps]
    if not meta.complete and not reasons:
        reasons.append("The server says that something is missing.")
    lacking = [i for i in rest if i.assessment.coverage != "no_link_found"]
    if lacking:
        reasons.append(f"For {len(lacking)} events the data to assess this company is missing.")
    unknown = tuple(map(note, rest))
    if not estimated and not small:
        return replace(base, status=Status.not_covered, unknown=unknown, reasons=(
            "No active event has a figure for this company. That does not mean no effect.",
            *reasons))
    parts = [p for i in estimated for p in parts_of(i)]
    if len(parts) != sum(len(i.exposures) for i in estimated):
        reasons.append("A part has a direction that is not known. It was left out.")
    sure = [str(i.assessment.confidence) for i in estimated]
    return replace(
        base, status=Status.partial if reasons else Status.ok, reasons=tuple(reasons),
        positive=tuple(p for way, p in parts if way == "positive"),
        negative=tuple(p for way, p in parts if way == "negative"),
        near_zero=tuple(map(note, small)), unknown=unknown,
        confidence=min(sure, key=lambda c: RANK.get(c, 0), default=None),
        evidence_ids=tuple(dict.fromkeys(e for _, p in parts for e in p.evidence_ids)),
        evidence_basis=tuple(dict.fromkeys(i.evidence_basis for i in estimated)))


def with_score(base: CompanyContext, found: One | ApiError, now: datetime) -> CompanyContext:
    """Adds the scorecard. Without a usable one the score stays None and `reasons` says why."""
    if isinstance(found, ApiError):
        problem, card = failed("", found).reasons[0], None
    else:
        card = found.data
        problem = (
            "The answer is about another company." if card.ticker != base.ticker else
            "The data changed between two answers." if found.meta.data_version != base.data_version
            else too_old(found.meta, now)) or (
            "Nothing is known that gives one." if card.score is None else None)
    if problem:
        return replace(base, reasons=(*base.reasons, f"No score: {problem}"), status=(
            Status.partial if base.usable else base.status))
    gaps = [g.text for g in found.meta.gaps if g.text not in base.reasons]
    if not found.meta.complete and not gaps and not base.reasons:
        gaps.append("The server says that something is missing for the score.")
    reasons = (*base.reasons, *gaps)
    # A company without figures can still have a score from news. Its reasons say so.
    return replace(
        base, status=Status.partial if reasons else Status.ok, reasons=reasons,
        score=card.score, score_low=card.score_low, score_high=card.score_high,
        score_without_news=card.score_without_news, change=card.change,
        score_confidence=str(card.confidence),
        drivers=tuple(Driver(
            event_id=d.event_id, event_title=d.title, kind=d.kind, direction=str(d.direction),
            positive_pct_sales=d.positive_pct_sales.central,
            negative_pct_sales=d.negative_pct_sales.central, path=tuple(d.path), why=d.why,
            basis=d.basis, confidence=str(d.confidence), evidence_ids=tuple(d.evidence_ids))
            for d in card.drivers),
        could_come_next=tuple(Coming(c.event_id, c.title, c.kind, c.status, c.score_if, c.why)
                              for c in card.could_come_next))


def note(impact: CompanyImpact) -> EventNote:
    return EventNote(impact.event.event_id, impact.event.title, str(impact.assessment.coverage))


def parts_of(impact: CompanyImpact) -> list[tuple[str, Part]]:
    """(direction, part). Gains and losses stay apart: they are never added up."""
    return [(str(x.direction), Part(
        event_id=impact.event.event_id, event_title=impact.event.title, kind=str(x.type),
        mechanism=x.mechanism, usd=x.usd, pct_revenue=x.pct_revenue, magnitude=x.magnitude,
        confidence=str(impact.assessment.confidence), evidence_ids=tuple(x.evidence_ids)))
        for x in impact.exposures if x.direction in ("positive", "negative")]
