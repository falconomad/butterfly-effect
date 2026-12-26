import pandas as pd

from globalintel.impact_check import compare, summary


def test_one_row_per_company_and_net_figures_left_out():
    cols = ["ticker", "event", "said_on", "amount_low", "amount_high", "period", "basis"]
    event = "2025 tariffs in force about Aug 2025"
    reported = pd.DataFrame([
        ["A", event, "2025-08-01", 1e6, 3e6, "FY2025", "gross before mitigation"],
        ["A", event, "2025-09-01", 9e6, 9e6, "FY2025", "unclear"],
        ["B", event, "2025-08-01", 5e6, 5e6, "FY2025", "net after mitigation"]], columns=cols)
    results = pd.DataFrame({"ticker": ["A", "B"], "profit_effect_low_usd": [-1e6, 0],
                            "profit_effect_central_usd": [-4e6, 0],
                            "profit_effect_high_usd": [-5e6, 0],
                            "profit_effect_central_pct_revenue": [-1.0, 0]})
    table = compare(reported, results)
    assert table["ticker"].tolist() == ["A"] and table["ratio"][0] == 2
    assert table["revenue"][0] == 400
    assert summary(table)["within 2x"] == 1
