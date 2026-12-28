from datetime import date

import numpy as np
import pandas as pd
import pytest
from test_events import story

from globalintel import events_auto, impact, swings

TODAY = date(2026, 12, 28)


def series(key, values, days):
    return pd.DataFrame({"series_id": key, "date": [str(d.date()) for d in days], "value": values,
                         "received_at": "2026-12-28T00:00:00"})


def daily(key, before, after):
    days = pd.date_range("2025-11-20", "2026-12-28", freq="D")
    return series(key, np.where(days < "2026-06-01", before, after), days)


def monthly(key, last):
    days = pd.date_range("2025-01-01", "2026-11-01", freq="MS")
    return series(key, [100.0] * (len(days) - 3) + last, days)


def test_prices_are_compared_with_a_year_ago():
    table = pd.concat([daily("eurusd", 1.25, 1.0), daily("usdjpy", 100.0, 110.0),
                       monthly("copper", [120.0, 130.0, 140.0]), monthly("gold", [101.0, 102.0, 103.0]),
                       monthly("coffee", [80.0, 80.0, 80.0])])
    found = {e["id"]: e for e in swings.events(table, TODAY)}
    assert set(found) == {"us-dollar-exchange-rates", "copper-price", "coffee-price"}  # gold moved too little
    euro, yen = found["us-dollar-exchange-rates"]["channels"]
    assert euro["change"] == pytest.approx(0.25) and "DE" in euro["countries"]  # a dearer dollar
    assert yen["change"] == pytest.approx(0.10) and yen["countries"] == ["JP"]
    copper = found["copper-price"]["channels"][0]
    assert (copper["change_low"], copper["change"], copper["change_high"]) == pytest.approx((0.2, 0.3, 0.4))
    assert "30% higher" in found["copper-price"]["title"] and "20% lower" in found["coffee-price"]["title"]


def test_old_series_give_no_event():
    assert swings.events(monthly("copper", [120.0, 130.0, 140.0]), date(2027, 6, 1)) == []


def test_every_material_names_known_industries():
    for name, _, url, channels, notes, _ in swings.MATERIALS.values():
        assert url.startswith("https://") and notes and channels
        assert name == name.lower()


def test_a_region_stands_in_for_its_countries():
    trade = pd.DataFrame({"country": ["DE", "FR", "GB", "CN"], "exports": [30.0, 10.0, 20.0, 40.0]})
    tables = impact.Tables.__new__(impact.Tables)
    tables.trade = trade
    firm = impact.Company.__new__(impact.Company)
    wide, narrow = frozenset({"DE", "FR", "GB", "CN"}), frozenset({"DE", "FR", "GB"})
    object.__setattr__(firm, "region_sales", [(0.5, wide), (0.3, narrow)])
    share = impact.region_part(tables, {"countries": ["DE", "FR"]}, firm, None)
    assert share == pytest.approx(0.3 * 40 / 60)
    assert impact.region_part(tables, {"countries": ["JP"]}, firm, None) == 0


@pytest.mark.parametrize(("title", "name"), [
    ("ECB raises interest rates for third time in 2026", "us-dollar-exchange-rates"),
    ("Bank of England to announce latest interest rate decision", "us-dollar-exchange-rates"),
    ("Yen slides to 40-year low against dollar", "us-dollar-exchange-rates"),
    ("Banks' recovery rate nearly halves: RBI", None),
    ("RBI tightens oversight of banks' risk and audit functions", None),
    ("Copper prices surge to record high", "copper-price"),
    ("Gas prices fall to $3.34 as Christmas travel begins", None),
    ("Natural gas futures climb on cold weather, prices up", None)])
def test_news_finds_its_measure(title, name):
    assert events_auto.impact_id([story(title, "a.com")], title) == name
