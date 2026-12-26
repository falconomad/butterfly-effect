import json
from pathlib import Path

import numpy as np
import pytest
from test_impact import DUTY, LOSS, company, t  # noqa: F401  (t is a fixture)

from globalintel import impact as im
from globalintel import scenarios as sc
from globalintel import transmission as tr
from globalintel import whatif as wi


def scenario(**more):
    def case(name, channels):
        return {"id": name, "title": f"If it {name}", "horizon": "a year", "needs": ["a"],
                "evidence_for": ["b"], "invalidated_by": ["c"], "channels": channels}

    return {"id": "s", "title": "Metal", "summary": "Text.", "impact_id": None,
            "as_of": "2026-12-26", "sources": [{"url": "https://a.gov/x", "what it shows": "y"}],
            "assumptions": ["z"], "alternative_explanations": ["w"],
            "cases": [case("resolves", []), case("continues", [{"use": "e", "level": "central"}]),
                      case("escalates", [{"use": "e", "set": {"rate": 0.4}}])]} | more


@pytest.fixture
def folders(tmp_path):
    (tmp_path / "shocks").mkdir()
    (tmp_path / "cases").mkdir()
    (tmp_path / "shocks/e.json").write_text(json.dumps({"id": "e", "channels": [
        DUTY | {"rate_low": 0.1, "rate_high": 0.3}]}))
    (tmp_path / "cases/s.json").write_text(json.dumps(scenario()))
    return tmp_path


def test_cases_reuse_the_event_file(folders):
    found = sc.read_scenarios(folders / "cases", folders / "shocks")[0]["cases"]
    assert found[0]["channels"] == []
    assert found[1]["channels"][0]["rate"] == 0.2 and "rate_low" not in found[1]["channels"][0]
    assert found[2]["channels"][0]["rate"] == 0.4 and found[2]["channels"][0]["rate_low"] == 0.1


def test_bad_cases_are_refused():
    with pytest.raises(ValueError, match="probabilities"):
        sc.check(scenario(summary="The probability is high."))
    bad = scenario()
    bad["cases"][1]["title"] = "It goes on"
    with pytest.raises(ValueError, match="start with 'If'"):
        sc.check(bad)
    bad = scenario()
    bad["cases"][1]["invalidated_by"] = []
    with pytest.raises(ValueError, match="invalidated_by"):
        sc.check(bad)


def test_numbers_per_case(t, folders):  # noqa: F811
    held = sc.read_scenarios(folders / "cases", folders / "shocks")
    out = sc.build(t, [company()], held, {"X": ["X", "Cars", 1000, "", 0]}, folders)
    cases = out[0]["cases"]
    assert [c["evidence_class"] for c in cases] == ["scenario"] * 3
    assert cases[0]["totals"] == {"cost": [0, 0, 0], "gain": [0, 0, 0], "sales": [0, 0, 0]}
    assert cases[0]["top_profit"] == []
    assert cases[1]["top_profit"] == [["X", -10, -11, -12]]
    page = json.loads((folders / cases[1]["file"]).read_text())
    assert page["status"] == "Scenario" and page["rows"][0][3][0] == [-10, -11, -12]


def test_the_scenario_files_are_usable():
    found = sc.read_scenarios(Path("scenarios"), Path("shocks"))
    assert len(found) >= 6
    for s in found:
        assert all(c["type"] in im.KINDS for case in s["cases"] for c in case["channels"])
        assert "—" not in json.dumps(s, ensure_ascii=False)


def edges(found, a, b):
    return {(e["from"], e["to"], e["effect"]): e["usd_m"] for e in found["edges"]
            if e["from"].startswith(a) and e["to"].startswith(b)}


def test_steps_of_a_duty_by_hand(t):  # noqa: F811
    event = {"id": "e", "title": "E", "status": "in force", "channels": [DUTY],
             "sources": [{"url": "https://www.cbp.gov/x"}]}
    found = tr.trace(t, event, [company()], 1.0)
    # 20% on 140 of metal is 28. Car makers take 100 of the 280 imported, metal makers 40.
    assert edges(found, "event", "country") == {("event:e", "country:CN", "direct"): 28.0}
    assert edges(found, "country", "goods") == {("country:CN", "goods:331000", "direct"): 28.0}
    assert edges(found, "goods", "industry") == {
        ("goods:331000", "industry:336000", "direct"): 10.0,
        ("goods:331000", "industry:331000", "direct"): 4.0}
    # Metal makers' 4 on 400 of output is 1%; car makers buy 200 of it; half is passed on.
    assert edges(found, "industry:331000", "industry") == {
        ("industry:331000", "industry:336000", "indirect"): 1.0}
    assert edges(found, "industry", "company") == {
        ("industry:336000", "company:X", "direct"): 10.0,
        ("industry:336000", "company:X", "indirect"): 1.0}
    kinds = {(e["effect"], e["evidence_class"]) for e in found["edges"]}
    assert ("direct", "fact") in kinds and ("speculative", "hypothesis") in kinds
    assert all(e["usd_m"] is None for e in found["edges"] if e["effect"] == "speculative")


def test_company_edges_match_the_engine(t):  # noqa: F811
    for channel in (DUTY, LOSS, {"type": "input_price", "bea": ["331"], "change": 0.1},
                    {"type": "export_limit", "countries": ["CN"], "hs": ["87"], "share": 1.0}):
        event = {"id": "e", "channels": [channel], "sources": []}
        frame, _ = im.evaluate(t, event, [company()])
        total = sum(edges(tr.trace(t, event, [company()], 1.0), "", "company").values())
        row = frame.iloc[0]
        wanted = abs(row["profit_effect_central_usd"]) + row["sales_at_risk_central_usd"]
        assert total == pytest.approx(wanted / 1e6, rel=0.01)


def test_conditions_fit_the_channel():
    held = tr.read_mechanisms(Path("data/mechanisms.csv"))
    assert {k for m in held for k in m["channels"].split(";")} == set(im.KINDS)
    assert len(tr.conditions(held, ["freight"])) == 1
    assert all(m["source_url"].startswith("https://") and m["opened_on"] for m in held)


def test_goods_groups_cover_every_code_once():
    codes = [f"{c:02}{x:02}" for c in range(1, 100) for x in range(100) if c != 77]
    column = im.pd.Series(codes)
    hits = sum(im.starts(column, hs).astype(int) * ~im.starts(column, without)
               for _, hs, without in wi.GOODS.values())
    assert set(hits) == {1}, sorted({c[:2] for c, n in zip(codes, hits, strict=True) if n != 1})


def test_what_if_adds_up_to_the_engine(t):  # noqa: F811
    goods = {"metal": ("Metal", ["72"], []), "cars": ("Cars", ["87"], [])}
    step = {"metal": ("Metal", "+10%", [{"type": "input_price", "bea": ["331"], "change": 0.1}],
                      "profit")}
    found = wi.build(t, [company()], {"CN": "China", "DE": "Germany"}, goods, step)
    mine = found["companies"]["X"]
    both = sum(mine["duty"][p * 2] for p in range(2))  # metal from both countries
    frame, _ = im.evaluate(t, {"id": "x", "channels": [
        {"type": "import_duty", "countries": ["*"], "hs": ["72"], "rate": 0.1}]}, [company()])
    assert both == pytest.approx(frame.loc[0, "profit_effect_central_usd"] / 1e6, abs=0.02)
    assert mine["duty"][0] == pytest.approx(-5.5) and mine["steps"] == [[-30, -30, -30]]
    assert mine["range"][0][0] == pytest.approx(5 / 5.5, abs=0.001)
    assert np.isfinite(found["range_error"]["largest"])
