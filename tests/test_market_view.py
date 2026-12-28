import json

import numpy as np
import pandas as pd
import pytest

from globalintel import market_view as m


def at(text):
    return pd.Timestamp(text, tz="America/New_York").tz_convert("UTC")


@pytest.fixture(scope="module")
def table():
    """Made-up prices: B00 hardly follows the market, B79 follows it twice over."""
    rng = np.random.default_rng(1)
    days = m.sessions("2025-10-01", "2026-12-24").index
    market = rng.normal(0, 0.01, len(days))
    names = {f"B{i:02}": 2 * i / 79 for i in range(80)}
    names |= {t: 1.0 for t in m.symbols() if t != m.MARKET}
    r = {m.MARKET: market} | {t: b * market + rng.normal(0, 0.005, len(days))
                             for t, b in names.items()}
    price = 100 * (1 + pd.DataFrame(r, index=days)).cumprod()
    long = price.rename_axis("date").reset_index().melt("date", var_name="ticker",
                                                       value_name="adj_close")
    return long.assign(volume=1.0, received_at="x")


def bars(start, end, prices, minutes=30):
    """`prices`: ticker -> function of the time at which a bar ends."""
    step = pd.Timedelta(minutes=minutes)
    times = pd.date_range(at(start), at(end) - step, freq=step)
    return {t: [{"t": x.isoformat(), "c": f(x + step), "v": 1} for x in times]
            for t, f in prices.items()}


def drop(folder, data):
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "a.json").write_text(json.dumps({"bars": data, "next_page_token": None}))
    return m.read_bars([folder / "a.json"])


def test_sensitivity_orders_companies_and_leaves_out_short_histories(table):
    short = table[(table["ticker"] != "B40") | (table["date"] > "2026-10-01")]
    out = m.sensitivities(m.daily_returns(short))
    assert "B40" not in out and "XLE" not in out and m.MARKET not in out
    assert out["B00"]["sensitivity"] == "low" and out["B79"]["sensitivity"] == "high"
    assert out["B79"]["rank"] > 90 and out["B79"]["as_of"] == "2026-12-24"
    assert m.sensitivities(m.daily_returns(table[table["date"] > "2026-06-01"])) == {}


def test_shrinking_pulls_uncertain_slopes_more():
    slope, error = pd.Series([0.0, 2.0, 2.0]), pd.Series([0.1, 0.1, 1.0])
    out = m.shrink(slope, error, 1.0)
    assert out[1] > out[2] > 1


def test_trading_days_and_short_days():
    s = m.sessions("2026-01-01", "2026-12-31")
    for closed in ("2026-01-01", "2026-04-03", "2026-06-19", "2026-07-03", "2026-12-25"):
        assert pd.Timestamp(closed) not in s.index
    assert s.loc["2026-11-27", "close"].hour == 13 and s.loc["2026-12-24", "close"].hour == 13
    assert s.loc["2026-12-23", "close"].hour == 16


def test_window_for_news_at_night_in_the_session_and_near_the_close():
    night = m.window(at("2026-12-28 02:00"))
    assert night["last_close"] == at("2026-12-24 13:00") and night["end"] == at("2026-12-28 16:00")
    assert not night["in_session"]
    noon = m.window(at("2026-12-22 12:00"))
    assert noon["in_session"] and noon["end"] == at("2026-12-22 16:00")
    assert m.window(at("2026-12-22 15:30"))["end"] == at("2026-12-23 16:00")
    assert m.window(at("2026-12-22 16:00"))["last_close"] == at("2026-12-22 16:00")


def test_closed_early_and_missing_prices_are_said(table):
    r, none = m.daily_returns(table), pd.DataFrame()
    news = at("2026-12-28 02:00")
    closed = m.reaction(news, r, none, at("2026-12-28 08:00"))
    assert closed["state"] == "market_closed" and closed["opens"] == "2026-12-28T14:30Z"
    assert m.reaction(news, r, none, at("2026-12-28 09:50"))["state"] == "too_early"
    late = m.reaction(news, r, none, at("2026-12-28 12:00"))
    assert late["state"] == "no_prices" and "groups" not in late


def test_daily_prices_give_the_change_from_the_last_close(table):
    r = m.daily_returns(table)
    out = m.reaction(at("2026-12-21 20:00"), r, pd.DataFrame(), at("2026-12-28 08:00"))
    assert out["state"] == "done"
    assert (out["from"], out["to"]) == ("2026-12-21T21:00Z", "2026-12-22T21:00Z")
    day = r.loc["2026-12-22"]
    got = {g["name"]: g for g in out["groups"]}
    assert got["The whole market"]["change"] == round(100 * day["SPY"], 2)
    want = 100 * (day[m.BASKETS["Cruise lines"]].mean() - day["SPY"])
    assert got["Cruise lines"]["against_market"] == pytest.approx(want, abs=0.006)
    assert got["Cruise lines"]["n"] == 3 and "Other news" in out["note"]
    inside = m.reaction(at("2026-12-22 12:00"), r, pd.DataFrame(), at("2026-12-28 08:00"))
    assert "hours before the news" in inside["note"]


