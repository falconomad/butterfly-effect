"""The answers of /api/v1 as this client reads them. It shares no code with the server.

v1 may gain fields and words. So a field that is not listed here is ignored, and a word that is not
listed here stays a plain string. A missing field or a wrong type is an error: `BadAnswer`.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from enum import StrEnum
from typing import Annotated, TypeVar

from pydantic import BaseModel, ConfigDict, Field, PrivateAttr

CLOCK_SKEW = timedelta(minutes=5)
W = TypeVar("W", bound=StrEnum)
# A known word becomes the enum member. Any other word is kept as it is.
Word = Annotated[W | str, Field(union_mode="left_to_right")]
Score = Annotated[float, Field(ge=0, le=1)]
Magnitude = Annotated[int, Field(ge=0, le=100)]


class Model(BaseModel):
    model_config = ConfigDict(extra="ignore", strict=True, frozen=True, allow_inf_nan=False,
                              protected_namespaces=())


def moment(value: str | None) -> datetime | None:
    """A UTC time, or None if the text is not one."""
    try:
        found = datetime.fromisoformat(value or "")
        return (found if found.tzinfo else found.replace(tzinfo=UTC)).astimezone(UTC)
    except (ValueError, OverflowError):
        return None


# ---------------------------------------------------------------- words


class Direction(StrEnum):
    positive = "positive"
    negative = "negative"
    mixed = "mixed"
    neutral = "neutral"
    unknown = "unknown"


class NetDirection(StrEnum):
    positive = "positive"
    negative = "negative"
    neutral = "neutral"
    uncertain = "uncertain"
    unknown = "unknown"


class Confidence(StrEnum):
    high = "high"
    medium = "medium"
    low = "low"
    insufficient = "insufficient"


class Horizon(StrEnum):
    short_term = "short_term"
    medium_term = "medium_term"
    long_term = "long_term"


class Coverage(StrEnum):
    """`below_floor` is close to zero. `no_link_found` and `not_assessed` are unknown."""

    estimated = "estimated"
    below_floor = "below_floor"
    no_link_found = "no_link_found"
    not_assessed = "not_assessed"


class ExposureType(StrEnum):
    own_costs = "own_costs"
    supply_chain = "supply_chain"
    sales = "sales"
    gain = "gain"


class Relationship(StrEnum):
    direct = "direct"
    indirect = "indirect"
    downstream = "downstream"
    speculative = "speculative"
    aggregate = "aggregate"


class EventType(StrEnum):
    news = "news"
    assessed_measure = "assessed_measure"


class EventStatus(StrEnum):
    new = "new"
    developing = "developing"
    escalating = "escalating"
    de_escalating = "de-escalating"
    reversed = "reversed"
    resolved = "resolved"
    dormant = "dormant"
    in_force = "in_force"
    signed = "signed"
    passed = "passed"
    proposed = "proposed"
    suspended = "suspended"
    withdrawn = "withdrawn"
    ended = "ended"


class Region(StrEnum):
    africa = "africa"
    asia = "asia"
    europe = "europe"
    middle_east = "middle_east"
    north_america = "north_america"
    latin_america = "latin_america"
    oceania = "oceania"


class NodeKind(StrEnum):
    event = "event"
    country = "country"
    mechanism = "mechanism"
    commodity = "commodity"
    industry = "industry"
    company = "company"
    buyer = "buyer"
    possible_consequence = "possible_consequence"


class FreshnessState(StrEnum):
    fresh = "fresh"
    stale = "stale"
    unknown = "unknown"


# ---------------------------------------------------------------- around every answer


@dataclass(frozen=True)
class Call:
    """How an answer was obtained. Give `request_id` when you report a problem."""

    request_id: str | None
    traceparent: str | None
    attempts: int
    from_cache: bool  # the server said that our copy is still right


class Answer(Model):
    _call: Call | None = PrivateAttr(None)

    @property
    def call(self) -> Call | None:
        return self._call


class Freshness(Model):
    state: Word[FreshnessState]
    as_of: str | None
    fresh_until: str | None
    max_age_hours: int

    def problem(self, now: datetime | None = None) -> str | None:
        """Why this data must not be used, checked with our own clock. None: it is fresh."""
        now = now or datetime.now(UTC)
        made, until = moment(self.as_of), moment(self.fresh_until)
        if self.state == "stale":
            return "The server says that the data is too old."
        if self.state != "fresh" or made is None or until is None:
            return "The age of the data is not known."
        if made > now + CLOCK_SKEW:
            return "The data is dated in the future. One of the clocks is wrong."
        if now > until or now > made + timedelta(hours=self.max_age_hours):
            return "The data is too old by our own clock."
        return None


class Gap(Model):
    part: str
    code: str
    text: str


class Meta(Model):
    api_version: str = "v1"
    release_stage: str
    generated_at: str | None
    data_version: str
    model_version: str | None
    freshness: Freshness
    complete: bool
    gaps: list[Gap] = []
    notice: str


class Page(Model):
    total: int
    limit: int
    next_cursor: str | None


class One[T](Answer):
    data: T
    meta: Meta


class Many[T](Answer):
    data: list[T]
    page: Page
    meta: Meta


class ErrorBody(Model):
    code: str
    message: str
    retryable: bool
    details: list[str] = []
    freshness: Freshness | None = None


class ErrorAnswer(Model):
    error: ErrorBody
    request_id: str


# ---------------------------------------------------------------- events and evidence


class Evidence(Model):
    evidence_id: str
    kind: str
    url: str | None
    publisher: str | None
    title: str | None
    quote: str | None = None
    published_at: str | None = None
    retrieved_at: str | None = None
    official: bool | None = None
    language: str | None = None


class Dimensions(Model):
    severity: Score | None = None
    novelty: Score | None = None
    escalation: Score | None = None
    credibility: Score | None = None
    uncertainty: Score | None = None
    economic_significance: Score | None = None


class EventSummary(Model):
    event_id: str
    type: Word[EventType]
    title: str
    category: str
    summary: str
    status: Word[EventStatus]
    evidence_class: str
    verification: str
    confidence: Word[Confidence]
    countries: list[str]
    regions: list[Word[Region]]
    dimensions: Dimensions
    first_public: str | None
    latest_development: str | None
    assessment_id: str | None
    in_effect: bool | None


class MeasureStage(Model):
    stage: str
    decided: bool
    headline: str
    votes: int
    votes_of: int


class Reach(Model):
    rank: int
    companies: int
    gain_musd: float
    loss_musd: float


class EventDetail(EventSummary):
    measure_stage: MeasureStage | None = None
    reach: Reach | None = None
    actors: list[str]
    organisations: list[str]
    named_companies: list[str]
    location: str | None
    independent_sources: int | None
    languages: list[str]
    related_event_ids: list[str]
    news_event_ids: list[str]
    mechanisms: list[str]
    assumptions: list[str]
    uncertainties: list[str]
    evidence: list[Evidence]


class Development(Model):
    at: str
    kind: str
    title: str
    evidence: list[Evidence]


# ---------------------------------------------------------------- impact


class Range(Model):
    """Low, central and high case. The ends are assumptions, not an error margin."""

    low: float | None
    central: float | None
    high: float | None


class Assessment(Model):
    direction: Word[Direction]
    positive_magnitude: Magnitude | None
    negative_magnitude: Magnitude | None
    net_direction: Word[NetDirection]
    overall_magnitude: Magnitude | None
    confidence: Word[Confidence]
    time_horizon: Word[Horizon]
    coverage: Word[Coverage]


class Figures(Model):
    profit_effect_usd: Range | None
    profit_effect_pct_revenue: Range | None
    profit_effect_pct_operating_income: Range | None
    sales_at_risk_usd: Range | None
    sales_at_risk_pct_revenue: Range | None


class Exposure(Model):
    type: Word[ExposureType]
    relationship: Word[Relationship]
    mechanism: str
    direction: Word[Direction]
    magnitude: Magnitude | None
    usd: float | None
    pct_revenue: float | None
    evidence_ids: list[str]


class CompanyRef(Model):
    ticker: str
    name: str
    sector: str


class EventRef(Model):
    event_id: str
    title: str
    category: str
    status: Word[EventStatus]
    in_effect: bool | None


class CompanyImpact(Model):
    event: EventRef
    company: CompanyRef
    assessment: Assessment
    figures: Figures
    exposures: list[Exposure]
    evidence_basis: str
    mitigating_factors: list[str]
    assumptions: list[str]
    uncertainties: list[str]
    last_assessed_at: str | None
    assessment_version: str


class SectorTotals(Model):
    sector: str
    costs_usd: Range
    gains_usd: Range
    sales_at_risk_usd: Range


class Method(Model):
    summary: str
    magnitude: str
    confidence: str
    time_horizon: str
    limits: list[str]
    documentation: str


class EventImpact(Model):
    event: EventRef
    scope: str
    companies_assessed: int
    companies_by_direction: dict[str, int]
    costs_usd: Range
    gains_usd: Range
    sales_at_risk_usd: Range
    companies_without_dollars: int
    sectors: list[SectorTotals]
    mechanisms: list[str]
    assumptions: list[str]
    method: Method
    evidence: list[Evidence]
    last_assessed_at: str | None
    assessment_version: str


class VersionChange(Model):
    version: int
    assessed_at: str
    engine_commit: str | None
    profit_effect_usd: Range | None
    sales_at_risk_usd: Range | None
    change_central_usd: float | None
    record_hash: str


class ImpactHistory(Model):
    event_id: str
    ticker: str
    current_assessment_version: str
    versions: list[VersionChange]
    reading: str


class EventAmount(Model):
    event_id: str
    title: str
    usd: float | None
    pct_revenue: float | None


class CompanyAggregate(Model):
    company: CompanyRef
    events_assessed: int
    events_by_direction: dict[str, int]
    largest_positive: EventAmount | None
    largest_negative: EventAmount | None
    largest_sales_at_risk: EventAmount | None
    total_usd: None = None  # always null: events overlap, so no sum is given
    why_no_total: str
    impacts: list[CompanyImpact]


class EventExposure(Model):
    event: EventRef
    assessment: Assessment
    profit_effect_usd: float | None
    sales_at_risk_usd: float | None


class CompanyEventExposure(Model):
    company: CompanyRef
    events: list[EventExposure]
    may_overlap: list[list[str]]


class EventCompanyCell(Model):
    ticker: str
    direction: Word[Direction]
    positive_magnitude: int | None
    negative_magnitude: int | None
    confidence: Word[Confidence]
    coverage: Word[Coverage]
    profit_effect_usd: float | None
    sales_at_risk_usd: float | None


class SectorEventExposure(Model):
    event: EventRef
    companies: int
    companies_by_direction: dict[str, int]
    costs_usd: Range
    gains_usd: Range
    sales_at_risk_usd: Range
    most_affected: list[EventCompanyCell]


class MatrixCell(Model):
    event_id: str
    direction: Word[Direction]
    positive_magnitude: int | None
    negative_magnitude: int | None
    confidence: Word[Confidence]
    coverage: Word[Coverage]
    profit_effect_usd: float | None
    sales_at_risk_usd: float | None


class MatrixRow(Model):
    company: CompanyRef
    cells: list[MatrixCell]


class Matrix(Model):
    events: list[EventRef]
    rows: list[MatrixRow]


class MatrixAnswer(Answer):
    data: Matrix
    page: Page
    meta: Meta


# ---------------------------------------------------------------- companies


class Share(Model):
    name: str
    share: float | None
    as_of: str | None = None


class Accounts(Model):
    revenue_usd: float | None
    cost_of_sales_usd: float | None
    operating_income_usd: float | None
    net_income_usd: float | None
    as_of: str | None


class Debt(Model):
    total_usd: float | None
    due_within_1_year_usd: float | None
    interest_expense_usd: float | None
    as_of: str | None


class KnownExposure(Model):
    name: str
    evidence_class: int
    count: int | None
    share_known: float | None
    as_of: str | None


class Known(Model):
    shown_by_documents: int
    of: int
    estimated: int
    unknown: list[str]
    last_evidence: str | None
    exposures: list[KnownExposure]


class CompanyProfile(CompanyRef):
    sub_industry: str | None
    home: str | None
    industries: list[Share]
    segments: list[Share]
    us_share_of_sales: float | None
    us_share_range: list[float] | None
    sales_by_country: list[Share]
    accounts: Accounts | None
    debt: Debt | None
    events_with_figures: int
    missing: list[str]
    known: Known | None = None


class Dependency(Model):
    kind: str
    counterpart: str
    stated_by: str
    link: str
    confidence: Word[Confidence]
    current: bool
    share: float | None
    as_of: str | None
    evidence_ids: list[str]
    relation_id: str = ""
    evidence_class: int = 6
    known_from: str | None = None
    recorded_at: str | None = None
    not_named_since: str | None = None


class Relation(Dependency):
    subject: str


# ---------------------------------------------------------------- the graph


class Node(Model):
    id: str
    kind: Word[NodeKind]
    name: str
    usd: float | None


class Edge(Model):
    id: str
    source: str
    target: str
    relationship: Word[Relationship]
    measure: str
    direction: Word[Direction]
    usd: float | None
    magnitude_share: Score | None
    evidence_class: str
    confidence: Word[Confidence]
    evidence_ids: list[str]


class Condition(Model):
    mechanism: str
    claim: str
    finding: str
    check: str
    evidence: list[Evidence]


class NotShown(Model):
    kind: Word[NodeKind]
    count: int
    usd: float | None


class Graph(Model):
    event: EventRef
    unit: str
    nodes: list[Node]
    edges: list[Edge]
    not_shown: list[NotShown]
    conditions: list[Condition]


# ---------------------------------------------------------------- the scorecard


class ScoreSide(Model):
    magnitude: Magnitude
    pct_sales: float


class ScoreDriver(Model):
    """One event that reaches the company, in percent of a year's sales. `counted` is the part of
    the event that is in the figures already."""

    event_id: str
    title: str
    kind: str  # measure, news or chain
    direction: Word[Direction]
    positive_pct_sales: Range
    negative_pct_sales: Range
    counted: float
    path: list[str]
    why: str
    basis: str
    confidence: Word[Confidence]
    evidence_ids: list[str]


class ComingEvent(Model):
    """Not in the score, because it has not happened. Nobody says how likely it is."""

    event_id: str
    title: str
    kind: str  # measure or rule
    status: str
    score_if: int | None
    why: str


class PastScore(Model):
    """A score as it was on that day. Scores of two versions of the method are not comparable."""

    generated_at: str
    method_version: str
    score: int | None
    score_low: int | None
    score_high: int | None
    confidence: str | None
    event_ids: list[str]


class StoryStep(Model):
    at: str
    title: str
    publisher: str | None
    url: str | None
    part: str | None
    speaker: str | None
    event_id: str | None
    independent_sources: int


class Storyline(Model):
    """Events that belong together, such as one conflict, with what happened in it."""

    storyline_id: str
    title: str
    kind: str
    countries: list[str]
    first_seen: str
    latest_development: str
    independent_sources: int
    event_ids: list[str]
    developments: list[StoryStep]


class Step(Model):
    step: str
    at: str | None
    age_hours: float | None


class ReportFlow(Model):
    """Reports that arrived in the last day against the usual number, so that a silent loss shows."""

    what: str
    last_day: int
    usual: float
    low: bool


class SourceState(Model):
    name: str
    status: str
    last_success: str | None
    expected_every_hours: float | None
    newest_item: str | None


class DataFreshness(Model):
    status: str
    alarms: list[str]
    steps: list[Step]
    reports: list[ReportFlow]
    sources: list[SourceState]


class ScoreRow(CompanyRef):
    """`score`: 0 is heavy pressure, 50 neutral, 100 strong support. It is a size, never a
    probability. None is unknown, not neutral."""

    score: Magnitude | None
    score_low: int | None
    score_high: int | None
    change: int | None
    better_than_pct: int | None
    confidence: Word[Confidence]


class ScoreMethod(Model):
    version: str
    score: str
    combination: str
    news: str
    not_a_probability: str
    limits: list[str]
    documentation: str


class Timing(Model):
    """When an effect starts and how long it lasts. Not part of the score."""

    starts: str
    lasts: str
    known_from: str


class ScorePart(Model):
    through: str
    reach: str
    positive_pct_sales: float
    negative_pct_sales: float
    drivers: int
    part: float
    timing: Timing | None = None


class ScoreBasis(Model):
    event_documented: float
    size_from_own_figures: float


class Scorecard(ScoreRow):
    made_of: list[ScorePart] = []
    rests_on: ScoreBasis | None = None
    compared_with: str | None
    score_without_news: int | None
    positive: ScoreSide | None
    negative: ScoreSide | None
    part_from_figures: float | None
    drivers_total: int
    drivers: list[ScoreDriver]
    could_come_next: list[ComingEvent]
    method: ScoreMethod


class NetworkNode(Model):
    id: str
    kind: Word[NodeKind]
    name: str


class NetworkEdge(Model):
    source: str
    target: str
    direction: Word[Direction]
    positive_pct_sales: float
    negative_pct_sales: float
    event_ids: list[str]


class CompanyNetwork(Model):
    company: CompanyRef
    score: int | None
    nodes: list[NetworkNode]
    edges: list[NetworkEdge]


# ---------------------------------------------------------------- health


class Health(Answer):
    status: str
    release_stage: str
    data_version: str | None
    model_version: str | None
    parts: dict[str, Freshness]
    gaps: list[Gap]


class Live(Answer):
    status: str = "ok"


class Metrics(Answer):
    since: str
    requests: int
    by_status: dict[str, int]
    rate_limited: int
    auth_failures: int
    latency_ms_p50: float | None
    latency_ms_p95: float | None
    by_route: dict[str, int]
