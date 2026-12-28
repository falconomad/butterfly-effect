"""Makes a small DATA folder for the API: site/*.json, site/impacts, shocks and ledger.jsonl.
The scorecards are made by the real `globalintel.scorecard`.

SYNTHETIC TEST DATA. Every company, event, source and number here is invented. The tickers start
with TST. No price is used anywhere.

    python integration/kaibo_client/tests/fixture_data.py FOLDER
"""

from __future__ import annotations

import json
import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path

from globalintel import schema, scorecard
from globalintel.ledger import Ledger

FUEL, EXPORT, OLD = "test-fuel-shock", "test-export-limit", "test-old-duty"
PLAN = "test-planned-duty"
NEWS, QUAKE = "test-news-strait", "test-news-quake"
LABEL = "Synthetic test data."
FIRMS = [
    ("TSTA", "Test Airline", "Industrials", 40e9),
    ("TSTB", "Test Oil Producer", "Energy", 80e9),
    ("TSTC", "Test Refiner and Chemicals", "Energy", 50e9),
    ("TSTD", "Test Software", "Information Technology", 20e9),
    ("TSTE", "Test Bank", "Financials", 30e9),
    ("TSTF", "Test Chip Maker", "Information Technology", 25e9),
    ("TSTG", "Test Holding", "Financials", None),
]
SALES_IN_QA = {"TSTA": 0.1, "TSTD": 0.3}
EVIDENCE = [["Company filing", "The filing states the yearly fuel cost."],
            ["Industry estimate", "An average for its industry, scaled to the company."],
            ["No link found", "Our data shows no link."]]
NOTES = ["Its cost of sales is missing in our data. We assume 70% of revenue.",
         "We have not assigned it to an industry."]


def triple(central: float, low: float = 0.5, high: float = 2.0) -> list[float]:
    return [round(central * x, 6) for x in (low, 1, high)]


def effect(revenue_m: float, own: float, suppliers: float, gain: float) -> list:
    """Profit effect in the engine's form: millions, % of revenue, % of operating income, split."""
    net = gain - own - suppliers
    return [triple(net), triple(100 * net / revenue_m), triple(1000 * net / revenue_m),
            [own, suppliers, gain]]


def fuel_rows() -> list:
    return [
        ["TSTA", 0, [], effect(40e3, 900, 40, 0), 0],
        ["TSTB", 0, [], effect(80e3, 0, 0, 2400), 0],
        ["TSTC", 1, [0], effect(50e3, 700, 0, 650), 0],
        ["TSTD", 2, [], 0, 0],
        ["TSTE", 1, [], effect(30e3, 0.1, 0.1, 0), 0],
        ["TSTF", 1, [], effect(25e3, 20, 5, 0), 0],
        ["TSTG", 2, [1], 0, 0]]


def export_rows() -> list:
    lost = [triple(1500), triple(6.0)]
    return [[t, 0 if t == "TSTF" else 2, [], 0, lost if t == "TSTF" else 0] for t, *_ in FIRMS]


def old_rows() -> list:
    return [[t, 1 if t == "TSTC" else 2, [], effect(50e3, 60, 0, 0) if t == "TSTC" else 0, 0]
            for t, *_ in FIRMS]


def plan_rows() -> list:
    return [[t, 0 if t == "TSTC" else 2, [], effect(50e3, 500, 0, 0) if t == "TSTC" else 0, 0]
            for t, *_ in FIRMS]


def source(name: str, official: bool, at: str) -> dict:
    return {"url": f"https://example.test/{name}", "publisher": f"Test publisher {name}",
            "title": f"{LABEL} {name}", "published_at": at, "retrieved_at": at,
            "official": official, "language": "en"}


def sectors(rows: list) -> list:
    out: dict[str, list] = {}
    of = {f[0]: f[2] for f in FIRMS}
    for ticker, _, _, done, risk in rows:
        cost, gain, lost = out.setdefault(of[ticker], [[0.0] * 3, [0.0] * 3, [0.0] * 3])
        for n in range(3):
            if done:
                own, suppliers, up = done[3]
                scale = (0.5, 1, 2)[n]
                cost[n] -= (own + suppliers) * scale
                gain[n] += up * scale
            if risk:
                lost[n] += risk[0][n]
    return [[name, *values] for name, values in sorted(out.items())]


