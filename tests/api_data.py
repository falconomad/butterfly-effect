"""A small invented DATA folder for the tests of the scorecard and the API.

No company, event or number here is real. NOW is noon, the engine ran an hour before.
"""

import json
from datetime import UTC, datetime
from pathlib import Path

from globalintel import schema, scorecard
from globalintel.ledger import Ledger

NOW = datetime(2026, 12, 26, 12, tzinfo=UTC)
MADE = "2026-12-26T11:00:00+00:00"
FUEL, EXPORT, NEXT, OLD = "fuel-shock", "chip-limit", "duty-next", "old-duty"
SECTORS = {"AIRX": "Industrials", "OILX": "Energy", "REFX": "Energy", "SOFX": "Technology",
           "HLDX": "Financials", "CHPX": "Technology", "SHPX": "Industrials"}
EVIDENCE = [["Company filing", "It states its fuel bill."], ["Industry estimate", "An average."],
            ["No link found", ""]]
NOTES = ["We have not assigned it to an industry."]


def source(name, official=False):
    return {"url": f"https://example.test/{name}", "publisher": f"Paper {name}", "title": name,
            "published_at": "2026-12-24", "retrieved_at": MADE, "official": official,
            "language": "en"}


def news(name, title, category="conflict", countries=(), severity=0.5, **more):
    return {"event_id": name, "title": title, "category": category, "summary": title,
            "evidence_class": "reported", "countries": list(countries), "actors": [],
            "organisations": [], "companies": [], "location": None, "first_seen": MADE,
            "first_public": "2026-12-24", "latest_development": "2026-12-25",
            "verification": "corroborated", "status": "new",
            "dimensions": {"severity": severity, "novelty": None, "escalation": None,
                           "credibility": 1, "uncertainty": 0.2, "economic_significance": severity},
            "history": [{"at": "2026-12-24", "kind": "new_event", "title": title,
                         "sources": [source(name) | {"title": title}]}],
            "independent_sources": 3, "languages": ["en"], "related": [], "impact_id": None,
            "sources": [source(name) | {"title": title}]} | more


def effect(net_m, revenue_m, split):
    """Profit effect as the engine writes it: millions, % of sales, % of operating income, parts."""
    ends = [net_m / 2, net_m, net_m * 2]
    return [ends, [100 * v / revenue_m for v in ends], [1000 * v / revenue_m for v in ends], split]


def measure(name, title, status, rows, first="2026-12-01"):
    """`rows` holds the companies with a figure. All others get "no link found"."""
    full = [[t, *rows.get(t, (2, [0] if t == "HLDX" else [], 0, 0))] for t in SECTORS]
    sectors = []
    for sector in sorted(set(SECTORS.values())):
        cost, gain, lost = 0, 0, 0
        for ticker, _, _, change, risk in full:
            if SECTORS[ticker] == sector:
                cost -= sum(change[3][:2]) if change else 0
                gain += change[3][2] if change else 0
                lost += risk[0][1] if risk else 0
        sectors.append([sector, *([v / 2, v, v * 2] for v in (cost, gain, lost))])
    totals = {k: [sum(s[i][n] for s in sectors) for n in range(3)]
              for i, k in enumerate(("cost", "gain", "sales"), 1)}
    return {"id": name, "title": title, "status": status, "order": 0, "meaning": "",
            "first": first, "date": first, "checked": first, "summary": title, "own": "Own costs",
            "totals": totals, "sectors": sectors, "no_dollars": 0, "evidence": EVIDENCE,
            "notes": NOTES, "assumptions": ["One year"], "words": [], "rows": full,
            "sources": [["https://x.example.gov/a", "Agency", "Notice"],
                        ["https://example.test/b", "Paper", "Report"]]}


def measures():
    return {
        FUEL: ("input_price", measure(FUEL, "Fuel price shock", "In force", {
            "AIRX": (0, [], effect(-1000, 50e3, [900, 100, 0]), 0),       # 2% of sales, bad
            "OILX": (0, [], effect(2000, 50e3, [0, 0, 2000]), 0),         # 4% of sales, good
            "REFX": (1, [], effect(-50, 50e3, [600, 0, 550]), 0),         # both sides
            "SOFX": (1, [], effect(-0.1, 20e3, [0.1, 0, 0]), 0)})),       # below the floor
        EXPORT: ("export_limit", measure(EXPORT, "Limit on chip exports", "In force", {
            "CHPX": (0, [], 0, [[500, 1000, 2000], [2.5, 5, 10]])})),
        NEXT: ("import_duty", measure(NEXT, "Proposed duty", "Proposed", {
            "AIRX": (1, [], effect(-500, 50e3, [500, 0, 0]), 0)})),
        OLD: ("import_duty", measure(OLD, "Old duty", "Ended", {
            "AIRX": (1, [], effect(-900, 50e3, [900, 0, 0]), 0)}))}


def companies():
    def firm(ticker, name, revenue=50e9, **more):
        return {"ticker": ticker, "name": name, "sector": SECTORS[ticker], "accounts": {
            "revenue": revenue, "cost_of_sales": revenue * 0.6, "operating_income": revenue / 10,
            "net_income": None, "as_of": "2025-12-31"}} | more
    return [
        firm("AIRX", "Invented Airline", energy={"share_of_output": {"refined fuels": 0.2}}),
        firm("OILX", "Invented Oil"), firm("REFX", "Invented Refiner"),
        firm("SOFX", "Invented Software", 20e9),
        {"ticker": "HLDX", "name": "Invented Holding", "sector": "Financials"},
        firm("CHPX", "Invented Chips", 20e9, sales_in=[{"country": "CN", "share": 0.4}]),
        firm("SHPX", "Invented Shop", sales_in=[{"country": "DE", "share": 0.3}])]