def test_prices_within_the_day_start_just_before_the_news(table, tmp_path):
    r, news = m.daily_returns(table), at("2026-12-22 12:00")
    prices = {t: (lambda x: 100.0) for t in m.symbols()}
    for t in m.BASKETS["Cruise lines"]:  # 5% down in the morning, 8% more after the news
        prices[t] = lambda x: 100 if x < at("2026-12-22 10:30") else 95 if x <= news else 87.4
    data = bars("2026-12-22 09:30", "2026-12-22 16:00", prices)
    out = m.reaction(news, r, drop(tmp_path, data), at("2026-12-22 13:10"))
    first = out["groups"][1]
    assert out["state"] == "so_far" and out["from"] == "2026-12-22T17:00Z"
    assert out["to"] == "2026-12-22T18:00Z"  # the bar that ends later is not looked at
    assert first == {"name": "Cruise lines", "n": 3, "change": -8.0, "against_market": -8.0,
                     "usual": first["usual"], "size": "clear", "direction": "down"}


def test_a_group_without_night_prices_counts_from_the_last_close(table, tmp_path):
    news, night = at("2026-12-23 04:00"), ("SPY", "XLE")
    data = {}
    for t in m.symbols():
        def price(x, t=t):
            return 100.0 if x <= at("2026-12-22 16:00") else 98.0 if x <= news else 97.0
        data[t] = bars("2026-12-22 09:30", "2026-12-22 16:00", {t: price})[t]
        if t in night:
            data[t] += bars("2026-12-23 03:00", "2026-12-23 04:00", {t: price})[t]
        data[t] += bars("2026-12-23 09:30", "2026-12-23 12:00", {t: price})[t]
    out = m.reaction(news, m.daily_returns(table), drop(tmp_path, data), at("2026-12-23 12:00"))
    got = {g["name"]: g for g in out["groups"]}
    assert got["Energy"]["change"] == round(100 * (97 / 98 - 1), 2) and "from" not in got["Energy"]
    # its own starting time, and the market is measured over that same time
    assert got["Cruise lines"]["from"] == "2026-12-22T21:00Z"
    assert got["Cruise lines"]["change"] == -3 and got["Cruise lines"]["against_market"] == 0


def test_a_move_that_the_market_explains_is_not_called_clear():
    usual = {"beta": 2.0, "small": 0.01, "clear": 0.02, "own": {"small": 0.01, "clear": 0.02}}
    assert m.judge(-0.06, -0.03, usual, 1) == "usual"
    assert m.judge(-0.09, -0.01, usual, 1) == "clear"
    assert m.judge(-0.09, -0.01, usual, 4) == "small"


def test_bad_and_daily_files_are_left_out(tmp_path):
    (tmp_path / "x.json").write_text("no json")
    assert m.read_bars([tmp_path / "x.json"]).empty
    day = {"SPY": [{"t": f"2026-12-{d}T05:00:00Z", "c": 1, "v": 1} for d in (21, 22)]}
    assert drop(tmp_path, day).empty


def test_build_hides_percents_unless_asked(table, tmp_path):
    data = tmp_path / "live"
    (data / "site").mkdir(parents=True)
    (tmp_path / "prices_live").mkdir()
    table.to_parquet(tmp_path / "prices_live/daily.parquet")
    events = [{"event_id": "a", "first_public": "2026-12-22T01:00:00+00:00"},
              {"event_id": "b", "first_public": "2026-12-22T02:00:00+00:00"},
              {"event_id": "c", "first_public": "2026-12-28T07:00:00+00:00"},
              {"event_id": "d", "first_public": None}]
    (data / "site/events.json").write_text(json.dumps({"events": events}))
    now = at("2026-12-28 08:00").to_pydatetime()
    out = m.build(data, now=now)
    saved = json.loads((data / "site/market_view.json").read_text())
    assert saved == out and saved["companies"]["B79"]["reaction"]["sensitivity"] == "high"
    row = saved["events"]["a"]["reaction"]["groups"][0]
    assert set(row) == {"name", "n", "size", "direction"} and not saved["numbers"]
    assert saved["events"]["a"]["reaction"]["other_events"] == 1
    assert saved["events"]["c"]["reaction"]["state"] == "market_closed" and "d" not in out["events"]
    full = m.build(data, now=now, numbers=True)["events"]["a"]["reaction"]["groups"][0]
    assert {"change", "against_market", "usual"} <= set(full)
    later = m.build(data, now=at("2027-06-01 08:00").to_pydatetime())
    assert later["companies"] == {}  # too old to say
