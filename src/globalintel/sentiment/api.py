"""The sentiment API: read-only, with its own addresses, keys and models. Apart from the engine's API.

    uv run python -m globalintel.sentiment keys --service NAME [--prices]
    uv run python -m globalintel.sentiment serve

It answers from HOME/sentiment.db and HOME/out/. Contract: openapi/sentiment-v1.json.
"""

from __future__ import annotations

import base64
import hashlib
import json
import sqlite3
import sys
import tempfile
from contextlib import closing
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Annotated, Any, ClassVar, Literal

from fastapi import Depends, FastAPI, Query, Request, Response
from fastapi import Path as InPath
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from fastapi.security import HTTPBearer
from pydantic import BaseModel, Field
from starlette.exceptions import HTTPException

from ..webapi.auth import Audit, Caller, Denied, Keys, Limiter
from . import ROOT, RULES, health
from .db import FILE, read_only
from .figures import COLUMNS

BASE = "/api/sentiment/v1"
VERSION = "1.0.0-preview.1"
CONTRACT = ROOT / "openapi" / "sentiment-v1.json"
READ, PRICES = "sentiment:read", "sentiment:prices"
UNKNOWN_CALLERS_PER_MINUTE = 60
ABOUT = """How news about S&P 500 companies is worded. Read-only.

- A score goes from -1 (all negative) to 1 (all positive). It describes wording. It is **not** a price
  forecast, not a chance and no advice to trade.
- `null` means that there was too little to read. It never means neutral.
- Look at `level`, `error` and `meta.problems` before you use a score. The model reads about two of three
  headlines right.
- This API shares nothing with `/api/v1`: no score there uses a figure from here.
"""

Label = Literal["negative", "neutral", "positive"]


class SentimentKeys(Keys):
    scopes: ClassVar = {READ: "Sentiment of news about companies", PRICES: "Share prices next to it, for the owner only"}


class Meta(BaseModel):
    made_at: str = Field(description="When the figures were made, UTC")
    news_until: str | None = Field(description="Newest news file that was read, UTC")
    old: bool = Field(description="The news is more than 30 hours old")
    model: str
    rules: str = Field(description="Version of the rules that say which company is meant")
    figures: str = Field(description="Version of the arithmetic")
    problems: list[str]


class Answer[T](BaseModel):
    data: T
    meta: Meta


class Page(BaseModel):
    limit: int
    next_cursor: str | None


class Pages[T](BaseModel):
    data: list[T]
    page: Page
    meta: Meta


class Count(BaseModel):
    positive: int
    neutral: int
    negative: int


class Market(BaseModel):
    score: float | None = Field(description="Mean of all companies with a score, each counted once")
    error: float | None
    companies: int = Field(description="Companies with a score")
    move_7: float | None
    move_30: float | None
    texts: int
    articles: int
    publishers: int
    distribution: Count


class Overview(BaseModel):
    day: str
    market: Market
    better: list[str] = Field(description="Clearest rises over 7 days, strongest first")
    worse: list[str]
    fast: list[str] = Field(description="Changes of more than twice their error")


class Company(BaseModel):
    ticker: str
    name: str
    sector: str
    score: float | None
    error: float | None
    level: Literal["too few", "low", "medium", "high"] = Field(description="How much was read, not how right it is")
    window: int | None = Field(description="Days that the score covers: 7, or 28 when 7 days had too few headlines")
    texts: int = Field(description="Different headlines in the window")
    texts_7: int
    publishers_7: int
    move_7: float | None
    move_30: float | None
    speed: float | None = Field(description="move_7 divided by its error")
    newest_article: str | None
    distribution: Count = Field(description="Of the window, or of 28 days without a score")


class CompanyDetail(Company):
    move_1: float | None
    move_90: float | None
    unsure_today: int = Field(description="Headlines that name it, but it is not clear that they are about it")
    left_out_7: dict[str, int] = Field(description="Headlines that name it and do not count, by reason")
    same_as: str | None = Field(description="Another share class of the same company. The news is the same")
    average_sureness: float | None
    sources: dict[str, int]
    languages: dict[str, int]


class Snapshot(BaseModel):
    day: str
    revision: int
    made_at: str
    model: str
    rules: str
    figures: str
    positive: int
    negative: int
    neutral: int
    texts: int
    articles: int
    unsure: int
    average: float | None
    weighted: float | None
    week_texts: int
    week_publishers: int
    score: float | None
    score_error: float | None
    window: int | None
    window_texts: int
    move_1: float | None
    move_7: float | None
    move_30: float | None
    move_90: float | None
    speed: float | None
    publishers: int
    coverage: float


