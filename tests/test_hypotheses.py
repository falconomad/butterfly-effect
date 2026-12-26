import json

import numpy as np
import pandas as pd
import pytest

from globalintel import hypotheses as H


def test_t_distribution_against_printed_tables():
    assert H.t_cdf(0, 5) == pytest.approx(0.5)
    assert H.t_quantile(0.975, 10) == pytest.approx(2.2281, abs=1e-4)
    assert H.t_quantile(0.95, 30) == pytest.approx(1.6973, abs=1e-4)
    assert H.t_quantile(0.975, 1) == pytest.approx(12.706, abs=1e-3)
    assert H.t_cdf(-1.96, 1e6) == pytest.approx(0.025, abs=1e-4)


def test_holm():
    out = H.holm({"a": 0.01, "b": 0.04, "c": 0.03})
    assert out == pytest.approx({"a": 0.03, "c": 0.06, "b": 0.06})


def test_slope_matches_plain_formulas():
    rng = np.random.default_rng(0)
    x, z = rng.normal(size=(2, 60))
    y = 1 - 0.5 * x + z + rng.normal(size=60)
    controls = np.column_stack([np.ones(60), z])
    r = H.slope(y, x, controls, np.arange(60))
    full = np.column_stack([x, controls])
    b = np.linalg.lstsq(full, y, rcond=None)[0]
    e = y - full @ b
    inv = np.linalg.inv(full.T @ full)
    white = inv @ (full.T * e**2) @ full @ inv * 60 / 57
    assert r["effect"] == pytest.approx(b[0])
    # With one row per group, clustering is the usual robust error.
    assert r["se"] == pytest.approx(white[0, 0] ** 0.5)
    assert r["se_robust"] == pytest.approx(white[0, 0] ** 0.5)
    again = H.slope(y, x, np.column_stack([controls, z]), np.arange(60))  # a repeated control
    assert again["effect"] == pytest.approx(b[0])
    with pytest.raises(ValueError):
        H.slope(y, z, controls, np.arange(60))


