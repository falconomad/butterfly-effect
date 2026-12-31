"""The integration contract: every request value and response shape of /api/v1.

These types are the API's own. They do not follow the internal files, so the engine can change
without breaking a reader. A field may be added in v1. Removing one, or changing what it means,
needs v2 (`contract.py` checks this against the published description).
"""

from __future__ import annotations

from enum import StrEnum
from typing import Annotated, TypeVar

from pydantic import BaseModel, ConfigDict, Field

T = TypeVar("T")


class Shape(BaseModel):
    model_config = ConfigDict(extra="forbid")


# ---------------------------------------------------------------- words with a fixed meaning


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


# ---------------------------------------------------------------- the envelope


class Freshness(Shape):
    state: FreshnessState = Field(description="`stale`: older than its limit. Do not act on it.")
    as_of: str | None = Field(description="Time of the data itself, not of this answer. UTC.")
    fresh_until: str | None = Field(description="Compare with your own clock as well.")
    max_age_hours: int


class Gap(Shape):
    part: str = Field(description="The part of the answer that is missing or cannot be used.")
    code: str = Field(description="missing, unreadable, invalid, stale, truncated or not_assessed")
    text: str


class Meta(Shape):
    api_version: str = "v1"
    release_stage: str = Field(description="`preview` until the engine passed its own validation.")
    generated_at: str | None = Field(description="When the engine made this data. UTC.")
    data_version: str = Field(description="Changes when any data changes. The same version always"
                                          " gives the same answer.")
    model_version: str | None = Field(description="The engine that made the data.")
    freshness: Freshness
    complete: bool = Field(description="False if `gaps` names something that is missing.")
    gaps: list[Gap] = []
    notice: str


class Page(Shape):
    total: int
    limit: int
    next_cursor: str | None = Field(description="Send it as `cursor` for the next page. Null: end.")


class One[T](Shape):
    data: T
    meta: Meta


class Many[T](Shape):
    data: list[T]
    page: Page
    meta: Meta


class ErrorBody(Shape):
    code: str = Field(description="Stable word for programs. See docs/api/errors.md.")
    message: str
    retryable: bool = Field(description="True if the same request can work later.")
    details: list[str] = []
    freshness: Freshness | None = None


class ErrorAnswer(Shape):
    error: ErrorBody
    request_id: str


# ---------------------------------------------------------------- evidence


class Evidence(Shape):
    evidence_id: str
    kind: str = Field(description="`source`: a document. `company_link`: a sentence in a filing.")
    url: str | None
    publisher: str | None
    title: str | None
    quote: str | None = None
    published_at: str | None = None
    retrieved_at: str | None = None
    official: bool | None = Field(None, description="Null: we do not know.")
    language: str | None = None


# ---------------------------------------------------------------- events

Score = Annotated[float, Field(ge=0, le=1)]


class Dimensions(Shape):
    """0 to 1, kept apart. None of them is a probability. Null: not worked out."""

    severity: Score | None = None
    novelty: Score | None = None
    escalation: Score | None = None
    credibility: Score | None = None
    uncertainty: Score | None = None
    economic_significance: Score | None = None


class EventSummary(Shape):
    event_id: str
    type: EventType = Field(description="`news`: a world event from reports. `assessed_measure`: a"
                                        " measure or shock with figures per company.")
    title: str
    category: str
    summary: str
    status: EventStatus
    evidence_class: str = Field(description="fact, reported, inference, hypothesis or scenario")
    verification: str = Field(description="official, corroborated, single_source or disputed")
    confidence: Confidence = Field(description="How sure we are that it happened as described.")
    countries: list[str]
    regions: list[Region]
    dimensions: Dimensions
    first_public: str | None
    latest_development: str | None
    assessment_id: str | None = Field(
        description="The assessed measure that holds the figures. Null: no figures yet. That does"
                    " not mean that there is no effect.")
    in_effect: bool | None = Field(description="Measures only: does it apply now?")


