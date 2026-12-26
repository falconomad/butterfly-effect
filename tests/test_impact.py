import json

import numpy as np
import pandas as pd
import pytest

from globalintel import impact as im
from globalintel.impact import Company, Tables, evaluate


@pytest.fixture
def t():
    """Two commodities made by two industries: 331000 metal, 336000 cars. Dollars in millions.

    Cars (output 1000) use 100 of imported metal and 200 of home metal. Metal (output 400) uses 40
    of imported metal. The US imports 280 of metal, half from CN, and exports 50 of cars to CN.
    """
    trade = pd.DataFrame(
        [("720800", "CN", "331000", 140.0, 0.0), ("720800", "DE", "331000", 140.0, 0.0),
         ("870300", "CN", "336000", 0.0, 50.0), ("870300", "DE", "336000", 100.0, 0.0)],
        columns=["hs6", "country", "commodity", "imports", "exports"])
    return Tables(
        c=["331000", "336000"], j=["331000", "336000"],
        use=np.array([[40.0, 300.0], [0.0, 0.0]]), imported=np.array([[40.0, 100.0], [0.0, 0.0]]),
        make=np.array([[400.0, 0.0], [0.0, 1000.0]]), output=np.array([400.0, 1000.0]),
        consumer=np.array([0.0, 500.0]), consumer_imported=np.array([0.0, 100.0]),
        imports_total=np.array([280.0, 100.0]), exports_total=np.array([0.0, 50.0]), trade=trade)


def company(role="producer", code="336000", **more):
    base = {"revenue": 1e9, "cost": 6e8, "income": 1e8, "us_share": 1.0, "country_sales": {}}
    return Company("X", "X", segments=[(role, code, 1.0)], **(base | more))


def one(t, shock, who):
    frame, totals = evaluate(t, {"id": "e", "channels": [shock]}, [who])
    return frame.iloc[0], totals


DUTY = {"type": "import_duty", "countries": ["CN"], "hs": ["72"], "rate": 0.2}


def test_duty_by_hand(t):
    # 20% on half of metal imports: 10% on average. Cars: 100 / 1000 x 10% = 1% of revenue.
    # Metal: 40 / 400 x 10% = 1%; cars buy 0.2 of it per dollar: another 0.2% if all is passed on.
    row, totals = one(t, DUTY, company())
    assert totals["duty_usd"] == pytest.approx(28e6)
    assert row["profit_effect_low_pct_revenue"] == pytest.approx(-1.0)
    assert row["profit_effect_central_pct_revenue"] == pytest.approx(-1.1)
    assert row["profit_effect_high_pct_revenue"] == pytest.approx(-1.2)
    assert row["profit_effect_central_usd"] == pytest.approx(-11e6)
    assert row["profit_effect_central_pct_operating_income"] == pytest.approx(-11.0)
    assert row["evidence"] == "industry estimate"


def test_duty_on_every_user_adds_up_to_the_duty_paid(t):
    cost = im.duty_costs(t, [DUTY])
    other_uses = t.imports_total - t.imported.sum(axis=1)
    assert cost["direct"] @ t.output + cost["rate"] @ other_uses == pytest.approx(cost["duty"])


def test_unknown_us_share_gives_a_range_and_says_so(t):
    row, _ = one(t, DUTY, company(us_share=None))
    assert row["profit_effect_low_pct_revenue"] == pytest.approx(-0.5)
    assert row["profit_effect_high_pct_revenue"] == pytest.approx(-1.2)
    assert "US share" in row["note"]


def test_importer_and_reseller(t):
    shock = {"type": "import_duty", "countries": ["DE"], "bea": ["336"], "rate": 0.1}
    # Every imported car is German: 10%. Importer: 60% cost of sales x customs share x 10%.
    row, _ = one(t, shock, company("importer", revenue=1e8, cost=6e7))
    assert row["profit_effect_low_pct_revenue"] == pytest.approx(-3.0)
    assert row["profit_effect_high_pct_revenue"] == pytest.approx(-6.0)
    # Dealer: a fifth of cars bought by consumers are imported.
    row, _ = one(t, shock, company("reseller", "441000", revenue=1e8, cost=6e7))
    assert row["profit_effect_central_pct_revenue"] == pytest.approx(-0.9)


