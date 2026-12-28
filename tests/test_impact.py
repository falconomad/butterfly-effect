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


def test_a_stated_share_is_not_spread_over_the_industry(t):
    shock = {"type": "export_limit", "countries": ["CN"], "hs": ["87"], "stated_share": {"X": 0.02},
             "share_low": 0.0, "share": 0.5, "share_high": 1.0}
    row, _ = one(t, shock, company(country_sales={"CN": 0.3}))
    assert [row[f"sales_at_risk_{n}_pct_revenue"] for n in im.LEVELS] == pytest.approx([0, 1, 2])
    assert row["evidence"] == "company filing"
    row, _ = one(t, shock | {"stated_share": {"Y": 0.02}}, company(country_sales={"CN": 0.3}))
    assert row["sales_at_risk_high_pct_revenue"] == 0 and row["evidence"] == "no link found"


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
        assert ("law_on" in event) == (event["status"] == "becomes law without signature")


def test_freight_counts_only_what_comes_by_sea(t):
    ship = {"type": "freight", "countries": ["CN"], "hs": ["72"], "rate": 0.2}
    as_duty, paid = one(t, DUTY, company())
    row, totals = one(t, ship, company())
    assert row["profit_effect_central_usd"] == as_duty["profit_effect_central_usd"]
    assert totals["duty_usd"] == 0 and totals["freight_usd"] == paid["duty_usd"]
    half, _ = one(t, ship | {"sea_share": {"*": 1.0, "72": 0.5}}, company())
    assert half["profit_effect_central_usd"] == pytest.approx(-5.5e6)
    # Cars are on the list of goods that do not travel in containers.
    cars = {"type": "freight", "countries": ["DE"], "hs": ["*"], "rate": 0.1}
    assert im.duty_costs(t, [cars])["rate"][:, 1] == pytest.approx([0, 0, 0])


LOSS = {"type": "supply_loss", "countries": ["CN"], "bea": ["331"], "share": 1.0, "months": 6,
        "users": ["336"]}


def test_supply_loss_by_hand(t):
    # Half of metal imports are lost for 6 months less stocks of 3, 1.5 and 0.5 months. A third of
    # the metal that car makers use is imported. Mild case: half of the output can still be made.
    row, _ = one(t, LOSS, company())
    third = 100 * 0.5 / 3
    assert row["sales_at_risk_low_pct_revenue"] == pytest.approx(third * 3 / 12 * 0.5)
    assert row["sales_at_risk_central_pct_revenue"] == pytest.approx(third * 4.5 / 12)
    assert row["sales_at_risk_high_pct_revenue"] == pytest.approx(third * 5.5 / 12)
    assert row["profit_effect_central_usd"] == 0
    half, _ = one(t, LOSS | {"substitution": 0.5}, company())
    assert half["sales_at_risk_central_pct_revenue"] == pytest.approx(third * 4.5 / 24)
    none, _ = one(t, LOSS | {"months": 0.5}, company())
    assert none["sales_at_risk_high_pct_revenue"] == 0  # stocks last longer


def test_makers_and_industries_not_named_do_not_stop(t):
    maker, _ = one(t, LOSS | {"users": ["33"]}, company(code="331000"))
    assert maker["sales_at_risk_high_pct_revenue"] == 0
    other, _ = one(t, LOSS | {"users": ["111"]}, company())
    assert other["evidence"] == "no link found"
    soft, _ = one(t, LOSS | {"users": [], "soft_users": ["336"]}, company())
    assert soft["sales_at_risk_central_pct_revenue"] == pytest.approx(0.1 * 100 * 0.5 / 3 * 4.5 / 12)