class MeasureStage(Shape):
    """How far a measure of a government has come, read from headlines by fixed wording."""

    stage: str = Field(description="proposed, announced, refused, passed, enacted, in_force, paused"
                                   " or ended. The first three mean that nothing is decided.")
    decided: bool = Field(description="False: nothing is decided yet, or it was refused.")
    headline: str = Field(description="The headline that shows it.")
    votes: int = Field(description="Headlines that state this stage.")
    votes_of: int = Field(description="Headlines that state any stage.")


class Reach(Shape):
    """How much business of the S&P 500 an event touches. Each event alone: do not add two events."""

    rank: int = Field(description="1 is the event with the largest gains and losses together.")
    companies: int
    gain_musd: float = Field(description="Millions of dollars a year, central figure.")
    loss_musd: float


class EventDetail(EventSummary):
    measure_stage: MeasureStage | None = Field(
        default=None, description="Only for news on trade, sanctions and rules. Null: no wording"
        " states a stage. About 7 in 10 were right in a test of 100 events. No score uses it.")
    reach: Reach | None = Field(default=None, description=(
        "Null: no rule leads from this event to a company. That is not a zero effect. News about a"
        " price or an interest rate counts through that price, so it has no reach of its own."))
    actors: list[str]
    organisations: list[str]
    named_companies: list[str] = Field(description="Named in the reports. Not the affected ones.")
    location: str | None
    independent_sources: int | None
    languages: list[str]
    related_event_ids: list[str]
    news_event_ids: list[str] = Field(description="News that belongs to this measure.")
    mechanisms: list[str]
    assumptions: list[str]
    uncertainties: list[str]
    evidence: list[Evidence]


class Development(Shape):
    at: str
    kind: str
    title: str
    evidence: list[Evidence]


# ---------------------------------------------------------------- impact


class Range(Shape):
    """Low, central and high case. The ends are assumptions, not an error margin."""

    low: float | None
    central: float | None
    high: float | None


Magnitude = Annotated[int, Field(ge=0, le=100, description=(
    "Size on a fixed scale: 25 x log10(1 + p / 0.01), where p is the central figure in percent of"
    " yearly sales. 50 is about 1%, 75 about 10%. Not a probability."))]


class Assessment(Shape):
    direction: Direction = Field(description="`mixed`: a gain and a loss, both above the floor.")
    positive_magnitude: Magnitude | None
    negative_magnitude: Magnitude | None = Field(
        description="The larger of costs and sales at risk. They are not added.")
    net_direction: NetDirection = Field(
        description="Of the profit effect. `uncertain`: the range from low to high crosses zero.")
    overall_magnitude: Magnitude | None = Field(description="The larger of both sides.")
    confidence: Confidence
    time_horizon: Horizon
    coverage: Coverage = Field(
        description="`below_floor`: a link, but under $0.5m and 0.005% of sales. `no_link_found`:"
                    " our data shows none, which does not prove zero. `not_assessed`: we lack data.")


class Figures(Shape):
    """One full year, before the company raises prices or changes suppliers."""

    profit_effect_usd: Range | None = Field(description="Net: gains minus costs. Minus is a loss.")
    profit_effect_pct_revenue: Range | None
    profit_effect_pct_operating_income: Range | None
    sales_at_risk_usd: Range | None = Field(description="Lost sales are not lost profit.")
    sales_at_risk_pct_revenue: Range | None


class Exposure(Shape):
    type: ExposureType
    relationship: Relationship
    mechanism: str
    direction: Direction
    magnitude: Magnitude | None
    usd: float | None = Field(description="Central figure. Positive is a gain.")
    pct_revenue: float | None
    evidence_ids: list[str]


class CompanyRef(Shape):
    ticker: str
    name: str
    sector: str


class EventRef(Shape):
    event_id: str
    title: str
    category: str
    status: EventStatus
    in_effect: bool | None


class CompanyImpact(Shape):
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
    assessment_version: str = Field(description="Changes only when the figures or inputs change.")


class SectorTotals(Shape):
    sector: str
    costs_usd: Range
    gains_usd: Range
    sales_at_risk_usd: Range


class EventImpact(Shape):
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


class Method(Shape):
    summary: str
    magnitude: str
    confidence: str
    time_horizon: str
    limits: list[str]
    documentation: str