def numbers(name: str, title: str, status: str, first: str, rows: list) -> dict:
    parts = sectors(rows)
    total = {k: [sum(s[i][n] for s in parts) for n in range(3)]
             for i, k in enumerate(("cost", "gain", "sales"), 1)}
    return {"id": name, "title": title, "status": status, "order": 0,
            "meaning": "The figures are for one full year.", "first": first, "date": first,
            "checked": first, "summary": f"{LABEL} {title}.", "own": "Own costs for dearer goods",
            "totals": total, "sectors": parts, "no_dollars": 1, "evidence": EVIDENCE,
            "notes": NOTES, "assumptions": [f"{LABEL} The price rises by a third."],
            "sources": [["https://energy.example.gov/" + name, "Test agency", f"{LABEL} Notice."],
                        ["https://example.test/" + name, "Test newspaper", f"{LABEL} Report."]],
            "words": [["Test", "Not real."]], "rows": rows}


def graph(at: str) -> dict:
    root = f"event:{FUEL}"
    conditions = [{"mechanism": "Dear fuel cuts margins", "claim": "Fares do not follow at once",
                   "finding": LABEL, "check": "Fares in the next report",
                   "sources": [source("study", True, at)]}]

    def node(name: str, kind: str, words: str, value: float | None) -> dict:
        return {"id": name, "kind": kind, "name": words, "usd_m": value}

    def edge(start: str, end: str, value: float | None, how: str, measure: str, proof: str) -> dict:
        return {"from": start, "to": end, "usd_m": value, "effect": how, "measure": measure,
                "evidence_class": proof}

    return {"version": 1, "built_at": at, "unit": "millions of dollars a year, central figure",
            "events": [{
                "event_id": FUEL, "title": "Test fuel price shock", "status": "in force",
                "scenario": False, "channels": ["input_price"],
                "nodes": [node(root, "event", "Test fuel price shock", 4045.0),
                          node("country:QA", "country", "QA", 4045.0),
                          node("goods:TEST1", "goods", "Test fuel", 4045.0),
                          node("industry:TEST2", "industry", "Test air transport", 940.0),
                          node("company:TSTA", "company", "Test Airline", 940.0),
                          node("company:TSTB", "company", "Test Oil Producer", 2400.0),
                          node("further:fares", "further", "Fares may rise", None)],
                "edges": [edge(root, "country:QA", 4045.0, "direct", "cost", "reported"),
                          edge("country:QA", "goods:TEST1", 4045.0, "direct", "cost", "inference"),
                          edge("goods:TEST1", "industry:TEST2", 940.0, "direct", "cost",
                               "inference"),
                          edge("industry:TEST2", "company:TSTA", 940.0, "direct", "cost",
                               "inference"),
                          edge("goods:TEST1", "company:TSTB", 2400.0, "direct", "gain",
                               "inference"),
                          edge("company:TSTA", "further:fares", None, "speculative",
                               "not estimated", "hypothesis")],
                "not_shown": {"company": {"count": 2, "usd_m": 1375.0}},
                "conditions": conditions}]}


def news(name: str, title: str, at: str, *, checked: str, severity: float,
         companies: list[str], figures: str | None,
         category: str = "resource_disruption") -> dict:
    found = [source(name, checked == "official", at) | {"title": title}]
    return {"event_id": name, "title": title, "category": category,
            "summary": f"{LABEL} {title}.", "evidence_class": "reported", "countries": ["QA"],
            "actors": [], "organisations": [], "companies": companies, "location": None,
            "first_seen": at, "first_public": at, "latest_development": at,
            "verification": checked, "status": "developing",
            "dimensions": {"severity": severity, "novelty": 0.5, "escalation": None,
                           "credibility": 0.8, "uncertainty": 0.3,
                           "economic_significance": severity},
            "history": [{"at": at, "kind": "new_event", "title": title, "sources": found}],
            "independent_sources": 1 if checked == "single_source" else 3, "languages": ["en"],
            "related": [], "impact_id": figures, "sources": found}


def chains(at: str) -> dict:
    """One rule of what may follow an earthquake."""
    return {"built_at": at, "recent_starts": [], "chains": [{
        "kind": "rule", "from": {"id": "event:test_quake", "name": "An earthquake"},
        "to": {"id": "effect:fuel_prices", "name": "Dearer test fuel"},
        "trigger": {"pattern": r"\bearthquake\b", "exclude": None}}]}


def link(start: str, end: str, kind: str, share: float, quote: str, at: str) -> dict:
    return {"from": start, "to": end, "kind": kind, "link": "confirmed_direct",
            "confidence": "high", "as_of": "2025-12-31", "valid_from": None, "status": "current",
            "share": share, "quote": f"{LABEL} {quote}", "sources": [source("filing", True, at)]}