def test_supply_loss_of_a_product_made_there(t):
    # By trade data half of the imported metal is Chinese; a link says more; the file is exact.
    row, _ = one(t, LOSS, company("importer", "331000"))
    assert row["sales_at_risk_central_pct_revenue"] == pytest.approx(50 * 4.5 / 12)
    row, _ = one(t, LOSS, company("importer", "331000", made_in={"CN": im.MADE_THERE}))
    assert row["sales_at_risk_central_pct_revenue"] == pytest.approx(75 * 4.5 / 12)
    assert row["evidence"] == "company link"
    row, _ = one(t, LOSS | {"made_there": {"X": [0.8, 0.9, 1.0]}}, company("importer", "331000"))
    assert row["sales_at_risk_central_pct_revenue"] == pytest.approx(90 * 4.5 / 12)
    # A car put together abroad: 60% of the world's metal is missing.
    row, _ = one(t, LOSS | {"world_share": 0.6}, company("importer"))
    assert row["sales_at_risk_central_pct_revenue"] == pytest.approx(60 * 4.5 / 12)


def test_a_supplier_that_is_short_stops_its_customers(t):
    # Now cars need home metal, and metal makers need an imported ore (336000 stands in for it).
    t2 = Tables(c=t.c, j=t.j, use=np.array([[0.0, 200.0], [40.0, 0.0]]),
                imported=np.array([[0.0, 0.0], [40.0, 0.0]]), make=t.make, output=t.output,
                consumer=t.consumer, consumer_imported=t.consumer_imported,
                imports_total=t.imports_total, exports_total=t.exports_total, trade=t.trade)
    shock = {"type": "supply_loss", "countries": ["DE"], "bea": ["336"], "share": 0.5, "months": 12,
             "cover_months": 0, "users": ["33"]}
    loss = im.supply_loss(t2, shock)
    assert loss["first"][1, 0] == pytest.approx(0.5)  # metal makers lose half of their input
    assert loss["second"][:, 1] == pytest.approx([0.0, 0.25, 0.5])  # half of it, then all


def test_interest_by_hand(t):
    shock = {"type": "interest_rate", "change": 0.01}
    debt = {"total": 1e8, "due_1y": 4e7, "bank": False}
    row, _ = one(t, shock, company(debt=debt))
    assert row["profit_effect_low_usd"] == pytest.approx(-0.2e6)  # half a year on 40
    assert row["profit_effect_central_usd"] == pytest.approx(-(0.4e6 + 0.03e6))  # and 5% of 60
    assert row["profit_effect_high_usd"] == pytest.approx(-(0.4e6 + 0.09e6))
    row, _ = one(t, {"type": "interest_rate", "change": -0.01}, company(debt=debt))
    assert row["gain_central_usd"] == pytest.approx(0.43e6)
    row, _ = one(t, shock, company(debt=debt | {"bank": True}))
    assert row["profit_effect_central_usd"] == 0 and "net interest income" in row["note"]
    row, _ = one(t, shock, company())
    assert row["evidence"] == "no link found" and "debt not known" in row["note"]


def test_currency_by_hand(t):
    shock = {"type": "currency", "countries": ["*"], "change": 0.25}
    # 40% is sold abroad, 80% of that in local money, which is worth a fifth less.
    row, _ = one(t, shock, company(us_share=0.6))
    assert row["sales_change_central_usd"] == pytest.approx(-6.4e7)
    assert row["sales_at_risk_central_usd"] == 0  # worth less, but not lost
    assert row["profit_effect_central_usd"] == pytest.approx(-6.4e6)  # at its 10% margin
    metal, _ = one(t, shock, company(code="331000", us_share=0.6))  # priced in dollars: 10%
    assert metal["sales_change_central_usd"] == pytest.approx(-0.8e7)
    row, _ = one(t, shock | {"countries": ["CN"]}, company(country_sales={"CN": 0.1}))
    assert row["sales_change_central_usd"] == pytest.approx(-1.6e7)
    assert row["evidence"] == "company filing"
    row, _ = one(t, shock | {"countries": ["CN"]}, company(us_share=0.6))  # all car exports go there
    assert row["sales_change_low_usd"] == 0
    assert row["sales_change_central_usd"] == pytest.approx(-6.4e7)
    weak, _ = one(t, shock | {"change": -0.2}, company(us_share=0.6))
    assert weak["profit_effect_central_usd"] == pytest.approx(8e6)
    assert weak["sales_at_risk_high_usd"] == 0


