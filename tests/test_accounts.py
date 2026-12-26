from globalintel.accounts import PRETAX, account, annual, pick_cost, pick_net, pick_revenue

MEMBER = {"Symbol": "X", "CIK": "1", "Security": "X Inc", "GICS Sector": "Industrials",
          "GICS Sub-Industry": "Industrial Machinery"}


def row(val, start="2025-01-01", end="2025-12-31", filed="2026-02-01", form="10-K"):
    return {"val": val, "start": start, "end": end, "filed": filed, "form": form}


def facts(unit="USD", **tags):
    return {"facts": {"us-gaap": {t: {"units": {unit: rows}} for t, rows in tags.items()}}}


def test_only_full_years_from_annual_reports_filed_in_time_count():
    data = facts(Revenues=[
        row(100), row(25, start="2025-10-01"), row(75, end="2025-09-30"),
        row(999, start="2026-01-01", end="2026-12-31", filed="2027-02-01"),
        row(888, start="2025-07-01", end="2026-06-30", form="8-K"),
        row(110, start="2024-12-29", end="2026-01-03", filed="2026-02-02")])
    assert annual(data) == {"2025-12-31": {"Revenues": (100, "USD")},
                            "2026-01-03": {"Revenues": (110, "USD")}}


def test_latest_filing_wins():
    data = facts(Revenues=[row(100), row(101, filed="2026-05-01", form="10-K/A")])
    assert annual(data)["2025-12-31"]["Revenues"][0] == 101


def test_all_values_come_from_one_year_and_missing_ones_stay_empty():
    old = {"start": "2024-01-01", "end": "2024-12-31", "filed": "2025-02-01"}
    out = account(MEMBER, {}, facts(Revenues=[row(100)], NetIncomeLoss=[row(9)],
                                    OperatingIncomeLoss=[row(8, **old)]))
    assert (out["revenue"], out["net_income"], out["operating_income"]) == (100, 9, "")
    assert out["cost_of_sales"] == ""


def test_other_currency_is_not_converted():
    out = account(MEMBER, {}, facts(unit="EUR", Revenues=[row(100)], NetIncomeLoss=[row(9)]))
    assert out["revenue"] == "" and "EUR" in out["note"]


def test_revenue_is_the_total_not_a_part():
    contract = "RevenueFromContractWithCustomerExcludingAssessedTax"
    assert pick_revenue({"Revenues": 100, contract: 30}) == ("Revenues", 100)
    assert pick_revenue({"Revenues": 99, contract: 100}) == ("Revenues", 99)
    assert pick_revenue({"Revenues": 40, contract: 100}) == (contract, 100)
    assert pick_revenue({"Revenues": 120, contract: 100, "OperatingIncomeLoss": 10,
                         "CostsAndExpenses": 90}) == (contract, 100)
    assert pick_revenue({"InterestIncomeExpenseNet": 5, "NoninterestIncome": 3})[1] == 8


def test_cost_agrees_with_gross_profit():
    year = {"CostOfRevenue": 80, "CostOfGoodsAndServicesSold": 60, "GrossProfit": 40}
    assert pick_cost(year, 100) == ("CostOfGoodsAndServicesSold", 60)
    assert pick_cost({"GrossProfit": 40}, 100) == ("revenue-GrossProfit", 60)


def test_net_income_leaves_out_minorities():
    assert pick_net({"ProfitLoss": 10, "NetIncomeLossAttributableToNoncontrollingInterest": 4})[
        1] == 6


def test_bank_has_no_cost_or_operating_income():
    bank = MEMBER | {"GICS Sector": "Financials", "GICS Sub-Industry": "Regional Banks"}
    out = account(bank, {}, facts(Revenues=[row(100)], NetIncomeLoss=[row(9)],
                                  CostOfRevenue=[row(5)], OperatingIncomeLoss=[row(1)],
                                  **{PRETAX[0]: [row(11)]}))
    assert out["cost_of_sales"] == out["operating_income"] == ""
    assert out["pretax_income"] == 11 and "no cost of sales" in out["note"]


def test_newer_report_missing_from_the_data_is_noted():
    recent = {"form": ["10-K"], "filingDate": ["2026-08-07"], "reportDate": ["2026-06-30"]}
    data = facts(Revenues=[row(100)], NetIncomeLoss=[row(9)])
    out = account(MEMBER, {"filings": {"recent": recent}}, data)
    assert "stale: the annual report for 2026-06-30" in out["note"]
