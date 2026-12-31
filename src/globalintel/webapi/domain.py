"""Turns the engine's files into the answers of the contract. No HTTP in here.

A `Snapshot` is one loaded state of DATA. It never changes, so one answer never mixes two runs.
`Store` loads a new one when a file changed. If the new state cannot be read, the part is named as a
gap; other parts keep working.
"""

from __future__ import annotations

import hashlib
import itertools
import json
import math
import threading
from collections import Counter, defaultdict
from collections.abc import Callable, Iterable
from datetime import UTC, datetime, timedelta
from functools import cached_property
from pathlib import Path

from .. import archive, known, schema
from ..health import MAX_AGE_HOURS, made_at, moment, stamp, utcnow
from ..stage import OPEN
from . import models as m

RELEASE_STAGE = "preview"
NOTICE = ("Research information. It is not a forecast of prices, not a probability and not an"
          " instruction to trade.")
FLOOR_USD, FLOOR_PCT = 500_000.0, 0.005  # below both, an effect is called neutral
# News-based parts are only as fresh as the last collection that worked.
FROM_NEWS = {"events", "channels", "scorecards"}
PARTS = ("events", "impacts", "channels", "companies", "links", "health", "scorecards")
LOOSE = {"storylines": 36, "freshness": 36}     # parts without a schema of their own, and their hours
STATUS = {"in force": "in_force", "signed, not in force yet": "signed",
          "passed, not signed": "passed", "becomes law without signature": "passed",
          "proposed": "proposed", "suspended": "suspended",
          "withdrawn": "withdrawn", "ended": "ended"}
CATEGORY = {"import_duty": "tariff", "export_limit": "export_control",
            "foreign_sales_limit": "export_control", "supply_loss": "resource_disruption",
            "input_price": "resource_disruption", "freight": "shipping",
            "interest_rate": "central_bank", "currency": "central_bank",
            "demand": "economic_policy"}
MECHANISM = {"import_duty": "Import duties make goods dearer",
             "export_limit": "Export limits cut sales abroad",
             "foreign_sales_limit": "Another country cuts sales of US companies",
             "supply_loss": "Lost supply stops production",
             "input_price": "A dearer raw material raises costs",
             "freight": "Dearer transport raises costs",
             "interest_rate": "Interest rates change the cost of debt",
             "currency": "The dollar changes the value of sales abroad",
             "demand": "A buyer orders more or less"}
# Which mechanism a line of the graph belongs to, when an event has more than one.
MEASURE = {"duty": "import_duty", "extra freight": "freight", "missing imports": "supply_loss",
           "output at risk": "supply_loss", "orders": "demand", "interest": "interest_rate"}
KIND = {"event": "event", "country": "country", "goods": "commodity", "industry": "industry",
        "commodity": "commodity", "mechanism": "mechanism", "company": "company", "buyers": "buyer", "further": "possible_consequence",
        "channel": "mechanism"}
CLASS_CONFIDENCE = {"fact": "high", "reported": "medium", "inference": "low",
                    "hypothesis": "low", "scenario": "low"}
VERIFICATION = {"official": "high", "corroborated": "medium", "single_source": "low",
                "disputed": "low"}
_REGIONS = {
    "africa": "BJ BW BF BI CM CF TD CG CD CI DJ DZ AO ER ET GA GM GH GN KE LR LY MG MW ML MR MA MZ"
              " NA NE NG RW SN SL SO ZA SS SD TZ TG TN UG ZM ZW EH GW SZ LS MU CV SC KM ST",
    "asia": "AF BD BN KH CN IN ID JP KZ KP KR KG LA MY MN MM NP PK PH SG LK TW TJ TH TM UZ VN HK"
            " BT MV TL MO",
    "europe": "AL AT BY BE BA BG HR CY CZ DK EE FI FR DE GR HU IS IE IT LV LT LU MD ME MK NL NO PL"
              " PT RO RU RS SK SI ES SE CH UA GB XK VA MT EU AM AZ GE LI MC AD SM",
    "middle_east": "BH EG IR IQ IL JO KW LB OM PS QA SA SY TR AE YE",
    "north_america": "CA US MX GL",
    "latin_america": "AR BO BR CL CO CR CU DO EC SV GT GY HT HN JM NI PA PY PE TT UY VE BB BS SR"
                     " BZ PR",
    "oceania": "AU NZ PG FJ SB VU WS TO",
}
REGION = {c: r for r, codes in _REGIONS.items() for c in codes.split()}
METHOD = m.Method(
    summary="Government input-output and trade tables turn an event into yearly dollars for each"
            " industry. Company accounts and filings scale that to each company.",
    magnitude="25 x log10(1 + p / 0.01), at most 100, where p is the central figure in percent of"
              " yearly sales. 0.1% is about 26, 1% about 50, 10% about 75. It ranks sizes. It is"
              " not a probability.",
    confidence="medium: a sentence or figure in the company's own filing is used, and no key input"
               " is unknown. low: an industry average, or a key input is assumed. insufficient: no"
               " link found, or data missing. high is not used until outcomes have been checked.",
    time_horizon="medium_term: every figure is one full year of the event with today's accounts.",
    limits=["Before the company raises prices, changes suppliers or gets refunds.",
            "Industry tables are from 2017, trade from 2024.",
            "We have not shown that these figures predict margins or share prices."],
    documentation="docs/impact.md")
WHY_NO_TOTAL = ("This list can hold events that are not in force or that count the same goods. The"
                " scorecard of the company combines only what is in force.")
SCORE_METHOD = m.ScoreMethod(
    version="2", score="50 + (positive magnitude - negative magnitude) / 2",
    combination="Every event is put into percent of a year's sales. Measures in force are added:"
                " their goods lists leave each other out. A gain and a cost from the same event are"
                " netted first; /companies/TICKER/impact shows them apart. Lost sales count with the"
                " gross margin. News that is already in a measure is not counted again.",
    news="Share of the business that the event reaches x severity x credibility x freshness x 2%, a"
         " tenth of that for local events. The 2% is our judgement, not a measured value.",
    not_a_probability="The score is a size. It does not say how likely anything is, and it says"
                      " nothing about the share price.",
    limits=["News is read by word rules from headlines. They miss events and can misread one.",
            "All headlines of a story vote, so a new wording alone does not change a score.",
            "We have not shown that the score predicts profits or share prices.",
            "Costs are before a company raises prices or changes suppliers.", *METHOD.limits[1:2]],
    documentation="docs/scorecard.md")
REMEDIES = ["Not counted: price rises, new suppliers, refunds and exemptions the company may use."]