def link(start, end, kind, **more):
    return {"from": start, "to": end, "kind": kind, "link": "confirmed_direct",
            "confidence": "high", "as_of": "2025-12-31", "valid_from": None,
            "quote": f"{start} names {end}.", "sources": [source("filing", True)]} | more


def links():
    return [link("OILX", "commodity:crude_oil", "makes_commodity", share=0.8),
            link("CHPX", "country:CN", "sells_in", share=0.4),
            link("AIRX", "country:DE", "plant_in", status="not named again"),
            link("SOFX", "CHPX", "supplier", confidence="medium")]


NEWS = (
    news("ev-strait", "Strait closed to tankers", "resource_disruption", ["QA"], 0.9,
         impact_id=FUEL, companies=["AIRX"]),
    news("ev-china", "China port hit by massive explosion nationwide", "disaster", ["CN"], 0.8),
    news("ev-rumour", "Talks go on in Brazil", "diplomacy", ["BR"], 0.2, companies=["SOFX"],
         verification="single_source", status="developing", latest_development="2026-12-10"))


def graph():
    root = f"event:{FUEL}"

    def node(name, kind, value=1000.0):
        return {"id": name, "kind": kind, "name": name.partition(":")[2], "usd_m": value}

    def edge(start, end, value, how="direct", measure="cost", proof="inference"):
        return {"from": start, "to": end, "usd_m": value, "effect": how, "measure": measure,
                "evidence_class": proof}
    return {"event_id": FUEL, "title": "Fuel price shock", "scenario": False,
            "channels": ["input_price"], "nodes": [
                node(root, "event"), node("goods:fuel", "goods"), node("industry:air", "industry"),
                node("company:AIRX", "company"), node("further:fares", "further", None)],
            "edges": [edge(root, "goods:fuel", 1000.0), edge("goods:fuel", "industry:air", 1000.0),
                      edge("industry:air", "company:AIRX", 900.0, proof="fact"),
                      edge("company:AIRX", "further:fares", None, "speculative", "not estimated",
                           "hypothesis")],
            "not_shown": {"company": {"count": 2, "usd_m": 2050.0}}, "conditions": []}


def write(path, body, shape=None):
    if shape:
        assert schema.errors(body, shape) == [], path
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(body))


def make(folder, events=NEWS, *, score=True, now=NOW, firms=None, ties=None):
    """Writes the folder and, unless told not to, builds the scorecards with the real code."""
    folder, site = Path(folder), Path(folder) / "site"
    write(site / "events.json", {"generated_at": MADE, "moved": {"ev-merged": "ev-china"},
                                 "events": list(events)}, "events")
    write(site / "companies.json", {"generated_at": MADE, "companies": firms or companies()},
          "companies")
    write(site / "links.json", {"generated_at": MADE, "links": links() if ties is None else ties},
          "links")
    write(site / "channels.json", {"built_at": MADE, "unit": "", "events": [graph()]}, "channels")
    made = measures()
    for name, (channel, body) in made.items():
        write(site / "impacts" / f"{name}.json", body, "impact")
        write(folder / "shocks" / f"{name}.json", {
            "id": name, "title": body["title"], "status": body["status"].lower(),
            "as_of": "2026-12-20", "channels": [{"type": channel}]})
    write(site / "impacts.json", {"generated_at": MADE, "model_version": "test", "impacts": [
        {"impact_id": n, "title": b["title"], "status": b["status"], "first": b["first"],
         "summary": b["summary"], "totals": b["totals"], "sources": b["sources"],
         "companies": len(b["rows"]), "file": f"impacts/{n}.json"}
        for n, (_, b) in made.items()]}, "impacts")
    write(site / "storylines.json", {"generated_at": MADE, "storylines": [{
        "storyline_id": "line-dispute-cn-us", "title": "US and China: trade", "kind": "dispute",
        "countries": ["US", "CN"], "first_seen": MADE, "latest_development": MADE, "independent_sources": 5,
        "events": ["ev-china"], "developments": [{"at": MADE, "title": "Talks begin", "publisher": "example.org",
        "url": "https://example.org/a", "part": "Talks and diplomacy", "speaker": None, "event_id": "ev-china",
        "sources": 5}]}]})
    write(site / "freshness.json", {"generated_at": MADE, "status": "attention", "alarms": ["in English: 3"],
        "steps": [{"step": "collected", "at": MADE, "age_hours": 1.0}],
        "reports": [{"what": "in English", "last_day": 3, "usual": 100, "low": True}],
        "sources": [{"name": "Fed", "status": "ok", "last_success": MADE, "expected_every_hours": 36,
                     "seen": 3, "newest_item": MADE}]})
    write(site / "health.json", {
        "schema_version": "v1", "generated_at": MADE, "model_version": "test", "package": "0",
        "commit": None, "changed_since_commit": None, "python": "3", "status": "ok",
        "problems": [], "collected_at": MADE, "sources": [], "failures": [], "files": [],
        "steps": [], "runs": [], "documents": {}, "evaluation": [], "missing": []}, "health")
    if not (folder / "ledger.jsonl").exists():
        record = Ledger(folder / "ledger.jsonl")
        for at, cost in (("2026-12-24T11:00:00+00:00", 700e6), (MADE, 1000e6)):
            record.append("freeze", {"event_id": FUEL, "engine": {"commit": "abc"}, "stocks": {
                "AIRX": {"cost_usd": [cost / 2, cost, cost * 2]}}}, at)
    if score:
        scorecard.build(folder, now)
    return folder


def change(folder, part, **new):
    """Replaces fields of one file."""
    path = Path(folder) / "site" / f"{part}.json"
    write(path, json.loads(path.read_text()) | new)