def fake(rng, effect, n=240):
    sector = np.repeat(np.arange(6), n // 6)
    x = rng.gamma(1, 1, n) + sector
    return pd.DataFrame({"exposure": x, "outcome": effect * x - 2 * sector + rng.normal(size=n),
                         "sector": sector, "group": np.arange(n) // 4})


TEST = {"fixed_effects": "sector", "cluster": "group", "trim": 0.0}


def test_finds_a_planted_effect_and_is_quiet_without_one():
    rng = np.random.default_rng(1)
    r = H.estimate(fake(rng, -0.6), TEST, 300)
    assert r["effect"] == pytest.approx(-0.6, abs=0.2) and r["p"] < 0.01 and r["p_shuffled"] < 0.01
    # Exposure and outcome both differ by sector. Without an effect that must not count.
    p = [H.estimate(fake(rng, 0), TEST)["p"] for _ in range(300)]
    assert 0.02 < np.mean(np.array(p) < 0.05) < 0.09


def panel():
    row = {"end": "2017-12-31", "revenue": 100.0, "cost_tag": "GrossProfit", "operating_margin": 5.0}
    later = row | {"fiscal_year": 2019, "end": "2019-12-31"}
    return pd.DataFrame([
        row | {"ticker": "A", "fiscal_year": 2017, "gross_margin": 40.0},
        later | {"ticker": "A", "gross_margin": 37.0},
        row | {"ticker": "B", "fiscal_year": 2017, "gross_margin": 40.0},
        later | {"ticker": "B", "gross_margin": 60.0, "cost_tag": "CostOfRevenue"}])


def test_change_needs_the_same_definition_in_both_years():
    out = H.change(panel(), "gross_margin", 2017, 2019)
    assert out["ticker"].tolist() == ["A"] and out["outcome"].tolist() == [-3.0]
    assert len(H.change(panel(), "operating_margin", 2017, 2019)) == 2
    assert H.change(panel(), "gross_margin", 2017, 2019, "2020-01-01").empty


def test_fiscal_year_ends_from_april_to_march():
    assert [H.fiscal_year(d) for d in ("2017-12-31", "2018-02-03", "2018-03-31", "2018-04-30")
            ] == [2017, 2017, 2017, 2018]


def test_exposure_reads_results_and_what_if_files(tmp_path):
    column = "profit_effect_central_pct_revenue"
    (tmp_path / "a.csv").write_text(f"ticker,{column}\nNA,-2\n")
    (tmp_path / "b.json").write_text(json.dumps({"stocks": [{"ticker": "X", column: -3}]}))
    assert H.exposure(tmp_path / "a.csv").to_dict("records") == [{"ticker": "NA", "exposure": 2.0}]
    assert H.exposure(tmp_path / "b.json")["exposure"].tolist() == [3.0]


def test_trade_comparison_leaves_china_out_of_the_rest(tmp_path):
    def book(name, own, china, rest):
        rows = [(276, own), (156, china), (124, rest)]
        pd.DataFrame([{"t": 1, "i": i, "j": 842, "k": "10121", "v": v, "q": 1} for i, v in rows]
                     ).to_csv(tmp_path / name, index=False)
        return tmp_path / name
    a, b = book("a", 2000, 9000, 2000), book("b", 4000, 1500, 2000)
    rates = pd.Series({"010121": 0.25})
    germany = H.trade_frame(276, a, b, rates, 1000).iloc[0]
    assert germany["outcome"] == pytest.approx(np.log(2)) and germany["exposure"] == 0.25


def result(effect, low, placebo=0.0, shuffled=0.01):
    return {"effect": effect, "interval_90": [low, 0], "p_shuffled": shuffled,
            "placebo": [{"effect": placebo}]}


def test_verdicts():
    t = {"kind": "cross_section", "reject_if_above": -0.25}
    assert H.verdict(t, result(-1, -1.5), 0.01) == "tested-supported"
    assert H.verdict(t, result(-1, -1.5, placebo=-2), 0.01) == "inconclusive"
    assert H.verdict(t, result(0.1, -0.1), 0.6) == "tested-rejected"
    assert H.verdict(t, result(-0.3, -0.9), 0.2) == "inconclusive"
    few = {"kind": "reported_costs", "minimum_companies": 10}
    assert H.verdict(few, {"within_2x": 6, "n": 6}, None) == "inconclusive"
    assert H.verdict(few, {"within_2x": 1, "n": 6}, None) == "tested-rejected"


def plan(**change):
    return {k: "x" for k in ("id", "question", "claim", "about", "companies", "variables",
                             "examples", "controls", "would_reject")} | {"sources": []} | change


def test_plans_are_locked_and_runs_are_kept(tmp_path, monkeypatch):
    test = {"kind": "fake", "reject_if_above": -0.25}
    (tmp_path / "x.json").write_text(json.dumps(plan(test=test)))
    monkeypatch.setitem(H.RUNNERS, "fake", lambda t, d: result(-1, -1.5) | {"p": 0.01})
    with pytest.raises(SystemExit, match="not in the ledger"):
        H.run_all(tmp_path, set())
    held = {H.digest(plan(test=test))}
    H.run_all(tmp_path, held)
    H.run_all(tmp_path, held)
    page = H.page(tmp_path)["hypotheses"][0]
    assert page["runs"] == 2 and page["status"] == "tested-supported"
    (tmp_path / "x.json").write_text(json.dumps(plan(test=test | {"reject_if_above": -9})))
    with pytest.raises(SystemExit):
        H.run_all(tmp_path, held)


def test_stock_returns_from_2025_are_locked():
    with pytest.raises(ValueError, match="kept for the China study"):
        H.guard(plan(test={"outcome": {"variable": "stock_return", "to": 2025}}))
    with pytest.raises(ValueError):
        H.guard(plan(test={"outcome": {"variable": "stock_return"}}))
    H.guard(plan(test={"outcome": {"variable": "stock_return", "to": "2024-12-31"}}))


def test_the_registry_in_the_repository_is_valid():
    items = {h["id"]: h for h in H.read(H.ROOT / "hypotheses")}
    assert items["china-exposure-stock-reaction"]["known_status"] == "inconclusive"
    assert "—" not in json.dumps(list(items.values()), ensure_ascii=False)