class Problem(Exception):
    """An answer that is an error. The HTTP layer gives it its shape."""

    def __init__(self, status: int, code: str, text: str, *, retryable: bool = False,
                 details: Iterable[str] = (), freshness: m.Freshness | None = None) -> None:
        super().__init__(text)
        self.status, self.code, self.retryable = status, code, retryable
        self.details, self.freshness = list(details), freshness


def digest(value: object, length: int = 16) -> str:
    raw = value if isinstance(value, bytes) else json.dumps(
        value, sort_keys=True, ensure_ascii=False).encode()
    return hashlib.sha256(raw).hexdigest()[:length]


def usd(values: object) -> m.Range | None:
    """Millions to dollars. 0 or nothing where the engine has no figure."""
    if not isinstance(values, list):
        return None
    low, central, high = (None if v is None else round(v * 1e6, 2) for v in values)
    return m.Range(low=low, central=central, high=high)


def three(values: object) -> m.Range | None:
    return m.Range(low=values[0], central=values[1], high=values[2]) if isinstance(
        values, list) else None


def add(ranges: Iterable[list]) -> m.Range:
    total = [0.0, 0.0, 0.0]
    for values in ranges:
        total = [a + (b or 0) for a, b in zip(total, values, strict=True)]
    return usd(total)


def size(pct: float | None) -> int | None:
    """The documented scale from 0 to 100."""
    if pct is None or not math.isfinite(pct):
        return None
    return min(100, round(25 * math.log10(1 + abs(pct) / 0.01)))


def counts(value_usd: float | None, pct: float | None) -> bool:
    """Whether an effect is above the floor."""
    return abs(value_usd or 0) >= FLOOR_USD or abs(pct or 0) >= FLOOR_PCT


def when(value: object) -> str | None:
    at = moment(value)
    return stamp(at) if at else None


