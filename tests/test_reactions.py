import numpy as np
import pandas as pd
import pytest

from globalintel import reactions as r

NAMES = [f"S{i:02d}" for i in range(40)]
EVENT = 300


def table(shock=0.0, drift=0.0, common=0.0, seed=3, days=400):
    """Prices with beta 1. `common` is noise that the first 10 stocks share."""
    rng = np.random.default_rng(seed)
    dates = pd.bdate_range("2021-01-04", periods=days)
    market = rng.normal(0, 0.01, days)
    shared = rng.normal(0, 1, days) * common
    out = {"SPY": market, "XLE": market}
    for n, name in enumerate(NAMES):
        out[name] = market + rng.normal(0, 0.01, days) + (shared if n < 10 else 0)
        if n < 10:
            out[name][EVENT] += shock
            out[name][EVENT - 20 : EVENT] += drift
    price = 100 * (1 + pd.DataFrame(out, index=dates.rename("date"))).cumprod()
    long = price.rename_axis(columns="ticker").stack().rename("adj_close").reset_index()
    return long.assign(volume=1000.0), dates


def run(**kwargs):
    long, dates = table(**kwargs)
    panel = r.Panel(long, None, dict.fromkeys(NAMES, "XLE"))
    effect = pd.Series({n: (-2.0 - i / 10 if i < 10 else -i / 1000) for i, n in enumerate(NAMES)})
    return r.study(panel, str(dates[EVENT].date()), r.exposed(effect, 10), effect)


def test_a_planted_fall_is_found_with_the_expected_sign():
    out = run(shock=-0.05)
    first = out["windows"][0]
    assert first["group"]["percent"] == pytest.approx(5, abs=1.2) and first["group"]["t"] > 5
    assert first["expected_losers"]["percent"] == pytest.approx(-first["group"]["percent"])
    assert first["expected_gainers"] is None
    assert first["all_stocks"]["rank_correlation"] > 0.4 and first["all_stocks"]["z"] > 2
    assert out["windows"][3]["all_stocks"]["ordinary_spread"] is not None
    assert out["already_moving_before"] == "no"


def test_shared_moves_make_the_error_larger():
    alone, together = run(), run(common=0.02)
    pick = lambda o: o["windows"][2]["group"]["standard_error"]
    assert pick(together) > 4 * pick(alone)
    # 10 independent stocks with 1% noise: 1% / sqrt(10) * sqrt(5)
    assert pick(alone) == pytest.approx(0.71, abs=0.15)


def test_moves_before_the_event_are_reported():
    assert run(drift=-0.005)["already_moving_before"] == "yes, in the expected direction"


def test_no_prices_and_unfinished_windows():
    long, dates = table(days=310)
    panel = r.Panel(long, None, {})
    side = dict.fromkeys(NAMES[:6], -1)
    assert r.study(panel, "2030-01-01", side)["status"] == "no prices for this date"
    assert r.study(panel, "2010-01-01", side)["status"] == "no prices for this date"
    windows = r.study(panel, str(dates[EVENT].date()), side)["windows"]
    assert [w["status"] for w in windows] == ["ok"] * 4 + ["not enough days yet"] * 2


def test_live_prices_continue_the_store_without_a_false_jump():
    long, dates = table()
    cut = dates[250]
    live = long[long["date"] >= cut].assign(adj_close=lambda d: d["adj_close"] / 4)
    live["ticker"] = live["ticker"].replace({"S00": "BNY"})
    old = long[long["date"] <= cut].replace({"ticker": {"S00": "BK"}})
    joined = r.Panel(old, live, {}).returns
    whole = r.Panel(long, None, {}).returns
    assert np.allclose(joined["S01"].iloc[1:], whole["S01"].iloc[1:])
    assert np.allclose(joined["BNY"].iloc[1:], whole["S00"].iloc[1:])


def test_a_stock_missing_from_the_store_keeps_its_older_live_days():
    long, dates = table()
    cut = dates[250]
    live = long[(long["date"] >= cut) | (long["ticker"] == "S05")]
    old = long[(long["date"] <= cut) & (long["ticker"] != "S05")]
    joined = r.Panel(old, live, {}).returns
    whole = r.Panel(long, None, {}).returns
    assert np.allclose(joined["S05"].iloc[1:], whole["S05"].iloc[1:])
    assert np.allclose(joined["SPY"].iloc[1:], whole["SPY"].iloc[1:])


def test_china_only_events_after_the_holdout_stay_closed():
    shock = {"first_public": "2026-04-02", "channels": [{"countries": ["CN"]}]}
    assert r.closed(shock)
    assert not r.closed(shock | {"first_public": "2022-10-07"})
    assert not r.closed(shock | {"channels": [{"countries": ["CN", "VN"]}]})
    assert not r.closed(shock | {"channels": [{"bea": ["324110"]}]})


def test_commodity_moves_start_from_the_last_price_before():
    days = ["2022-02-23", "2022-02-24", "2022-02-25"]
    series = pd.DataFrame({"series_id": "brent", "date": days, "value": [100.0, 110.0, 120.0]})
    assert r.commodities(series, "2022-02-24")[0]["percent"] == {"1": 10.0}