class VersionChange(Shape):
    version: int
    assessed_at: str
    engine_commit: str | None
    profit_effect_usd: Range | None
    sales_at_risk_usd: Range | None
    change_central_usd: float | None = Field(description="Profit effect against the version before.")
    record_hash: str = Field(description="Hash of the entry in the tamper-evident record.")


class ImpactHistory(Shape):
    event_id: str
    ticker: str
    current_assessment_version: str
    versions: list[VersionChange]
    reading: str


class CompanyAggregate(Shape):
    company: CompanyRef
    events_assessed: int
    events_by_direction: dict[str, int]
    largest_positive: EventAmount | None
    largest_negative: EventAmount | None
    largest_sales_at_risk: EventAmount | None
    total_usd: None = Field(None, description="Always null: events overlap, so no sum is given.")
    why_no_total: str
    impacts: list[CompanyImpact]


class EventAmount(Shape):
    event_id: str
    title: str
    usd: float | None
    pct_revenue: float | None


class EventExposure(Shape):
    event: EventRef
    assessment: Assessment
    profit_effect_usd: float | None
    sales_at_risk_usd: float | None


class CompanyEventExposure(Shape):
    company: CompanyRef
    events: list[EventExposure]
    may_overlap: list[list[str]] = Field(
        description="Groups of events that use the same mechanism. They may count the same cost.")


class SectorEventExposure(Shape):
    event: EventRef
    companies: int
    companies_by_direction: dict[str, int]
    costs_usd: Range
    gains_usd: Range
    sales_at_risk_usd: Range
    most_affected: list[EventCompanyCell]


class EventCompanyCell(Shape):
    ticker: str
    direction: Direction
    positive_magnitude: int | None
    negative_magnitude: int | None
    confidence: Confidence
    coverage: Coverage
    profit_effect_usd: float | None
    sales_at_risk_usd: float | None


class MatrixCell(Shape):
    event_id: str
    direction: Direction
    positive_magnitude: int | None
    negative_magnitude: int | None
    confidence: Confidence
    coverage: Coverage
    profit_effect_usd: float | None
    sales_at_risk_usd: float | None


class MatrixRow(Shape):
    company: CompanyRef
    cells: list[MatrixCell]


class Matrix(Shape):
    events: list[EventRef]
    rows: list[MatrixRow]


class MatrixAnswer(Shape):
    data: Matrix
    page: Page
    meta: Meta


# ---------------------------------------------------------------- companies


class Share(Shape):
    name: str
    share: float | None
    as_of: str | None = None


class Accounts(Shape):
    revenue_usd: float | None
    cost_of_sales_usd: float | None
    operating_income_usd: float | None
    net_income_usd: float | None
    as_of: str | None


class Debt(Shape):
    total_usd: float | None
    due_within_1_year_usd: float | None
    interest_expense_usd: float | None
    as_of: str | None


class KnownExposure(Shape):
    name: str
    evidence_class: int = Field(ge=1, le=6, description=(
        "1 directly disclosed, 2 independently corroborated, 3 strongly supported indirect,"
        " 4 industry-level inference, 5 hypothesis, 6 unknown"))
    count: int | None = Field(description="Partners, places or goods that we can name.")
    share_known: float | None = Field(description="Part of the whole that has a figure, 0 to 1."
                                                  " Null: no part can be given.")
    as_of: str | None


class Known(Shape):
    """What we know about a company, and what not."""

    shown_by_documents: int = Field(description="Kinds of exposure with evidence of class 1 to 3.")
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
    missing: list[str] = Field(description="What we do not know about this company.")
    known: Known | None = None