class Snapshot:
    def __init__(self, data: Path, read: dict[str, bytes], now: Callable[[], datetime]) -> None:
        self.data_dir, self.now = data, now
        self.version = digest("".join(f"{k}:{digest(v, 64)}" for k, v in sorted(read.items()))
                              .encode(), 20)
        self.gaps: dict[str, m.Gap] = {}
        self.files: dict[str, dict] = {}
        for name in PARTS:
            self._load(name, read.get(f"site/{name}.json"))
        for name in LOOSE:
            if isinstance(body := self._parse(read.get(f"site/{name}.json")), dict):
                self.files[name] = body
        self.numbers: dict[str, dict] = {}
        for listed in self.files.get("impacts", {}).get("impacts", []):
            name = listed["impact_id"]
            body = self._parse(read.get(f"site/impacts/{name}.json"), "impact")
            if isinstance(body, dict):
                self.numbers[name] = body
            else:
                self.gaps[f"impacts/{name}"] = m.Gap(part=f"impacts/{name}", code=body, text=(
                    f"The figures of {name} cannot be used."))
        self.shocks = {}
        for name, raw in read.items():
            if name.startswith("shocks/"):
                body = self._parse(raw)
                if isinstance(body, dict):
                    self.shocks[body.get("id", Path(name).stem)] = body
                else:
                    part = f"shocks/{Path(name).stem}"
                    self.gaps[part] = m.Gap(part=part, code=body, text=(
                        f"The input file of {Path(name).stem} cannot be used."))
        self.ledger, bad = [], 0
        for line in read.get("ledger.jsonl", b"").splitlines():
            entry = self._parse(line)
            if isinstance(entry, dict) and "kind" in entry and "body" in entry:
                self.ledger.append(entry)
            elif line.strip():
                bad += 1
        if bad:
            self.gaps["ledger"] = m.Gap(part="ledger", code="unreadable", text=(
                f"{bad} lines of the record cannot be read. The history is not complete."))

    @staticmethod
    def _parse(raw: bytes | None, name: str | None = None) -> dict | str:
        """The content, or the word for what is wrong with it."""
        if raw is None:
            return "missing"
        try:
            body = json.loads(raw)
        except ValueError:
            return "unreadable"
        if not isinstance(body, dict) or (name and schema.errors(body, name, most=1)):
            return "invalid"
        return body

    def _load(self, name: str, raw: bytes | None) -> None:
        body = self._parse(raw, name)
        if isinstance(body, dict):
            self.files[name] = body
        else:
            self.gaps[name] = m.Gap(part=name, code=body, text={
                "missing": f"The part {name} has not been made yet.",
                "unreadable": f"The part {name} is damaged.",
                "invalid": f"The part {name} does not have the agreed form."}[body])

    # ------------------------------------------------------------ freshness

    def need(self, *names: str) -> None:
        for name in names:
            if name not in self.files:
                gap = self.gaps.get(name) or m.Gap(part=name, code="missing", text=(
                    f"The part {name} has not been made yet."))
                raise Problem(503, "part_unavailable", gap.text, retryable=True,
                              details=[f"{name}: {gap.code}"])

    def freshness(self, name: str) -> m.Freshness:
        limit = MAX_AGE_HOURS.get(name) or LOOSE[name]
        made = made_at(self.files.get(name) or {})
        if made and name in FROM_NEWS:
            # A file made today from last week's news is old.
            collected = moment(self.files.get("health", {}).get("collected_at"))
            made = min(made, collected) if collected else None
        if not made or made > self.now() + timedelta(minutes=5):
            return m.Freshness(state="unknown", as_of=stamp(made) if made else None,
                               fresh_until=None, max_age_hours=limit)
        until = made + timedelta(hours=limit)
        return m.Freshness(state="stale" if self.now() > until else "fresh", as_of=stamp(made),
                           fresh_until=stamp(until), max_age_hours=limit)

    def meta(self, *names: str, gaps: Iterable[m.Gap] = ()) -> m.Meta:
        """The envelope for an answer made from these parts. Its age is that of the oldest."""
        order = {"fresh": 0, "unknown": 1, "stale": 2}
        parts = [self.freshness(n) for n in names if n in self.files]
        if not parts:
            self.need(*names)
        worst = max(parts, key=lambda f: (order[f.state], -(moment(f.as_of) or datetime.max.replace(
            tzinfo=UTC)).timestamp()))
        missing = [self.gaps[n] for n in names if n in self.gaps] + list(gaps)
        if "impacts" in names:  # an event whose figures are damaged is missing from every list
            missing += [g for n, g in self.gaps.items() if n.startswith("impacts/")]
        made = [at for n in names if n in self.files and (at := made_at(self.files[n]))]
        return m.Meta(release_stage=RELEASE_STAGE, generated_at=stamp(max(made)) if made else None,
                      data_version=self.version, model_version=self.model_version,
                      freshness=worst, complete=not missing, gaps=missing, notice=NOTICE)

    @cached_property
    def model_version(self) -> str | None:
        for name in ("impacts", "health"):
            if found := self.files.get(name, {}).get("model_version"):
                return found
        return None

    # ------------------------------------------------------------ evidence

    @cached_property
    def evidence(self) -> dict[str, m.Evidence]:
        """Every source and quoted sentence, by id."""
        found = {}
        for event in self.files.get("events", {}).get("events", []):
            for source in [*event.get("sources", []),
                           *(s for h in event.get("history", []) for s in h.get("sources", []))]:
                item = self.source(source)
                found[item.evidence_id] = item
        for name in self.numbers:
            found |= {e.evidence_id: e for e in self.assessment_sources(name)}
        for event in self.files.get("channels", {}).get("events", []):
            for condition in event.get("conditions", []):
                found |= {e.evidence_id: e for e in map(self.source, condition.get("sources", []))}
        for link in self.files.get("links", {}).get("links", []):
            item = self.link_evidence(link)
            found[item.evidence_id] = item
        return found

    @staticmethod
    def source(raw: dict) -> m.Evidence:
        return m.Evidence(
            evidence_id="src_" + digest([raw.get("url"), raw.get("title"),
                                         raw.get("published_at")]),
            kind="source", url=raw.get("url") or None, publisher=raw.get("publisher"),
            title=raw.get("title"), published_at=raw.get("published_at"),
            retrieved_at=raw.get("retrieved_at"), official=raw.get("official"),
            language=raw.get("language"))

    @staticmethod
    def link_evidence(link: dict) -> m.Evidence:
        first = (link.get("sources") or [{}])[0]
        return m.Evidence(
            evidence_id="lnk_" + digest([link["from"], link["to"], link["kind"], link.get("quote"),
                                         link.get("as_of")]),
            kind="company_link", url=first.get("url"), publisher=first.get("publisher"),
            title=first.get("title"), quote=link.get("quote"),
            published_at=first.get("published_at"), retrieved_at=first.get("retrieved_at"),
            official=first.get("official"), language=first.get("language"))

    def assessment_sources(self, name: str) -> list[m.Evidence]:
        return [self.source({"url": s[0], "publisher": s[1], "title": s[2]})
                for s in self.numbers[name].get("sources", [])]

    # ------------------------------------------------------------ events

    @cached_property
    def graphs(self) -> dict[str, dict]:
        return {e["event_id"]: e for e in self.files.get("channels", {}).get("events", [])}

    def channels(self, name: str) -> list[str]:
        found = [c["type"] for c in self.shocks.get(name, {}).get("channels", [])]
        return list(dict.fromkeys(found or self.graphs.get(name, {}).get("channels", [])))

    def _measure(self, name: str) -> m.EventDetail:
        body, shock, graph = self.numbers[name], self.shocks.get(name, {}), self.graphs.get(name, {})
        channels = self.channels(name)
        lands = sorted({n["name"] for n in graph.get("nodes", []) if n["kind"] == "country"
                        and len(n["name"]) == 2} | {"US"})
        news = self.news_of.get(name, [])
        latest = max((e["latest_development"] for e in news if e.get("latest_development")),
                     default=None)
        raw = shock.get("status", body["status"].lower())
        sources = self.assessment_sources(name)
        official = [s for s in sources if s.url and (
            ".gov/" in s.url or ".europa.eu/" in s.url or ".gc.ca/" in s.url)]
        return m.EventDetail(
            event_id=name, type="assessed_measure", title=body["title"],
            category=CATEGORY.get(channels[0], "economic_policy") if channels else
            "economic_policy", summary=body["summary"], status=STATUS.get(raw, "developing"),
            evidence_class="fact" if official else "reported",
            verification="official" if official else
            "corroborated" if len({s.publisher for s in sources}) > 1 else "single_source",
            confidence="high" if official else "medium" if len(sources) > 1 else "low",
            countries=lands, regions=self.regions(lands), dimensions=m.Dimensions(),
            first_public=when(body.get("first")), latest_development=when(
                latest or shock.get("as_of")), assessment_id=name, in_effect=raw == "in force",
            reach=self.reach(name), actors=[], organisations=[], named_companies=[], location=None,
            independent_sources=len({s.publisher for s in sources}), languages=["en"],
            related_event_ids=[], news_event_ids=[e["event_id"] for e in news],
            mechanisms=[MECHANISM.get(c, c) for c in channels],
            assumptions=list(body.get("assumptions", [])),
            uncertainties=[*METHOD.limits], evidence=sources)

    @staticmethod
    def regions(countries: list[str]) -> list[str]:
        return sorted({REGION[c] for c in countries if c in REGION})

    @cached_property
    def news_of(self) -> dict[str, list[dict]]:
        found = defaultdict(list)
        for event in self.files.get("events", {}).get("events", []):
            if event.get("impact_id"):
                found[event["impact_id"]].append(event)
        return found

    @staticmethod
    def stage_of(told: dict | None) -> m.MeasureStage | None:
        return told and m.MeasureStage(stage=told["stage"], decided=told["stage"] not in OPEN,
                                       headline=told["headline"], votes=told["votes"],
                                       votes_of=told["of"])

    def _news(self, raw: dict) -> m.EventDetail:
        own = raw.get("impact_id") if raw.get("impact_id") in self.numbers else None
        size_ = raw.get("dimensions") or {}
        doubts = []
        if raw["verification"] in ("single_source", "disputed"):
            doubts.append({"single_source": "Only one independent source reports it.",
                           "disputed": "Sources contradict each other."}[raw["verification"]])
        if not own:
            doubts.append("No figures per company exist for this event. That is not a zero effect.")
        return m.EventDetail(
            event_id=raw["event_id"], type="news", title=raw["title"], category=raw["category"],
            summary=raw["summary"], status=raw["status"], evidence_class=raw["evidence_class"],
            verification=raw["verification"],
            confidence=VERIFICATION.get(raw["verification"], "low"),
            countries=raw.get("countries") or [], regions=self.regions(raw.get("countries") or []),
            dimensions=m.Dimensions(**{k: size_.get(k) for k in m.Dimensions.model_fields}),
            first_public=when(raw.get("first_public")),
            latest_development=when(raw.get("latest_development")), assessment_id=own,
            measure_stage=self.stage_of(raw.get("stage")), in_effect=None,
            reach=self.reach(raw["event_id"]), actors=raw.get("actors") or [],
            organisations=raw.get("organisations") or [],
            named_companies=raw.get("companies") or [], location=raw.get("location"),
            independent_sources=raw.get("independent_sources"),
            languages=raw.get("languages") or [], related_event_ids=raw.get("related") or [],
            news_event_ids=[], mechanisms=[MECHANISM.get(c, c) for c in self.channels(own)]
            if own else [], assumptions=[], uncertainties=doubts,
            evidence=[self.source(s) for s in raw.get("sources", [])])

    @cached_property
    def events(self) -> dict[str, m.EventDetail]:
        found = {n: self._measure(n) for n in self.numbers}
        for raw in self.files.get("events", {}).get("events", []):
            found[raw["event_id"]] = self._news(raw)
        return found

    def event(self, event_id: str) -> m.EventDetail:
        moved = self.files.get("events", {}).get("moved") or {}
        found = self.events.get(event_id) or self.events.get(moved.get(event_id, ""))
        if not found:
            if self.gaps.keys() & {"events", "impacts"} or f"impacts/{event_id}" in self.gaps:
                self.need("events", "impacts")
                raise Problem(503, "part_unavailable", f"The figures of {event_id} cannot be used.",
                              retryable=True)
            raise Problem(404, "event_not_found", f"There is no event {event_id}.")
        return found

    @staticmethod
    def ref(event: m.EventSummary) -> m.EventRef:
        return m.EventRef(**{k: getattr(event, k) for k in m.EventRef.model_fields})

    def assessed(self, event_id: str) -> m.EventDetail:
        """The measure whose figures belong to this event."""
        event = self.event(event_id)
        if not event.assessment_id:
            raise Problem(404, "not_assessed", (
                f"Event {event.event_id} has no figures per company yet. This is not a zero"
                " effect."))
        return self.events[event.assessment_id]

    def timeline(self, event_id: str) -> tuple[list[m.Development], list[m.Gap]]:
        event = self.event(event_id)
        ids = [event.event_id, *event.news_event_ids]
        steps, hidden = [], 0
        for raw in self.files.get("events", {}).get("events", []):
            if raw["event_id"] in ids:
                kept = raw.get("history") or []
                hidden += max(0, (raw.get("history_total") or len(kept)) - len(kept))
                steps += [m.Development(at=when(h["at"]) or h["at"], kind=h["kind"],
                                        title=h["title"], evidence=[
                    self.source(s) for s in h.get("sources", [])]) for h in kept]
        if event.type == "assessed_measure":
            if event.first_public:
                steps.append(m.Development(at=event.first_public, kind="first_public",
                                           title=event.title, evidence=event.evidence))
            steps += [m.Development(at=when(x["at"]), kind="assessment",
                                    title="Figures per company saved", evidence=[])
                      for x in self.frozen(event.event_id)]
        gaps = [m.Gap(part="timeline", code="truncated", text=(
            f"{hidden} smaller steps are not kept."))] if hidden else []
        return sorted(steps, key=lambda s: s.at), gaps

    # ------------------------------------------------------------ impact

    @cached_property
    def firms(self) -> dict[str, dict]:
        return {c["ticker"]: c for c in self.files.get("companies", {}).get("companies", [])}

    def firm(self, ticker: str) -> dict:
        self.need("companies")
        found = self.firms.get(ticker.upper())
        if not found:
            raise Problem(404, "company_not_found",
                          f"{ticker} is not in the S&P 500 list that we use.")
        return found

    @staticmethod
    def company_ref(firm: dict) -> m.CompanyRef:
        return m.CompanyRef(ticker=firm["ticker"], name=firm["name"], sector=firm["sector"])

    @cached_property
    def rows(self) -> dict[str, dict[str, list]]:
        return {n: {r[0]: r for r in body["rows"]} for n, body in self.numbers.items()}

    @cached_property
    def links_of(self) -> dict[str, list[tuple[dict, str, str]]]:
        """ticker -> (link, the other end, who stated it)."""
        found = defaultdict(list)
        for link in self.files.get("links", {}).get("links", []):
            if link["from"] in self.firms:
                found[link["from"]].append((link, link["to"], "own"))
            if link["to"] in self.firms:
                found[link["to"]].append((link, link["from"], "counterpart"))
        return found

    @cached_property
    def assessment_versions(self) -> dict[str, str]:
        """Hash of the figures of an event, so that an unchanged one keeps its version."""
        return {n: digest([body["rows"], body.get("assumptions"), body["status"]])
                for n, body in self.numbers.items()}

    @cached_property
    def assessed_at(self) -> str | None:
        return when(self.files.get("impacts", {}).get("generated_at"))

    def cell(self, name: str, ticker: str) -> tuple[m.Assessment, float | None, float | None]:
        """Direction and size without the explanation: what lists and the matrix need."""
        key = (name, ticker)
        if key not in self._cells:
            self._cells[key] = self._cell(name, ticker)
        return self._cells[key]

    @cached_property
    def _cells(self) -> dict:
        return {}

    def _parts(self, row: list) -> tuple[list, list]:
        """Central [own costs, suppliers, gain] in dollars and in percent of revenue, as positive."""
        effect = row[3]
        if not effect:
            return [0, 0, 0], [0, 0, 0]
        net_usd, net_pct, split = effect[0], effect[1], effect[3]
        if not net_usd:  # no accounts: the split is in percent
            return [None] * 3, [v or 0 for v in split]
        money = [(v or 0) * 1e6 for v in split]
        revenue = (self.firms.get(row[0], {}).get("accounts") or {}).get("revenue")
        if not revenue and net_pct[1] and net_usd[1]:
            revenue = 1e8 * net_usd[1] / net_pct[1]
        return money, [100 * v / revenue if revenue else None for v in money]

    def _cell(self, name: str, ticker: str):
        row = self.rows[name].get(ticker)
        blank = {"positive_magnitude": None, "negative_magnitude": None, "overall_magnitude": None,
                 "time_horizon": "medium_term"}
        if row is None:
            return m.Assessment(direction="unknown", net_direction="unknown",
                                confidence="insufficient", coverage="not_assessed", **blank
                                ), None, None
        body = self.numbers[name]
        notes = " ".join(body["notes"][n] for n in row[2])
        basis = body["evidence"][row[1]][0]
        effect, risk = row[3], row[4]
        if not effect and not risk:
            gone = "not assigned it to an industry" in notes
            return m.Assessment(direction="unknown", net_direction="unknown",
                                confidence="insufficient",
                                coverage="not_assessed" if gone else "no_link_found", **blank
                                ), None, None
        money, pct = self._parts(row)
        cost = [(money[0] or 0) + (money[1] or 0), (pct[0] or 0) + (pct[1] or 0)]
        gain = [money[2] or 0, pct[2] or 0]
        lost = [(risk[0][1] or 0) * 1e6 if risk and risk[0] else 0, (risk[1][1] or 0) if risk else 0]
        up, down = counts(*gain), counts(*cost) or counts(*lost)
        direction = "mixed" if up and down else "positive" if up else (
            "negative" if down else "neutral")
        net = effect[1] if effect else [0, 0, 0]
        ends = [v or 0 for v in net]
        if effect and min(ends) < 0 < max(ends):
            net_direction = "uncertain"
        elif not (counts((effect[0][1] or 0) * 1e6 if effect and effect[0] else 0, ends[1])):
            net_direction = "neutral"
        else:
            net_direction = "positive" if ends[1] > 0 else "negative"
        assumed = ("do not know how much" in notes or "roughly know" in notes
                   or "is missing" in notes or "no accounts" in notes)
        confidence = "medium" if "iling" in basis and not assumed else "low"
        positive, negative = size(gain[1]), max(size(cost[1]) or 0, size(lost[1]) or 0)
        return (m.Assessment(
            direction=direction, positive_magnitude=positive, negative_magnitude=negative,
            net_direction=net_direction, overall_magnitude=max(positive or 0, negative),
            confidence=confidence, time_horizon="medium_term",
            coverage="below_floor" if direction == "neutral" else "estimated"),
            effect[0][1] * 1e6 if effect and effect[0] and effect[0][1] is not None else None,
            lost[0] if risk and risk[0] else None)

    def impact(self, name: str, ticker: str) -> m.CompanyImpact:
        firm, row = self.firm(ticker), self.rows[name].get(ticker.upper())
        ticker, event = firm["ticker"], self.events[name]
        assessment, _, _ = self.cell(name, ticker)
        body = self.numbers[name]
        effect, risk = (row[3], row[4]) if row else (0, 0)
        notes = [body["notes"][n] for n in row[2]] if row else ["This company was not in the run."]
        if assessment.coverage == "no_link_found":
            notes.insert(0, "Our data shows no link. That does not prove that there is none.")
        basis = body["evidence"][row[1]] if row else ["No figure", ""]
        touched = {f"country:{c}" for c in event.countries} - {"country:US"}
        links = [self.link_evidence(x) for x, other, _ in self.links_of.get(ticker, [])
                 if other in touched and x.get("status") != "not named again"]
        ids = [e.evidence_id for e in event.evidence]
        exposures = []
        if row and (effect or risk):
            money, pct = self._parts(row)
            about = "; ".join(event.mechanisms)
            for n, (kind, relation, text) in enumerate((
                    ("own_costs", "direct", body.get("own", "Own costs")),
                    ("supply_chain", "indirect", "Suppliers pass on their extra costs"),
                    ("gain", "direct", "It earns more or pays less"))):
                if not money[n] and not pct[n]:
                    continue
                sign = 1 if kind == "gain" else -1
                exposures.append(m.Exposure(
                    type=kind, relationship=relation, mechanism=f"{text}. {about}",
                    direction="positive" if sign > 0 else "negative", magnitude=size(pct[n]),
                    usd=None if money[n] is None else round(sign * money[n], 2),
                    pct_revenue=None if pct[n] is None else round(sign * pct[n], 6),
                    evidence_ids=ids + [e.evidence_id for e in links]))
            if risk:
                exposures.append(m.Exposure(
                    type="sales", relationship="direct", mechanism=f"Sales at risk. {about}",
                    direction="negative", magnitude=size(risk[1][1]),
                    usd=-risk[0][1] * 1e6 if risk[0] else None, pct_revenue=-(risk[1][1] or 0),
                    evidence_ids=ids + [e.evidence_id for e in links]))
        return m.CompanyImpact(
            event=self.ref(event), company=self.company_ref(firm), assessment=assessment,
            figures=m.Figures(
                profit_effect_usd=usd(effect[0]) if effect else None,
                profit_effect_pct_revenue=three(effect[1]) if effect else None,
                profit_effect_pct_operating_income=three(effect[2]) if effect else None,
                sales_at_risk_usd=usd(risk[0]) if risk else None,
                sales_at_risk_pct_revenue=three(risk[1]) if risk else None),
            exposures=exposures, evidence_basis=". ".join(filter(None, basis)),
            mitigating_factors=REMEDIES if effect or risk else [],
            assumptions=event.assumptions, uncertainties=notes, last_assessed_at=self.assessed_at,
            assessment_version=self.assessment_versions[name])

    def event_impact(self, event_id: str) -> m.EventImpact:
        self.need("impacts")
        event = self.assessed(event_id)
        body = self.numbers[event.event_id]
        found = Counter(self.cell(event.event_id, t)[0].direction.value
                        for t in self.rows[event.event_id])
        return m.EventImpact(
            event=self.ref(event), scope="S&P 500 companies, one full year",
            companies_assessed=len(body["rows"]),
            companies_by_direction={d.value: found[d.value] for d in m.Direction},
            costs_usd=usd(body["totals"]["cost"]), gains_usd=usd(body["totals"]["gain"]),
            sales_at_risk_usd=usd(body["totals"]["sales"]),
            companies_without_dollars=body.get("no_dollars", 0),
            sectors=[m.SectorTotals(sector=s[0], costs_usd=usd(s[1]), gains_usd=usd(s[2]),
                                    sales_at_risk_usd=usd(s[3])) for s in body["sectors"]],
            mechanisms=event.mechanisms, assumptions=event.assumptions, method=METHOD,
            evidence=event.evidence, last_assessed_at=self.assessed_at,
            assessment_version=self.assessment_versions[event.event_id])

    def frozen(self, name: str) -> list[dict]:
        return [x for x in self.ledger if x["kind"] == "freeze" and x["body"]["event_id"] == name]

    def history(self, event_id: str, ticker: str) -> m.ImpactHistory:
        """How the figure for one stock changed, from the record that cannot be rewritten."""
        self.need("impacts")
        firm, event = self.firm(ticker), self.assessed(event_id)
        out, before = [], None
        for n, entry in enumerate(self.frozen(event.event_id), 1):
            row = entry["body"]["stocks"].get(firm["ticker"], {})
            cost, lost = row.get("cost_usd"), row.get("sales_at_risk_usd")
            # The record keeps costs as positive. Here a loss is minus, as everywhere in the API.
            profit = m.Range(low=-cost[0], central=-cost[1], high=-cost[2]) if cost else None
            value = profit.central if profit else None
            out.append(m.VersionChange(
                version=n, assessed_at=when(entry["at"]),
                engine_commit=(entry["body"].get("engine") or {}).get("commit"),
                profit_effect_usd=profit, sales_at_risk_usd=m.Range(
                    low=lost[0], central=lost[1], high=lost[2]) if lost else None,
                change_central_usd=round(value - before, 2)
                if value is not None and before is not None else None,
                record_hash=entry["hash"]))
            before = value if value is not None else before
        return m.ImpactHistory(
            event_id=event.event_id, ticker=firm["ticker"],
            current_assessment_version=self.assessment_versions[event.event_id], versions=out,
            reading="Null means that no figure was recorded for this stock in that version."
                    " A change can come from new data, a new method or a new fact.")

    def aggregate(self, ticker: str, names: list[str]) -> m.CompanyAggregate:
        firm = self.firm(ticker)
        impacts = [self.impact(n, firm["ticker"]) for n in names]
        found = Counter(i.assessment.direction.value for i in impacts)

        def amount(best: m.CompanyImpact | None, kind: str) -> m.EventAmount | None:
            if best is None:
                return None
            money, pct = getattr(best.figures, f"{kind}_usd"), getattr(
                best.figures, f"{kind}_pct_revenue")
            return m.EventAmount(event_id=best.event.event_id, title=best.event.title,
                                 usd=money.central if money else None,
                                 pct_revenue=pct.central if pct else None)

        def of(i: m.CompanyImpact, kind: str) -> float:
            values = getattr(i.figures, f"{kind}_pct_revenue")
            return (values.central or 0) if values else 0

        up = [i for i in impacts if of(i, "profit_effect") > 0]
        down = [i for i in impacts if of(i, "profit_effect") < 0]
        lost = [i for i in impacts if of(i, "sales_at_risk") > 0]
        return m.CompanyAggregate(
            company=self.company_ref(firm), events_assessed=len(impacts),
            events_by_direction={d.value: found[d.value] for d in m.Direction},
            largest_positive=amount(max(up, key=lambda i: of(i, "profit_effect"), default=None),
                                    "profit_effect"),
            largest_negative=amount(min(down, key=lambda i: of(i, "profit_effect"), default=None),
                                    "profit_effect"),
            largest_sales_at_risk=amount(max(lost, key=lambda i: of(i, "sales_at_risk"),
                                             default=None), "sales_at_risk"),
            why_no_total=WHY_NO_TOTAL, impacts=impacts)

    def overlaps(self, names: list[str]) -> list[list[str]]:
        groups = defaultdict(list)
        for name in names:
            for channel in self.channels(name):
                groups[channel].append(name)
        return [g for g in groups.values() if len(g) > 1]

    def sector_exposure(self, sector: str, name: str) -> m.SectorEventExposure:
        event, body = self.events[name], self.numbers[name]
        totals = next((s for s in body["sectors"] if s[0] == sector), None) or [sector] + [
            [0, 0, 0]] * 3
        cells = [self.brief(m.EventCompanyCell, name, t, ticker=t)
                 for t, firm in self.firms.items() if firm["sector"] == sector]
        ranked = sorted(cells, key=lambda c: -max(c.positive_magnitude or 0,
                                                  c.negative_magnitude or 0))
        found = Counter(c.direction.value for c in cells)
        return m.SectorEventExposure(
            event=self.ref(event), companies=len(cells),
            companies_by_direction={d.value: found[d.value] for d in m.Direction},
            costs_usd=usd(totals[1]), gains_usd=usd(totals[2]), sales_at_risk_usd=usd(totals[3]),
            most_affected=[c for c in ranked if c.coverage == "estimated"][:10])

    def brief(self, shape: type, name: str, ticker: str, /, **ids: str):
        a, profit, lost = self.cell(name, ticker)
        return shape(direction=a.direction, positive_magnitude=a.positive_magnitude,
                     negative_magnitude=a.negative_magnitude, confidence=a.confidence,
                     coverage=a.coverage, profit_effect_usd=profit, sales_at_risk_usd=lost, **ids)

    # ------------------------------------------------------------ companies

    def profile(self, ticker: str) -> m.CompanyProfile:
        c = self.firm(ticker)
        books, debt = c.get("accounts") or {}, c.get("debt") or {}
        gaps = [text for bad, text in (
            (not books.get("revenue"), "yearly accounts"),
            (c.get("us_share") is None, "exact US share of sales"),
            (not c.get("sales_in"), "sales by country"),
            (not debt.get("total_debt"), "debt"),
            (not self.links_of.get(c["ticker"]), "suppliers, customers and plants")) if bad]
        with_figures = sum(self.cell(n, c["ticker"])[0].coverage == "estimated"
                           for n in self.numbers)
        return m.CompanyProfile(
            **self.company_ref(c).model_dump(), sub_industry=c.get("sub_industry"),
            home=c.get("home"),
            industries=[m.Share(name=i.get("name") or i["code"], share=i.get("weight"))
                        for i in c.get("industries") or []],
            segments=[m.Share(name=s["name"], share=s.get("share"), as_of=s.get("as_of"))
                      for s in c.get("segments") or []],
            us_share_of_sales=c.get("us_share"), us_share_range=c.get("us_share_range"),
            sales_by_country=[m.Share(name=s["country"], share=s.get("share"),
                                      as_of=s.get("as_of")) for s in c.get("sales_in") or []],
            accounts=m.Accounts(**{f"{k}_usd": books.get(k) for k in (
                "revenue", "cost_of_sales", "operating_income", "net_income")},
                as_of=books.get("as_of")) if books else None,
            debt=m.Debt(total_usd=debt.get("total_debt"),
                        due_within_1_year_usd=debt.get("debt_due_1y"),
                        interest_expense_usd=debt.get("interest_expense"),
                        as_of=debt.get("as_of")) if debt else None,
            events_with_figures=with_figures, missing=gaps, known=self.what_is_known(c))

    @staticmethod
    def what_is_known(firm: dict) -> m.Known | None:
        """What we hold on this company. Older files do not have it."""
        body = firm.get("known")
        if not body:
            return None
        rows = [m.KnownExposure(evidence_class=row["class"], **{
            k: v for k, v in row.items() if k != "class"}) for row in body["exposures"]]
        return m.Known(**body | {"exposures": rows})

    @cached_property
    def link_classes(self) -> dict[tuple[str, str, str], int]:
        return known.classify(self.files["links"]["links"])

    def dependency(self, link: dict, other: str, who: str, day: str | None) -> dict:
        gone = not known.current(link, day)
        first = (link.get("sources") or [{}])[0]
        place = (link["from"], link["to"], link["kind"])
        return {
            "kind": link["kind"], "counterpart": f"company:{other}" if other in self.firms else other,
            "stated_by": who, "link": link["link"], "confidence": link["confidence"],
            "current": not gone, "share": link.get("share"), "as_of": link.get("as_of"),
            "evidence_ids": [self.link_evidence(link).evidence_id],
            "relation_id": "rel_" + digest(list(place)), "evidence_class": self.link_classes[place],
            "known_from": first.get("published_at"), "recorded_at": link.get("first_seen"),
            "not_named_since": link.get("newest_report") if gone else None}

    def dependencies(self, ticker: str, day: str | None = None) -> list[m.Dependency]:
        firm = self.firm(ticker)
        self.need("links")
        return [m.Dependency(**self.dependency(link, other, who, day))
                for link, other, who in self.links_of.get(firm["ticker"], [])
                if known.on_day(link, day)]

    def relations(self, day: str | None = None) -> list[m.Relation]:
        """The whole network, one row per link, as it could be read on a day."""
        self.need("links")
        return [m.Relation(subject=f"company:{x['from']}", **self.dependency(x, x["to"], "own", day))
                for x in self.files["links"]["links"] if known.on_day(x, day)]

    # ------------------------------------------------------------ the graph

    def graph(self, event_id: str, every_company: bool = False) -> m.Graph:
        self.need("channels")
        event = self.assessed(event_id)
        raw = self.graphs.get(event.event_id)
        if not raw:
            raise Problem(503, "part_unavailable", "The paths of this event are not made yet.",
                          retryable=True)
        channels = self.channels(event.event_id) or ["other"]
        root = f"event:{event.event_id}"
        nodes = [m.Node(id=n["id"], kind=KIND[n["kind"]], name=n["name"],
                        usd=round(n["usd_m"] * 1e6, 2) if n["usd_m"] else None)
                 for n in raw["nodes"] if n["kind"] != "channel"]
        named = {n["id"]: f"mechanism:{n['id'].partition(':')[2]}" for n in raw["nodes"]
                 if n["kind"] == "channel"}
        nodes += [m.Node(id=f"mechanism:{c}", kind="mechanism", name=MECHANISM.get(c, c), usd=None)
                  for c in channels]
        sources = [e.evidence_id for e in event.evidence]
        top = max((abs(e["usd_m"] or 0) for e in raw["edges"]), default=0)
        edges = {}

        def edge(source: str, target: str, relation: str, measure: str, value: float | None,
                 proof: str, ids: list[str]) -> None:
            key = "edg_" + digest([source, target, measure, relation])
            edges[key] = m.Edge(
                id=key, source=source, target=target, relationship=relation, measure=measure,
                direction="unknown" if value is None else "positive" if measure in (
                    "gain", "orders") else "negative",
                usd=None if value is None else round(value, 2),
                magnitude_share=None if value is None or not top else round(
                    min(1.0, abs(value) / (top * 1e6)), 4),
                evidence_class=proof, confidence=CLASS_CONFIDENCE.get(proof, "low"),
                evidence_ids=ids)

        for channel in channels:
            edge(root, f"mechanism:{channel}", "direct", "works through", None, "inference", sources)
        for e in raw["edges"]:
            source, target = named.get(e["from"], e["from"]), named.get(e["to"], e["to"])
            if source == root:
                if target.startswith("mechanism:"):
                    continue
                kind = MEASURE.get(e["measure"], channels[0])
                source = f"mechanism:{kind if kind in channels else channels[0]}"
            ids = list(sources) if source.startswith("mechanism:") else []
            if target.startswith("company:"):
                ids += self._touching(target[8:], event)
            unknown = e["measure"] == "not estimated"
            edge(source, target, e["effect"], e["measure"],
                 None if unknown else (e["usd_m"] or 0) * 1e6, e["evidence_class"], ids)
        if every_company:
            have = {n.id for n in nodes}
            for ticker in self.rows[event.event_id]:
                a, profit, lost = self.cell(event.event_id, ticker)
                if f"company:{ticker}" in have or a.coverage != "estimated":
                    continue
                nodes.append(m.Node(id=f"company:{ticker}", kind="company",
                                    name=self.firms.get(ticker, {}).get("name", ticker),
                                    usd=abs(profit or lost or 0) or None))
                value = profit if profit else -(lost or 0) or None
                edge(f"mechanism:{channels[0]}", f"company:{ticker}", "aggregate",
                     "gain" if (value or 0) > 0 else "net effect" if profit else "sales at risk",
                     value, "inference", self._touching(ticker, event))
        return m.Graph(
            event=self.ref(event), unit="US dollars for one year, central figure", nodes=nodes,
            edges=list(edges.values()), not_shown=[
                m.NotShown(kind=KIND[k], count=v["count"], usd=v["usd_m"] * 1e6)
                for k, v in raw["not_shown"].items() if not (every_company and k == "company")],
            conditions=[m.Condition(**{k: c[k] for k in ("mechanism", "claim", "finding", "check")},
                                    evidence=[self.source(s) for s in c["sources"]])
                        for c in raw.get("conditions", [])])

    def _touching(self, ticker: str, event: m.EventDetail) -> list[str]:
        """Sentences in filings that tie the company to a country of this event."""
        lands = {f"country:{c}" for c in event.countries} - {"country:US"}
        return [self.link_evidence(x).evidence_id for x, other, _ in self.links_of.get(ticker, [])
                if other in lands and x.get("status") != "not named again"]

    # ------------------------------------------------------------ the scorecard

    def reach(self, name: str) -> m.Reach | None:
        found = self.files.get("scorecards", {}).get("reach", {}).get(name)
        return m.Reach(**found) if found else None

    @cached_property
    def cards(self) -> dict[str, dict]:
        return {c["ticker"]: c for c in self.files.get("scorecards", {}).get("cards", [])}

    def score_row(self, card: dict) -> dict:
        return {k: card[k] for k in m.ScoreRow.model_fields}

    def card(self, ticker: str) -> dict:
        firm = self.firm(ticker)
        self.need("scorecards")
        if firm["ticker"] not in self.cards:
            raise Problem(503, "part_unavailable", "This company has no scorecard yet.",
                          retryable=True)
        return self.cards[firm["ticker"]]

    def scorecard(self, ticker: str) -> m.Scorecard:
        card = self.card(ticker)
        return m.Scorecard(
            **self.score_row(card), compared_with=self.files["scorecards"]["compared_with"],
            score_without_news=card["score_without_news"], positive=card["positive"],
            negative=card["negative"], part_from_figures=card["part_from_figures"],
            made_of=[m.ScorePart(through=x["through"], reach=x["reach"], positive_pct_sales=x["up"],
                                 negative_pct_sales=x["down"], drivers=x["drivers"], part=x["part"], timing=x.get("timing"))
                     for x in card.get("made_of") or []],
            rests_on=card.get("rests_on"), drivers_total=card["drivers_total"], drivers=[m.ScoreDriver(
                **{k: d[k] for k in ("event_id", "title", "kind", "counted", "path", "why",
                                     "basis", "confidence")},
                direction=self.lean(d["up"][1], d["down"][1]), positive_pct_sales=three(d["up"]),
                negative_pct_sales=three(d["down"]), evidence_ids=self.proof(d, card["ticker"]))
                for d in card["drivers"]],
            could_come_next=[m.ComingEvent(**{k: c[k] for k in m.ComingEvent.model_fields})
                             for c in card["could_come_next"]], method=SCORE_METHOD)

    @staticmethod
    def lean(up: float, down: float) -> str:
        return "mixed" if up and down else "positive" if up else "negative" if down else "neutral"

    def proof(self, driver: dict, ticker: str) -> list[str]:
        """The reports on the event, and the sentences that tie the company to the place."""
        event = self.events.get(driver["event_id"])
        ids = [e.evidence_id for e in event.evidence] if event else []
        for a, b in itertools.pairwise(driver["path"][1:]):
            who = b.removeprefix("company:")
            ids += [self.link_evidence(x).evidence_id for x, other, _ in self.links_of.get(who, [])
                    if a in (other, f"company:{other}") and x.get("status") != "not named again"]
        return list(dict.fromkeys(ids))[:12]

    def network(self, ticker: str) -> m.CompanyNetwork:
        """All listed events of a company as one network. Edges that events share are added up."""
        card = self.card(ticker)
        nodes, edges = {}, {}
        for d in card["drivers"]:
            path = [f"event:{d['event_id']}", *d["path"][1:]]
            for node in path:
                kind, _, name = node.partition(":")
                nodes[node] = m.NetworkNode(id=node, kind=KIND.get(kind, kind), name=(
                    d["title"] if kind == "event" else self.firms.get(name, {}).get("name", name)
                    if kind == "company" else MECHANISM.get(name, name.replace("_", " "))))
            for pair in itertools.pairwise(path):
                held = edges.setdefault(pair, [0.0, 0.0, []])
                held[0] += d["up"][1]
                held[1] += d["down"][1]
                held[2].append(d["event_id"])
        return m.CompanyNetwork(
            company=self.company_ref(self.firm(ticker)), score=card["score"],
            nodes=list(nodes.values()), edges=[m.NetworkEdge(
                source=a, target=b, direction=self.lean(up, down), positive_pct_sales=round(up, 5),
                negative_pct_sales=round(down, 5), event_ids=ids)
                for (a, b), (up, down, ids) in edges.items()])

    # ------------------------------------------------------------ past scores

    @cached_property
    def past(self) -> dict[str, list[m.PastScore]]:
        """Newest first. A file that was changed after it was written is left out and named as a gap."""
        out: dict[str, list[m.PastScore]] = {}
        for path in reversed(archive.files(self.data_dir)):
            try:
                body = archive.read(path)
            except (OSError, ValueError, KeyError, EOFError):
                self.gaps[f"archive/{path.name}"] = m.Gap(
                    part="archive", code="unreadable", text=f"The kept scores {path.name} cannot be trusted.")
                continue
            for ticker, held in body["cards"].items():
                out.setdefault(ticker, []).append(m.PastScore(
                    generated_at=body["generated_at"], method_version=body["version"], score=held["score"],
                    score_low=held["score_low"], score_high=held["score_high"], confidence=held["confidence"],
                    event_ids=[d[0] for d in held["drivers"]]))
        return out

    # ------------------------------------------------------------ storylines and freshness

    @cached_property
    def storylines(self) -> dict[str, m.Storyline]:
        self.need("storylines")
        lines = [m.Storyline(
            **{k: s[k] for k in ("storyline_id", "title", "kind", "countries", "first_seen", "latest_development",
                                 "independent_sources")}, event_ids=s["events"],
            developments=[m.StoryStep(independent_sources=d["sources"], **{k: d.get(k) for k in (
                "at", "title", "publisher", "url", "part", "speaker", "event_id")}) for d in s["developments"]])
            for s in self.files["storylines"].get("storylines", [])]
        return {s.storyline_id: s for s in sorted(
            lines, key=lambda s: (s.latest_development, s.storyline_id), reverse=True)}

    def data_freshness(self) -> m.DataFreshness:
        self.need("freshness")
        held = self.files["freshness"]
        return m.DataFreshness(
            status=held["status"], alarms=held["alarms"], steps=[m.Step(**s) for s in held["steps"]],
            reports=[m.ReportFlow(**r) for r in held["reports"]],
            sources=[m.SourceState(**{k: s.get(k) for k in m.SourceState.model_fields}) for s in held["sources"]])

    # ------------------------------------------------------------ health

    def health(self) -> m.Health:
        parts = {n: self.freshness(n) for n in PARTS if n in self.files}
        gaps = list(self.gaps.values())
        bad = any(n in self.gaps for n in ("events", "impacts", "companies"))
        old = any(f.state != "fresh" for f in parts.values())
        return m.Health(status="unavailable" if bad and len(parts) < 2 else "degraded"
                        if gaps or old else "ok", release_stage=RELEASE_STAGE,
                        data_version=self.version, model_version=self.model_version, parts=parts,
                        gaps=gaps)


class Store:
    """Holds the current snapshot and loads the next one when a file has changed."""

    def __init__(self, data: Path, now: Callable[[], datetime] = utcnow) -> None:
        self.data, self.now = data, now
        self._lock, self._mark, self._held = threading.Lock(), None, None

    def _files(self) -> list[Path]:
        site = self.data / "site"
        return [p for p in (*(site / f"{n}.json" for n in (*PARTS, *LOOSE)),
                            *sorted((site / "impacts").glob("*.json")),
                            *sorted((self.data / "shocks").glob("*.json")),
                            self.data / "ledger.jsonl") if p.is_file()]

    def current(self) -> Snapshot:
        files = self._files()
        mark = []
        for path in files:
            info = path.stat()
            mark.append((str(path), info.st_mtime_ns, info.st_size, info.st_ino))
        if mark != self._mark or self._held is None:
            with self._lock:
                if mark != self._mark or self._held is None:
                    self._held = Snapshot(self.data, {
                        p.relative_to(self.data).as_posix(): p.read_bytes() for p in files},
                        self.now)
                    self._mark = mark
        return self._held