class Reading(BaseModel):
    article_id: int
    url: str
    ticker: str
    company_id: str
    title: str
    part: str | None = Field(description="The words that count for this company")
    language: str
    source: str
    published_at: str
    same_text_as: int = Field(description="Articles with the same number have the same text")
    backfilled: bool
    use: str = Field(description="about, unsure, or why it does not count")
    firm_sureness: float
    why: str
    label: Label | None
    positive: float | None
    negative: float | None
    neutral: float | None
    model: str | None
    rules: str
    read_at: str | None


class PriceLine(BaseModel):
    until: str
    dates: list[str]
    prices: list[float | None]
    change_30: float
    against_middle: float = Field(description="change_30 less that of the middle company")
    apart: str | None = Field(description="Wording and price went different ways. An observation, not a signal")


class Health(BaseModel):
    state: Literal["good", "problems", "no data"]
    problems: list[str]
    news_until: str | None
    model: str | None


class ErrorBody(BaseModel):
    code: str
    message: str
    details: list[str] = []


class ErrorAnswer(BaseModel):
    error: ErrorBody


class Problem(Exception):
    def __init__(self, status: int, code: str, text: str, details: list[str] | None = None, wait: float | None = None) -> None:
        super().__init__(text)
        self.status, self.code, self.details, self.wait = status, code, details or [], wait


class Store:
    """The files of the last run. Read again when they change."""

    def __init__(self, home: Path) -> None:
        self.home, self._held = home, {}

    def file(self, name: str) -> Any:
        path = self.home / name
        try:
            mark = path.stat()
            key = (mark.st_mtime_ns, mark.st_size, mark.st_ino)
            if name not in self._held or self._held[name][0] != key:
                self._held[name] = key, json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            raise Problem(503, "no_data", "There are no figures yet.") from None
        return self._held[name][1]

    def overview(self) -> dict:
        return self.file("out/overview.json")

    def problems(self) -> dict:
        try:
            return self.file("health.json")
        except Problem:
            return {"state": "no data", "problems": ["There is no health file."], "news_until": None, "model": None}

    def meta(self) -> Meta:
        o = self.overview()
        until = o["news_until"] and datetime.fromisoformat(o["news_until"]).replace(tzinfo=UTC)
        return Meta(made_at=o["at"], news_until=until and until.isoformat(), old=not until or datetime.now(UTC) - until > health.OLD,
                    model=o["model"], rules=o["rules"], figures=o["figures"], problems=self.problems()["problems"])

    def rows(self) -> list[Company]:
        return [Company(ticker=r[0], name=r[1], sector=r[2], score=r[4], error=r[5], level=r[6], texts_7=r[7], publishers_7=r[8],
                        move_7=r[9], move_30=r[10], speed=r[11], newest_article=r[12], distribution=_count(r[13]), window=r[14], texts=r[15])
                for r in self.overview()["companies"]]

    def company(self, ticker: str) -> tuple[Company, dict]:
        ticker = ticker.upper()
        for row, raw in zip(self.rows(), self.overview()["companies"], strict=True):
            if row.ticker == ticker:
                return row, self.file(f"out/companies/{raw[3]}.json")[ticker]
        raise Problem(404, "unknown_company", "This ticker is not in the list of companies.")

    def db(self) -> sqlite3.Connection:
        if not (self.home / FILE).exists():
            raise Problem(503, "no_data", "There is no database yet.")
        return read_only(self.home)


def _count(labels: list[int]) -> Count:
    return Count(positive=labels[0], neutral=labels[1], negative=labels[2])


def _pack(*parts: object) -> str:
    return base64.urlsafe_b64encode(json.dumps(parts).encode()).decode()


def _unpack(cursor: str, kinds: tuple[type, ...]) -> list:
    try:
        parts = json.loads(base64.urlsafe_b64decode(cursor.encode()))
        if isinstance(parts, list) and [type(p) for p in parts] == list(kinds):
            return parts
    except ValueError:
        pass
    raise Problem(400, "invalid_cursor", "This cursor is not valid.")


Ticker = Annotated[str, InPath(pattern=r"^[A-Za-z][A-Za-z0-9.-]{0,9}$", examples=["AAPL"])]
Limit = Annotated[int, Query(ge=1, le=200)]
Cursor = Annotated[str | None, Query(max_length=300, description="`page.next_cursor` of the page before. Keep all filters.")]
bearer = HTTPBearer(auto_error=False, scheme_name="ApiKey", description="`Authorization: Bearer KEY`")
ERRORS: dict[int | str, dict] = {n: {"model": ErrorAnswer, "description": text} for n, text in {
    400: "The request is not valid", 401: "No valid key", 403: "The key may not read this", 404: "Not found",
    429: "Too many requests", 500: "The request failed on our side", 503: "There are no figures yet"}.items()}