class Dependency(Shape):
    """A fact about how the company depends on a place, a good or another company."""

    kind: str = Field(description="supplier, customer, contract_manufacturer, plant_in, sells_in,"
                                  " uses_commodity, makes_commodity")
    counterpart: str = Field(description="`country:TW`, `commodity:copper`, `company:NVDA`, or a"
                                         " plain name")
    stated_by: str = Field(description="`own`: found in its own report. `counterpart`: in the"
                                       " other company's report.")
    link: str = Field(description="confirmed_direct, confirmed_indirect, industry_level, inferred"
                                  " or unverified")
    confidence: Confidence
    current: bool = Field(description="False: the newest report does not name it again.")
    share: float | None
    as_of: str | None
    evidence_ids: list[str]
    relation_id: str = Field("", description="Stays the same when the evidence is renewed.")
    evidence_class: int = Field(6, ge=1, le=6, description="1 to 6, as in `KnownExposure`.")
    known_from: str | None = Field(None, description=(
        "Day on which the paper with the sentence was published. The relation itself is often older."))
    recorded_at: str | None = Field(None, description="When this engine first held the link.")
    not_named_since: str | None = Field(None, description=(
        "Period of the newest report that no longer names it. Null: it still does, or there is no"
        " newer report. Not named is not proof that it ended."))


class Relation(Dependency):
    """One line of the whole network: `subject` is the company whose paper states the relation."""

    subject: str


# ---------------------------------------------------------------- the graph


class Node(Shape):
    id: str
    kind: NodeKind
    name: str
    usd: float | None = Field(description="Central figure for one year. Null: no figure.")


class Edge(Shape):
    id: str
    source: str
    target: str
    relationship: Relationship
    measure: str
    direction: Direction
    usd: float | None
    magnitude_share: Score | None = Field(description="Of the largest edge in this graph.")
    evidence_class: str
    confidence: Confidence
    evidence_ids: list[str]


class Condition(Shape):
    mechanism: str
    claim: str
    finding: str
    check: str
    evidence: list[Evidence]


class NotShown(Shape):
    kind: NodeKind
    count: int
    usd: float | None


class Graph(Shape):
    event: EventRef
    unit: str
    nodes: list[Node]
    edges: list[Edge]
    not_shown: list[NotShown] = Field(
        description="Smaller parts left out of the paths. Ask with include=all_companies to add"
                    " every company as a node.")
    conditions: list[Condition]


# ---------------------------------------------------------------- the scorecard


class ScoreSide(Shape):
    magnitude: int = Field(ge=0, le=100, description="Size on the scale of `method.magnitude`.")
    pct_sales: float = Field(description="Sum in percent of a year's sales, central figure.")


class ScoreDriver(Shape):
    """One event that reaches the company, in percent of a year's sales."""

    event_id: str
    title: str
    kind: str = Field(description="`measure`: figures of the engine. `news`: a rough rule for a"
                                  " news event. `chain`: news that hits a customer or supplier.")
    direction: Direction
    positive_pct_sales: Range
    negative_pct_sales: Range
    counted: float = Field(description="Part of the event that counts. News of the same kind at the"
                                       " same place counts 1, then 0.5, then 0.25 and so on. The"
                                       " figures here are already reduced.")
    path: list[str] = Field(description="From the event to the company: country, commodity or other"
                                        " company in between.")
    why: str
    basis: str
    confidence: Confidence
    evidence_ids: list[str]


class Timing(Shape):
    """When an effect starts and how long it lasts. Not part of the score."""

    starts: str
    lasts: str
    known_from: str = Field(description="`measured` on past cases, `definition` of the measure, or `judgement`")


class ScorePart(Shape):
    """Everything that reaches the company in the same way."""

    through: str = Field(description="How it works, such as `import duty` or `input price`.")
    reach: str = Field(description="direct, or indirect: a customer or supplier is hit.")
    positive_pct_sales: float
    negative_pct_sales: float
    drivers: int
    part: float = Field(description="Of the sum of both sides, from 0 to 1.")
    timing: Timing | None = None


class ScoreBasis(Shape):
    """What the score rests on. Parts of the total from 0 to 1, never probabilities."""

    event_documented: float = Field(description="Events that official papers or market data show. The"
                                                " rest is known from the press only.")
    size_from_own_figures: float = Field(description="Sizes that use figures of the company's own"
                                                     " filings. The rest are averages and assumptions.")


class ComingEvent(Shape):
    """Something that is not in the score, because it has not happened."""

    event_id: str
    title: str
    kind: str = Field(description="`measure`: decided or proposed, not in force. `rule`: a possible"
                                  " next step by a general rule.")
    status: str
    score_if: int | None = Field(description="The score if this were in force today. Null: no"
                                             " figure. It says nothing about how likely it is.")
    why: str