def test_sales_at_risk_prefers_the_filing(t):
    shock = {"type": "export_limit", "countries": ["CN"], "hs": ["87"], "share": 1.0}
    row, _ = one(t, shock, company(country_sales={"CN": 0.3}))
    assert row["sales_at_risk_central_usd"] == pytest.approx(3e8)
    assert row["evidence"] == "company filing"
    row, _ = one(t, shock, company())  # 50 of 1000 cars go to China
    assert row["sales_at_risk_low_pct_revenue"] == 0
    assert row["sales_at_risk_central_pct_revenue"] == pytest.approx(5.0)
    assert row["evidence"] == "industry estimate"
    row, _ = one(t, shock, company(code="331000", country_sales={"CN": 0.3}))
    assert row["sales_at_risk_high_pct_revenue"] == 0  # it makes none of the listed goods
    assert row["evidence"] == "no link found"


def test_price_rise_helps_makers_and_costs_users(t):
    shock = {"type": "input_price", "bea": ["331"], "change": 0.1}
    user, _ = one(t, shock, company())
    assert user["profit_effect_central_pct_revenue"] == pytest.approx(-3.0)
    maker, _ = one(t, shock, company(code="331000"))
    assert maker["profit_effect_central_pct_revenue"] == pytest.approx(10.0 - 1.0)


def test_missing_accounts_leave_dollars_empty(t):
    row, _ = one(t, DUTY, company(revenue=np.nan, cost=np.nan, income=np.nan))
    assert row["profit_effect_central_pct_revenue"] == pytest.approx(-1.1)
    assert np.isnan(row["profit_effect_central_usd"])
    assert np.isnan(row["profit_effect_central_pct_operating_income"])


def test_a_loss_maker_has_no_percent_of_income(t):
    row, _ = one(t, DUTY, company(income=-1e8))
    assert np.isnan(row["profit_effect_central_pct_operating_income"])


def test_codes():
    assert im.expand("331110-2, 3219*") == ["331110", "331111", "331112", "3219"]
    assert im.lookup("331210", {"3312": "331200", "33": "x"}) == "331200"
    rows = [("commodity", "naics"), ("7208100000", "331110"), ("7208200000", "332000")]
    weights = im.hs_weights(rows, {"3311": "A", "332": "B"})
    assert weights["720810"] == {"A": 1.0} and weights["7208"] == {"A": 0.5, "B": 0.5}


def test_every_ticker_gets_a_row(tmp_path):
    (tmp_path / "a.csv").write_text("ticker,company,revenue,cost_of_sales,operating_income\nA,Aa,5,3,1\n")
    (tmp_path / "m.csv").write_text("ticker,role,bea_code,weight\nA,producer,336000,2\nB,service,1,1\n")
    found = im.read_companies(tmp_path / "a.csv", tmp_path / "m.csv", None, None)
    assert [c.ticker for c in found] == ["A", "B"]
    assert found[0].segments == [("producer", "336000", 1.0)]
    assert "accounts missing" in found[1].note
    assert json.dumps(found[0].country_sales) == "{}"


def test_a_reported_import_share_replaces_the_average(t):
    shock = {"type": "import_duty", "countries": ["DE"], "bea": ["336"], "rate": 0.1}
    row, _ = one(t, shock, company("reseller", "441000", revenue=1e8, cost=6e7,
                                   imported=(0.4, 0.4, 0.4)))
    assert row["profit_effect_central_pct_revenue"] == pytest.approx(-1.8)  # 60% x 75% x 40% x 10%


def test_companies_cannot_import_more_than_the_country(t):
    shock = {"type": "import_duty", "countries": ["DE"], "bea": ["336"], "rate": 0.1}
    row, _ = one(t, shock, company("importer"))  # 450 implied, 100 actually imported
    assert row["profit_effect_central_usd"] == pytest.approx(-10e6)


def test_distributors_pass_duties_on_and_say_so(t):
    row, _ = one(t, DUTY, company("pass_through"))
    assert row["profit_effect_high_usd"] == 0 and "at cost" in row["note"]


def test_channels_add_up_and_exclusions_hold(t):
    more = {"type": "import_duty", "countries": ["*"], "exclude_countries": ["CN"], "hs": ["*"],
            "exclude_hs": ["87"], "rate_low": 0.1, "rate": 0.2, "rate_high": 0.3}
    assert im.duty_costs(t, [DUTY, more])["rate"][:, 0] == pytest.approx([0.15, 0.2, 0.25])
    assert im.duty_costs(t, [DUTY, more])["rate"][:, 1] == pytest.approx([0, 0, 0])


def test_protected_makers_do_not_pay_for_their_own_good(t):
    row, _ = one(t, DUTY, company(code="331000"))
    assert row["direct_cost_central_usd"] == pytest.approx(0)
    assert "possible gain" in row["note"]


def test_every_event_file_is_usable(t):
    from pathlib import Path
    for path in Path("shocks").glob("*.json"):
        event = json.loads(path.read_text())
        assert event["id"] == path.stem and event["sources"] and event["assumptions"]
        evaluate(t, event, [company()])