def create_app(home: Path, keys: Keys, audit: Audit | None = None, limiter: Limiter | None = None) -> FastAPI:
    store, limiter, audit = Store(home), limiter or Limiter(), audit or Audit(None)
    app = FastAPI(title="Kaibo Intel sentiment API", version=VERSION, description=ABOUT, docs_url="/docs", redoc_url=None,
                  openapi_url=f"{BASE}/openapi.json")

    def refuse(status: int, code: str, text: str, details: list[str] | None = None, headers: dict | None = None) -> JSONResponse:
        return JSONResponse(ErrorAnswer(error=ErrorBody(code=code, message=text, details=(details or [])[:10])).model_dump(), status, headers)

    @app.middleware("http")
    async def frame(request: Request, call_next):
        request.state.caller = None
        try:
            response = await call_next(request)
        except Exception as exc:  # noqa: BLE001 - one bad request must not end the server
            audit.write(kind="failure", api="sentiment", error=type(exc).__name__)
            response = refuse(500, "internal_error", "This request failed on our side.")
        if response.status_code == 200:
            body = b"".join([part async for part in response.body_iterator])
            tag = f'"{hashlib.sha256(body).hexdigest()[:32]}"'
            headers = {k: v for k, v in response.headers.items() if k != "content-length"} | {
                "ETag": tag, "Cache-Control": "private, max-age=60", "Vary": "Authorization"}
            same = tag in [t.strip().removeprefix("W/") for t in request.headers.get("if-none-match", "").split(",")]
            response = Response(None if same else body, 304 if same else 200, headers)
        response.headers["X-Content-Type-Options"] = "nosniff"
        caller: Caller | None = request.state.caller
        audit.write(kind="request", api="sentiment", service=caller.service if caller else None, method=request.method,
                    route=getattr(request.scope.get("route"), "path", "unknown"), status=response.status_code)
        return response

    @app.exception_handler(Problem)
    async def problem(_: Request, no: Problem):
        headers = {"WWW-Authenticate": "Bearer"} if no.status == 401 else (
            {"Retry-After": str(int(no.wait or 0) + 1)} if no.status == 429 else None)
        return refuse(no.status, no.code, str(no), no.details, headers)

    @app.exception_handler(RequestValidationError)
    async def wrong(_: Request, exc: RequestValidationError):
        return refuse(400, "invalid_request", "A value in the request is not valid.", [f"{e['loc'][-1]}: {e['msg']}" for e in exc.errors()])

    @app.exception_handler(HTTPException)
    async def framework(_: Request, exc: HTTPException):
        code, text = {404: ("not_found", "There is nothing at this address."), 405: ("read_only", "This API can only be read.")}.get(
            exc.status_code, ("invalid_request", "The request is not valid."))
        return refuse(exc.status_code, code, text, headers=exc.headers)

    def may(scope: str):
        def check(request: Request, _token: Annotated[object, Depends(bearer)]) -> None:
            kind, _, value = request.headers.get("authorization", "").partition(" ")
            try:
                caller = keys.check(value.strip() if kind.lower() == "bearer" else None)
            except Denied as no:
                good, _, wait = limiter.take(f"ip:{request.client.host if request.client else 'unknown'}", UNKNOWN_CALLERS_PER_MINUTE)
                raise (Problem(401, no.code, str(no)) if good else
                       Problem(429, "rate_limited", "Too many failed requests.", wait=wait)) from None
            request.state.caller = caller
            good, _, wait = limiter.take(caller.key_id, caller.per_minute)
            if not good:
                raise Problem(429, "rate_limited", "Too many requests with this key.", wait=wait)
            if scope not in caller.scopes:
                raise Problem(403, "missing_permission", f"This key lacks {scope}.")
        return check

    def known(*names: str):
        def check(request: Request) -> None:
            if extra := set(request.query_params) - set(names):
                raise Problem(400, "invalid_request", "A parameter is not known here.", [f"{x[:40]}: unknown" for x in sorted(extra)])
        return check

    def get(path: str, *names: str, scope: str = READ, tag: str = "Sentiment"):
        return app.get(BASE + path, responses=ERRORS, tags=[tag], dependencies=[Depends(may(scope)), Depends(known(*names))])

    @app.get(BASE + "/health", tags=["Health"])
    def get_health() -> Health:
        """Is it working? No key is needed."""
        return Health(**{k: store.problems()[k] for k in Health.model_fields})

    @get("/overview")
    def get_overview() -> Answer[Overview]:
        """All companies together, and the clearest changes."""
        o = store.overview()
        market = Market(**{k: o["market"][k] for k in Market.model_fields if k != "distribution"}, distribution=_count(o["market"]["labels"]))
        return Answer(data=Overview(day=o["day"], market=market, **{k: o["movers"][k] for k in ("better", "worse", "fast")}), meta=store.meta())

    @get("/companies", "sector", "level", "direction", "sort", "limit", "cursor")
    def list_companies(
        sector: Annotated[str | None, Query(max_length=60)] = None, level: Literal["too few", "low", "medium", "high"] | None = None,
        direction: Annotated[Literal["better", "worse"] | None, Query(description="Over 7 days, by more than the error")] = None,
        sort: Literal["ticker", "score", "-score", "move_7", "-move_7", "-texts_7"] = "ticker", limit: Limit = 50, cursor: Cursor = None,
    ) -> Pages[Company]:
        """Every company in the S&P 500. One without a score is in the list too, with null."""
        def passes(c: Company) -> bool:
            way = 0 if c.speed is None or abs(c.speed) < 1 else 1 if c.speed > 0 else -1
            return ((sector is None or c.sector.lower() == sector.lower()) and (level is None or c.level == level)
                    and (direction is None or way == (1 if direction == "better" else -1)))

        found, field = [c for c in store.rows() if passes(c)], sort.removeprefix("-")
        if field != "ticker":     # companies without a figure come last, whichever way it is sorted
            sign = -1 if sort[0] == "-" else 1
            found.sort(key=lambda c: ((v := getattr(c, field)) is None, sign * (v or 0), c.ticker))
        made = store.overview()["at"]
        start = 0
        if cursor:
            start, was, about = _unpack(cursor, (int, str, str))
            if start < 0 or about != f"{sector}{level}{direction}{sort}":
                raise Problem(400, "invalid_cursor", "This cursor belongs to other filters.")
            if was != made:
                raise Problem(400, "data_changed", "The data changed. Start again without a cursor.")
        end = start + limit
        return Pages(data=found[start:end], page=Page(limit=limit, next_cursor=_pack(
            end, made, f"{sector}{level}{direction}{sort}") if end < len(found) else None), meta=store.meta())

    @get("/companies/{ticker}")
    def get_company(ticker: Ticker) -> Answer[CompanyDetail]:
        """One company today."""
        row, more = store.company(ticker)
        return Answer(data=CompanyDetail(**row.model_dump(), move_1=more["move_1"], move_90=more["move_90"], unsure_today=more["unsure"],
                                         left_out_7=more["left_out"], same_as=more["same_as"], average_sureness=more["sure"],
                                         sources=dict(more["sites"]), languages=dict(more["languages"])), meta=store.meta())

    @get("/companies/{ticker}/history", "since", "until", "revisions")
    def get_history(ticker: Ticker, since: date | None = None, until: date | None = None,
                    revisions: Annotated[bool, Query(description="Also older counts of the same day")] = False) -> Answer[list[Snapshot]]:
        """The stored snapshot of each finished day, oldest first. A day on which nothing was read is missing."""
        row, more = store.company(ticker)
        o, end = store.overview(), until or datetime.now(UTC).date()
        start = since or end - timedelta(days=90)
        if (end - start).days > 1100:
            raise Problem(400, "invalid_request", "At most 1100 days at once.")
        with closing(store.db()) as db:
            found = db.execute(f"SELECT day, revision, made_at, model, rules, figures, {', '.join(COLUMNS)} FROM snapshot"
                               " WHERE ticker=? AND day BETWEEN ? AND ? AND model=? AND rules=? AND figures=? ORDER BY day, revision",
                               (more["same_as"] or row.ticker, str(start), str(end), o["model"], o["rules"], o["figures"])).fetchall()
        held = {(r["day"], r["revision"] if revisions else 0): Snapshot(**dict(r)) for r in found}
        return Answer(data=list(held.values()), meta=store.meta())

    @get("/articles", "ticker", "language", "label", "source", "since", "until", "min_sureness", "use", "limit", "cursor")
    def list_articles(
        ticker: Annotated[str | None, Query(pattern=r"^[A-Za-z][A-Za-z0-9.-]{0,9}$")] = None,
        language: Annotated[str | None, Query(pattern="^[a-z]{2}$")] = None, label: Label | None = None,
        source: Annotated[str | None, Query(max_length=100, description="Site, such as reuters.com")] = None,
        since: date | None = None, until: date | None = None,
        min_sureness: Annotated[float | None, Query(ge=0, le=1, description="Of the tone. A high value is not a promise")] = None,
        use: Annotated[Literal["about", "unsure", "any"], Query(description="any: also headlines that do not count")] = "about",
        limit: Limit = 50, cursor: Cursor = None,
    ) -> Pages[Reading]:
        """Articles and how each was read for a company, newest day first. One that is about two companies comes twice."""
        model = store.overview()["model"]
        where, given = ["m.rules = ?"], [model, RULES]
        for text, value in (("m.ticker = ?", ticker and store.company(ticker)[1]["same_as"] or (ticker and ticker.upper())),
                            ("a.language = ?", language), ("t.label = ?", label), ("a.day >= ?", since and str(since)),
                            ("a.day <= ?", until and str(until)), ("max(t.positive, t.negative, t.neutral) >= ?", min_sureness),
                            ("m.use = ?", None if use == "any" else use)):
            if value is not None:
                where.append(text)
                given.append(value)
        if source:
            site = source.lower().removeprefix("www.")
            where.append("(a.domain = ? OR substr(a.domain, -length(?)) = ?)")
            given += [site, f".{site}", f".{site}"]
        if cursor:
            where.append("(a.day, a.id, m.ticker) < (?, ?, ?)")
            given += _unpack(cursor, (str, int, str))
        with closing(store.db()) as db:
            found = db.execute(f"""SELECT a.id AS article_id, a.url, m.ticker, m.company_id, a.title,
                nullif(m.said, a.title) AS part, a.language, a.domain AS source, a.published_at, a.text_id AS same_text_as,
                a.backfilled, m.use, m.sure AS firm_sureness, m.why, t.label, t.positive, t.negative, t.neutral, t.model, m.rules,
                t.read_at, a.day FROM article a {'' if ticker else 'CROSS'} JOIN mention m ON m.article_id = a.id
                LEFT JOIN tone t ON t.said_key = m.said_key AND t.model = ? WHERE {' AND '.join(where)}
                ORDER BY a.day DESC, a.id DESC, m.ticker DESC LIMIT ?""", (*given, limit + 1)).fetchall()
        rows = found[:limit]
        after = _pack(rows[-1]["day"], rows[-1]["article_id"], rows[-1]["ticker"]) if len(found) > limit else None
        return Pages(data=[Reading(**dict(r)) for r in rows], page=Page(limit=limit, next_cursor=after), meta=store.meta())

    @get("/companies/{ticker}/prices", scope=PRICES, tag="Owner only")
    def get_prices(ticker: Ticker) -> Answer[PriceLine]:
        """Share prices next to the wording. They may not be shown to others (docs/prices.md)."""
        row, _ = store.company(ticker)
        try:
            body = store.file("private/prices.json")
        except Problem:
            raise Problem(404, "no_prices", "No price table was given to the last run.") from None
        if row.ticker not in body["companies"]:
            raise Problem(404, "no_prices", "There is no price for this company.")
        found = body["companies"][row.ticker]
        return Answer(data=PriceLine(until=body["until"], dates=body["dates"], prices=found["line"],
                                     **{k: found[k] for k in ("change_30", "against_middle", "apart")}), meta=store.meta())

    return app