class ScoreRow(CompanyRef):
    score: int | None = Field(ge=0, le=100, description=(
        "0 is heavy pressure from current events, 50 is neutral, 100 is strong support. A size,"
        " never a probability. Null: nothing is known."))
    score_low: int | None
    score_high: int | None
    change: int | None = Field(description="Against the day in `compared_with`.")
    better_than_pct: int | None = Field(description="Share of S&P 500 companies with a lower score.")
    confidence: Confidence


class Scorecard(ScoreRow):
    compared_with: str | None
    score_without_news: int | None = Field(description="Only measures with figures of the engine.")
    positive: ScoreSide | None = Field(description="Null when there is no score: unknown is not zero.")
    negative: ScoreSide | None
    part_from_figures: float | None = Field(
        description="How much of the total comes from figures of the engine. The rest is a rough"
                    " rule for news.")
    made_of: list[ScorePart] = Field(default=[], description="Largest first. The rows add up to"
                                                              " `positive` and `negative`.")
    rests_on: ScoreBasis | None = None
    drivers_total: int
    drivers: list[ScoreDriver] = Field(description="Largest first, at most 25.")
    could_come_next: list[ComingEvent]
    method: ScoreMethod


class ScoreMethod(Shape):
    version: str
    score: str
    combination: str
    news: str
    not_a_probability: str
    limits: list[str]
    documentation: str


class NetworkNode(Shape):
    id: str
    kind: NodeKind
    name: str


class NetworkEdge(Shape):
    source: str
    target: str
    direction: Direction
    positive_pct_sales: float
    negative_pct_sales: float
    event_ids: list[str]


class CompanyNetwork(Shape):
    company: CompanyRef
    score: int | None
    nodes: list[NetworkNode]
    edges: list[NetworkEdge] = Field(description="An edge that several events use carries their"
                                                 " sum.")


# ---------------------------------------------------------------- health


class PastScore(Shape):
    """A score as it was on that day. Scores of two versions of the method are not comparable."""

    generated_at: str
    method_version: str
    score: int | None
    score_low: int | None
    score_high: int | None
    confidence: str | None
    event_ids: list[str]


class StoryStep(Shape):
    at: str
    title: str
    publisher: str | None
    url: str | None
    part: str | None = Field(description="The side it shows: fighting, talks, politics and so on")
    speaker: str | None = Field(description="The country that speaks in the headline")
    event_id: str | None
    independent_sources: int


class Storyline(Shape):
    """Events that belong together, such as one conflict, with what happened in it."""

    storyline_id: str
    title: str
    kind: str = Field(description="How it was found, for example `dispute` or `topic`")
    countries: list[str]
    first_seen: str
    latest_development: str
    independent_sources: int
    event_ids: list[str]
    developments: list[StoryStep]


class Step(Shape):
    step: str = Field(description="newest_report, collected, events_built or scores_built")
    at: str | None
    age_hours: float | None


class ReportFlow(Shape):
    """Reports that arrived in the last day against the usual number, so that a silent loss shows."""

    what: str
    last_day: int
    usual: float
    low: bool


class SourceState(Shape):
    name: str
    status: str
    last_success: str | None
    expected_every_hours: float | None
    newest_item: str | None


class DataFreshness(Shape):
    status: str = Field(description="`ok` or `attention`")
    alarms: list[str]
    steps: list[Step]
    reports: list[ReportFlow]
    sources: list[SourceState]


class Health(Shape):
    status: str = Field(description="ok, degraded or unavailable")
    release_stage: str
    data_version: str | None
    model_version: str | None
    parts: dict[str, Freshness]
    gaps: list[Gap]


class Live(Shape):
    status: str = "ok"


class Metrics(Shape):
    since: str
    requests: int
    by_status: dict[str, int]
    rate_limited: int
    auth_failures: int
    latency_ms_p50: float | None
    latency_ms_p95: float | None
    by_route: dict[str, int]


for shape in (EventImpact, CompanyAggregate, SectorEventExposure, Scorecard):
    shape.model_rebuild()