def build(folder: Path, now: datetime | None = None, hours_old: float = 1) -> Path:
    """Writes everything as if the engine had run `hours_old` hours ago."""
    now = now or datetime.now(UTC)

    def ago(hours: float) -> str:
        return (now - timedelta(hours=hours)).isoformat(timespec="seconds")

    made = ago(hours_old)
    site = folder / "site"
    events = [(FUEL, "Test fuel price shock", "In force", "in force", "input_price", fuel_rows()),
              (EXPORT, "Test export limit", "In force", "in force", "export_limit", export_rows()),
              (OLD, "Test old duty", "Ended", "ended", "import_duty", old_rows()),
              (PLAN, "Test planned duty", "Proposed", "proposed", "import_duty", plan_rows())]
    first = ago(24 * 60)[:10]
    bodies = {name: numbers(name, title, status, first, rows)
              for name, title, status, _, _, rows in events}
    files = {
        "impacts": {"schema_version": "v1", "generated_at": made, "model_version": "test-engine",
                    "impacts": [{"impact_id": n, "title": b["title"], "status": b["status"],
                                 "first": b["first"], "summary": b["summary"],
                                 "totals": b["totals"], "sources": b["sources"],
                                 "companies": len(b["rows"]), "file": f"impacts/{n}.json"}
                                for n, b in bodies.items()]},
        "events": {"generated_at": made, "moved": {}, "events": [
            news(NEWS, "Test strait closed", ago(hours_old + 1), checked="corroborated",
                 severity=0.9, companies=["TSTA"], figures=FUEL),
            news("test-news-rumour", "Test rumour of a strike", ago(hours_old + 2),
                 checked="single_source", severity=0.2, companies=["TSTD"], figures=None),
            # No figures. It reaches TSTA and TSTD through their sales there, and TSTE through TSTD.
            news(QUAKE, "Test earthquake hits Qatar, blackout nationwide", ago(hours_old + 3),
                 checked="corroborated", severity=0.4, companies=[], figures=None,
                 category="disaster")]},
        "channels": graph(made),
        "companies": {"generated_at": made, "companies": [
            {"ticker": t, "name": f"{name} (synthetic)", "sector": sector, "sub_industry": None,
             "home": "Testville", "industries": [], "segments": [], "us_share": 0.5,
             "us_share_range": None,
             "sales_in": [{"country": "QA", "share": SALES_IN_QA[t]}] if t in SALES_IN_QA else [],
             "energy": {"share_of_output": {"refined fuels": 0.2}} if t == "TSTA" else None,
             "accounts": {"revenue": revenue, "cost_of_sales": None, "operating_income": None,
                          "net_income": None, "as_of": "2025-12-31"} if revenue else None}
            for t, name, sector, revenue in FIRMS]},
        "links": {"generated_at": made, "links": [
            link("TSTA", "country:QA", "sells_in", 0.1, "We fly to a test country.", made),
            link("TSTD", "country:QA", "sells_in", 0.3, "We sell in a test country.", made),
            link("TSTE", "TSTD", "supplier", 0.2, "We run on test software.", made)]},
        "health": {
            "schema_version": "v1", "generated_at": made, "model_version": "test-engine",
            "package": "0", "commit": None, "changed_since_commit": None, "python": "3",
            "status": "ok", "problems": [], "collected_at": made, "sources": [], "failures": [],
            "files": [], "steps": [], "runs": [], "documents": {}, "evaluation": [],
            "missing": []}}
    for name, body in files.items():
        save(site / f"{name}.json", body, name)
    for name, body in bodies.items():
        save(site / "impacts" / f"{name}.json", body, "impact")
    for name, title, _, status, channel, _ in events:
        save(folder / "shocks" / f"{name}.json", {
            "id": name, "title": title, "summary": LABEL, "status": status, "first_public": first,
            "as_of": ago(hours_old + 3), "channels": [{"type": channel}]})
    record = Ledger(folder / "ledger.jsonl")
    for hours, cost in ((hours_old + 48, 700e6), (hours_old, 940e6)):
        record.append("freeze", {
            "event_id": FUEL, "title": "Test fuel price shock", "status": "in force",
            "stocks": {"TSTA": {"cost_usd": [cost / 2, cost, cost * 2], "evidence": LABEL}},
            "engine": {"commit": "test"}}, ago(hours))
    save(site / "chains.json", chains(made))
    at = now - timedelta(hours=hours_old)
    save(folder / "score_history.json", {
        (at - timedelta(days=1)).date().isoformat(): {t: 50 for t, *_ in FIRMS}})
    save(site / "scorecards.json", scorecard.build(folder, at), "scorecards")
    return folder


def save(path: Path, body: dict, shape: str | None = None) -> None:
    if shape and (wrong := schema.errors(body, shape, most=3)):
        raise ValueError(f"{path.name} does not fit its schema: {wrong}")
    path.parent.mkdir(parents=True, exist_ok=True)
    part = path.with_suffix(".part")
    part.write_text(json.dumps(body, ensure_ascii=False, indent=1), encoding="utf-8")
    part.replace(path)


if __name__ == "__main__":
    print(build(Path(sys.argv[1])))