def described() -> str:
    with tempfile.TemporaryDirectory() as folder:
        spec = create_app(Path(folder), SentimentKeys(Path(folder) / "keys.db", "development")).openapi()
    return json.dumps(spec, ensure_ascii=False, indent=1, sort_keys=True) + "\n"


def command(args: Any) -> int:
    if args.command == "openapi":
        if args.write:
            CONTRACT.write_text(described(), encoding="utf-8")
            return 0
        same = CONTRACT.exists() and CONTRACT.read_text(encoding="utf-8") == described()
        print("The contract is up to date." if same else "The contract file is old. Run it again with --write.")
        return 0 if same else 1
    keys = SentimentKeys(args.state / "keys.db", args.environment)
    if args.command == "keys":
        number, key = keys.create(args.service, [READ, PRICES] if args.prices else [READ], days=args.days)
        print(f"id  {number}\nkey {key}\nKeep the key in a secret store. It is not shown again.")
        return 0
    from ..webapi.__main__ import local
    if not local(args.host):
        print("Refused: this server is for this machine only. Put a proxy with TLS in front of it.", file=sys.stderr)
        return 2
    import uvicorn
    uvicorn.run(create_app(args.home, keys), host=args.host, port=args.port, workers=1, access_log=False, server_header=False,
                limit_concurrency=100, timeout_graceful_shutdown=10)
    return 0


__all__ = ["BASE", "CONTRACT", "SentimentKeys", "command", "create_app", "described"]
