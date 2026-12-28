import json

import pandas as pd
import pytest

from globalintel import impact_page as ip


def row(ticker, effect=(0, 0, 0), sales=(0, 0, 0), revenue=1e9, **extra):
    out = {"event": "e", "ticker": ticker, "company": ticker, "direct_cost_central_usd": 0,
           "supplier_cost_central_usd": 0, "gain_central_usd": 0, "evidence": "industry estimate",
           "note": None}
    for name, e, s in zip(ip.LEVELS, effect, sales, strict=True):
        out |= {f"profit_effect_{name}_usd": e, f"profit_effect_{name}_pct_revenue": 100 * e / revenue,
                f"profit_effect_{name}_pct_operating_income": 1000 * e / revenue,
                f"sales_at_risk_{name}_usd": s, f"sales_at_risk_{name}_pct_revenue": 100 * s / revenue}
    return out | extra


@pytest.fixture
def folder(tmp_path):
    for name in ("results", "shocks"):
        (tmp_path / name).mkdir()
    pd.DataFrame({"Symbol": ["AA", "NA", "CC"], "Security": ["Alpha", "Nah <b>", "Cee"],
                  "GICS Sector": ["Energy", "Energy", "Utilities"]}).to_csv(
        tmp_path / "members.csv", index=False)
    pd.DataFrame({"ticker": ["AA", "NA", "CC"], "revenue": [1e9, 1e9, None],
                  "operating_income": [1e8, -5, None],
                  "fiscal_year_end": ["2025-12-31", "2025-12-31", None]}).to_csv(
        tmp_path / "accounts.csv", index=False)
    blank = {f"profit_effect_{x}_usd": None for x in ip.LEVELS} | {
        f"sales_at_risk_{x}_usd": None for x in ip.LEVELS} | {
        f"profit_effect_{x}_pct_operating_income": None for x in ip.LEVELS} | {
        f"profit_effect_{x}_pct_revenue": -0.3 for x in ip.LEVELS} | {
        "direct_cost_central_pct_revenue": 0.2, "supplier_cost_central_pct_revenue": 0.1,
        "gain_central_pct_revenue": 0}
    pd.DataFrame([
        row("AA", (-1e6, -2e6, -4e6), direct_cost_central_usd=1.5e6, supplier_cost_central_usd=5e5,
            note="China share of sales from the 2023 filing; "
                 "US share of the business not known: range used"),
        row("NA", (1e6, 3e6, 5e6), gain_central_usd=3e6),
        row("CC", **blank),
    ]).to_csv(tmp_path / "results" / "duty.csv", index=False)
    (tmp_path / "shocks" / "duty.json").write_text(json.dumps({
        "title": "A </script> duty", "summary": "One. Two.", "status": "in force",
        "first_public": "2026-03-12", "as_of": "2026-12-26", "assumptions": ["HS lists."],
        "sources": [{"url": "https://www.example.gov/x", "what it shows": "Rate"},
                    {"url": "javascript:alert(1)", "what it shows": "Bad"}],
        "channels": [{"type": "import_duty"}]}))
    return tmp_path


def build(folder):
    return ip.build(folder / "results", folder / "out", folder / "shocks",
                    folder / "members.csv", folder / "accounts.csv")


def test_event_file(folder):
    build(folder)
    data = json.loads((folder / "out/data/duty.json").read_text())
    assert data["totals"] == {"cost": [-1, -2, -4], "gain": [1, 3, 5], "sales": [0, 0, 0]}
    assert data["sectors"] == [["Energy", [-1, -2, -4], [1, 3, 5], [0, 0, 0]]]
    rows = {r[0]: r for r in data["rows"]}
    assert set(rows) == {"AA", "NA", "CC"}  # the ticker NA is not a missing value
    assert rows["AA"][3] == [[-1, -2, -4], [-0.1, -0.2, -0.4], [-1, -2, -4], [1.5, 0.5, 0]]
    # The China note does not matter for a duty, the US share does.
    assert [data["notes"][i][:14] for i in rows["AA"][2]] == ["We do not know"]
    # No accounts: percent only, and not in the total.
    assert rows["CC"][3] == [0, [-0.3, -0.3, -0.3], 0, [0.2, 0.1, 0]] and data["no_dollars"] == 1
    assert [s[0] for s in data["sources"]] == ["https://www.example.gov/x", ""]
    assert [w[0] for w in data["words"]] == ["HS"]


def test_picks_up_and_drops_events(folder, capsys):
    pd.DataFrame([row("AA", sales=(0, 2e6, 3e6)), row("NA"), row("CC")]).to_csv(
        folder / "results" / "new-event.csv", index=False)
    events = build(folder)
    assert [e["id"] for e in events] == ["duty", "new-event"]
    assert events[1]["title"] == "New event" and events[1]["totals"]["sales"] == [0, 2, 3]
    assert "no description" in capsys.readouterr().err
    other = folder / "out/data/other.json"
    other.write_text("[]")
    (folder / "results/new-event.csv").unlink()
    build(folder)
    assert not (folder / "out/data/new-event.json").exists() and other.exists()


def test_page_is_self_contained_and_plain(folder):
    build(folder)
    page = (folder / "out/index.html").read_text()
    assert page.count("</script>") == 2  # a title cannot end the data block
    assert "src=" not in page and "@import" not in page and "http" not in ip.CSS + ip.JS
    assert '<meta name="claude:search"' in page and "not a forecast of share prices" in page
    assert not {"—", "–"} & set(page)
    for name in ("BEA", "BACI", "Etalab Open Licence 2.0", "Census", "SEC"):
        assert name in page


def test_unknown_status_and_broken_file(folder):
    frame = pd.DataFrame([row("AA")])
    assert ip.event_data(frame, {"status": "in court"}, {}, "x")["status"] == "In court"
    unsigned = {"status": "becomes law without signature", "law_on": "2027-01-01"}
    told = ip.event_data(frame, unsigned, {}, "x")
    assert told["status"] == "Becomes law on 1 Jan 2027 without signature"  # so not "In force"
    assert "not in force yet" in told["meaning"]
    (folder / "results" / "half.csv").write_text("event,ticker\nx,AA\n")
    with pytest.raises(ValueError, match="half.csv"):
        build(folder)