def test_demand_reaches_suppliers(t):
    t.buyers = {"defence": np.array([0.0, 100.0])}  # a tenth of all cars
    shock = {"type": "demand", "buyer": "defence", "change": 0.1}
    row, _ = one(t, shock, company())
    assert row["sales_change_central_usd"] == pytest.approx(1e7)
    assert row["profit_effect_central_usd"] == pytest.approx(1e6)
    # 100 of cars take 20 of home metal out of 400.
    metal, _ = one(t, shock, company(code="331000"))
    assert metal["sales_change_central_usd"] == pytest.approx(5e6)
    cut, _ = one(t, shock | {"change": -0.1}, company())
    assert cut["sales_at_risk_central_usd"] == pytest.approx(1e7)
    told, _ = one(t, shock | {"stated_share": {"X": 0.5}}, company())
    assert told["sales_change_central_usd"] == pytest.approx(5e7)
    t.buyers = {}
    with pytest.raises(ValueError, match="impact buyers"):
        one(t, shock, company())


def test_links_file(tmp_path):
    assert im.read_links(tmp_path / "links.csv") == {}
    (tmp_path / "links.csv").write_text(
        "from,to,kind,link,confidence,share\nA,country:TW,made_in,confirmed_direct,high,0.9\n"
        "B,country:TW,contract_manufacturer,confirmed_direct,medium,\n"
        "C,country:TW,made_in,confirmed_direct,low,\nD,country:TW,sells_in,confirmed_direct,high,\n")
    found = im.read_links(tmp_path / "links.csv")
    assert found == {"A": {"TW": (0.9, 0.9, 0.9)}, "B": {"TW": im.MADE_THERE}}


def test_small_goods_that_the_tables_do_not_show(t):
    # Every car needs a magnet: 90% is bought abroad and 80% of that comes from the country.
    shock = LOSS | {"reliance": 0.9, "import_share": 0.8, "months": 7.5}
    row, _ = one(t, shock, company())
    assert row["sales_at_risk_central_pct_revenue"] == pytest.approx(100 * 0.9 * 0.8 * 6 / 12)
    # The good itself is counted at its real weight in the commodity (here all of it).
    row, _ = one(t, shock, company("importer", "331000"))
    assert row["sales_at_risk_central_pct_revenue"] == pytest.approx(100 * 0.8 * 6 / 12)


def test_steel_makers_gain_what_buyers_of_home_steel_pay(t):
    t.c = t.j = ["331110", "336000"]
    t.trade["commodity"] = t.trade["commodity"].replace("331000", "331110")
    t.__post_init__()
    # 10% average duty x 0.1 = 1% higher home price. The mill earns 1% of its sales.
    mill, _ = one(t, DUTY, company(code="331110"))
    assert mill["gain_central_pct_revenue"] == pytest.approx(1.0)
    assert im.METAL_GAIN in mill["note"]
    # Cars: 1% on imported metal, and 300 - 100 = 200 of home metal per 1000 x 1% = 0.2%.
    cars, _ = one(t, DUTY, company())
    assert cars["direct_cost_central_pct_revenue"] == pytest.approx(1.2)


def test_own_fuel_bill_replaces_the_average(t):
    t.c = t.j = ["324110", "336000"]
    t.trade["commodity"] = t.trade["commodity"].replace("331000", "324110")
    t.__post_init__()
    shock = {"type": "input_price", "bea": ["324110"], "change": 0.2}
    average, _ = one(t, shock, company())
    own, _ = one(t, shock, company(fuel=0.5))
    assert average["direct_cost_central_pct_revenue"] == pytest.approx(6.0)
    assert own["direct_cost_central_pct_revenue"] == pytest.approx(10.0)
    assert im.STATED_FUEL in own["note"] and "company filing" in own["evidence"]
