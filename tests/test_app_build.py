import json

import pandas as pd
import pytest

from globalintel import app_build
from globalintel import impact_page as ip


def effect(ticker, usd, revenue=1e9):
    out = {"event": "duty", "ticker": ticker, "company": ticker, "direct_cost_central_usd": -usd,
           "supplier_cost_central_usd": 0, "gain_central_usd": 0, "evidence": "industry estimate"}
    for level in ip.LEVELS:
        out |= {f"profit_effect_{level}_usd": usd,
                f"profit_effect_{level}_pct_revenue": 100 * usd / revenue,
                f"profit_effect_{level}_pct_operating_income": 1000 * usd / revenue,
                f"sales_at_risk_{level}_usd": 0, f"sales_at_risk_{level}_pct_revenue": 0}
    return out


@pytest.fixture
def data(tmp_path):
    for name in ("results", "live/site", "live/drafts/published"):
        (tmp_path / name).mkdir(parents=True)
    pd.DataFrame({"Symbol": ["AA", "BB"], "Security": ["Alpha <b>", "Beta"],
                  "GICS Sector": ["Energy", "Utilities"]}).to_csv(
        tmp_path / "members.csv", index=False)
    pd.DataFrame({"ticker": ["AA", "BB"], "revenue": [1e9, 1e9], "operating_income": [1e8, 1e8],
                  "fiscal_year_end": ["2025-12-31"] * 2}).to_csv(
        tmp_path / "accounts.csv", index=False)
    pd.DataFrame([effect("AA", -5e6), effect("BB", 0)]).to_csv(
        tmp_path / "results/duty.csv", index=False)
    (tmp_path / "live/drafts/published/duty.json").write_text(json.dumps({
        "title": "A duty", "summary": "One.", "status": "in force", "first_public": "2026-03-12",
        "as_of": "2026-12-26", "assumptions": [], "sources": [], "channels": []}))
    save(tmp_path, "events", {"generated_at": "2026-12-26T10:00:00Z", "events": [
        {"event_id": "ev-1", "title": "<img onerror=x>", "impact_id": "duty", "countries": ["CN"],
         "sources": [{"url": "javascript:alert(1)", "publisher": "p"}]},
        {"event_id": "ev-2", "title": "No numbers", "impact_id": "other"},
        {"event_id": "../../bad", "title": "Bad name"}, "not an event"]})
    return tmp_path


def save(folder, name, body):
    text = body if isinstance(body, str) else json.dumps(body)
    (folder / f"live/site/{name}.json").write_text(text)


def build(folder):
    out = app_build.build(folder / "live", folder / "results", folder / "out",
                          folder / "members.csv", folder / "accounts.csv")
    return out, json.loads((folder / "out/data/today.json").read_text())


def packed(folder):
    """Every small file, taken out of the packs the way the page does it."""
    root = folder / "out/data"
    packs = json.loads((root / "packs.json").read_text())
    return {k: json.loads((root / f"pack-{n}.json").read_text())[k] for k, n in packs.items()}


def test_events_are_split_and_linked(data):
    _, today = build(data)
    events = [dict(zip(today["event_fields"], e, strict=True)) for e in today["events"]]
    assert [e["id"] for e in events] == ["ev-1", "ev-2"]
    assert [e["impact_id"] for e in events] == ["duty", None]  # only events that have numbers
    full = packed(data)[f"events/{events[0]['file']}"]["ev-1"]
    assert full["title"] == "<img onerror=x>"  # the page shows it as text
    assert "javascript:" not in json.dumps(full["sources"])


def test_numbers_reach_the_event_and_the_company(data):
    _, today = build(data)
    assert today["impacts"][0]["totals"]["cost"] == [-5, -5, -5]
    names = json.loads((data / "out/data/names.json").read_text())
    assert set(names) == {"AA", "BB"}
    files = [body for name, body in packed(data).items() if name.startswith("companies/")]
    firms = {k: v for body in files for k, v in body.items()}
    assert [i[0] for i in firms["AA"]["impacts"]] == ["duty"]


def test_missing_and_damaged_files_do_not_stop_the_build(data):
    save(data, "relations", "{broken")
    out, today = build(data)
    assert today["files"]["events"]["status"] == "ok"
    assert today["files"]["relations"]["status"] == "unreadable"
    assert today["files"]["whatif"]["status"] == "missing"
    assert {"index.html", "app.js", "app.css", "world.json"} <= set(out.sizes)


def test_old_files_go_away(data):
    build(data)
    old = data / "out/data/events/99.json"
    old.parent.mkdir(exist_ok=True)
    old.write_text("{}")
    build(data)
    assert not old.exists()


def test_the_page_loads_no_foreign_script():
    page = (app_build.HERE / "app/index.html").read_text()
    code = (app_build.HERE / "app/app.js").read_text()
    assert 'src="http' not in page and "claude:search" in page
    assert "innerHTML" not in code and "\u2014" not in code + page
