import pandas as pd
import pytest

from globalintel import prices as p

D = pd.Timestamp


def rows(ticker, dates, close, adj=None, split=None, source="yahoo", volume=100.0):
    n = len(dates)
    return pd.DataFrame({
        "date": pd.to_datetime(dates), "ticker": ticker, "close": close,
        "adj_close": adj or close, "volume": [volume] * n,
        "stock_splits": split or [0.0] * n, "source": source,
    })  # fmt: skip


def frames(intervals, changes=(), spans=()):
    return (
        pd.DataFrame(
            [(t, t, D(a), D(b) if b else pd.NaT) for t, a, b in intervals],
            columns=["ticker", "company", "start_date", "end_date"],
        ),
        pd.DataFrame(
            [(D(d), a, t, "rename", r) for d, a, t, r in changes],
            columns=["date", "action", "ticker", "reason", "related"],
        ).astype({"date": "datetime64[ns]"}),
        pd.DataFrame(
            [(t, D(a), D(b) if b else pd.NaT) for t, a, b in spans],
            columns=["ticker", "start", "end"],
        ),
    )


def test_a_rename_gives_two_periods_with_one_price_key():
    members = p.build_members(*frames(
        [("OLD", "2010-01-04", "2020-05-01"), ("NEW", "2020-05-01", None)],
        [("2020-05-01", "add", "NEW", "OLD"), ("2020-05-01", "remove", "OLD", "NEW")],
        [("NEW", "2010-01-04", None)],
    ))  # fmt: skip
    assert members.ticker.tolist() == ["NEW", "NEW"]
    assert members.listed_as.tolist() == ["OLD", "NEW"]
    assert members.start.tolist() == [p.FIRST, D("2020-05-01")]
    assert members.end.tolist() == [D("2020-05-01"), p.HOLDOUT]
    assert p.key_for(members, "OLD", "2020-04-30") == "NEW"
    assert p.key_for(members, "OLD", "2020-05-01") is None


def test_a_reused_ticker_is_split_between_two_companies():
    members = p.build_members(*frames([("CB", "2010-07-15", None)]))
    assert p.key_for(members, "CB", "2016-01-14") == "CB-201601"
    assert p.key_for(members, "CB", "2016-01-15") == "CB"


def test_an_unknown_price_key_stops_the_build():
    with pytest.raises(ValueError, match="add it to KEYS"):
        p.build_members(*frames([("ZZZ", "2016-01-04", None)]))


def test_a_rename_in_the_holdout_does_not_change_the_ticker():
    members = pd.DataFrame({"ticker": ["BNY", "AA"], "end": [p.HOLDOUT, D("2020-01-02")],
                            "listed_as": ["BK", "OLDAA"]})  # fmt: skip
    assert p.final_tickers(members) == {"BNY": "BK"}


def test_no_holdout_row_split_or_dividend_is_left():
    raw = rows("X", ["2024-12-30", "2024-12-31", "2025-06-02", "2025-06-03"],
               [10.0, 11.0, 12.0, 13.0], adj=[9.0, 9.9, 11.0, 13.0],
               split=[0, 0, 10.0, 0])  # fmt: skip
    out = p.tidy_prices(raw)
    assert out.date.max() == D("2024-12-31")
    assert out.close.tolist() == [100.0, 110.0]  # as traded, before the later 10-for-1 split
    assert out.volume.tolist() == [10.0, 10.0]
    assert out.adj_close.tolist() == pytest.approx([100.0, 110.0])


def test_traded_closes_are_not_multiplied_again():
    raw = rows("X", ["2020-01-02", "2020-01-03"], [100.0, 51.0], adj=[50.0, 51.0],
               split=[0, 2.0], source="tiingo")  # fmt: skip
    out = p.tidy_prices(raw)
    assert out.close.tolist() == [100.0, 51.0]
    assert out.adj_close.pct_change().iloc[1] == pytest.approx(0.02)


def test_crsp_rows_are_not_used():
    assert p.tidy_prices(rows("X", ["2020-01-02"], [1.0], source="crsp")).empty


def test_a_piece_after_a_long_hole_is_dropped_unless_it_was_in_the_index():
    daily = rows("X", ["2016-01-04", "2016-01-05", "2018-03-01"], [1.0, 1.0, 9.0])
    span = {"ticker": ["X"], "start": [D("2015-01-01")]}
    left = pd.DataFrame({**span, "end": [D("2017-01-03")]})
    stayed = pd.DataFrame({**span, "end": [p.HOLDOUT]})
    assert len(p.drop_detached(daily, left)) == 2
    assert len(p.drop_detached(daily, stayed)) == 3


def test_coverage_counts_missing_members_and_end_is_exclusive():
    days = ["2020-01-02", "2020-01-03", "2020-01-06"]
    daily = pd.concat([rows("SPY", days, [1.0] * 3), rows("A", days[:1], [1.0])])
    members = pd.DataFrame({"ticker": ["A"], "start": [D(days[0])], "end": [D(days[2])]})
    by_year, gaps = p.coverage(daily, members)
    assert by_year.loc[2020].tolist() == [2, 0.5]
    assert gaps.loc["A", "days"] == 1


def test_split_errors_and_stale_prices_are_flagged():
    days = pd.bdate_range("2020-01-02", periods=6)
    jumps, stale = p.suspicious(rows("X", days, [100.0, 50.0, 50.0, 50.0, 50.0, 51.0]))
    assert jumps.date.tolist() == [days[1]]
    assert stale.n.tolist() == [4]


def test_the_fill_never_replaces_a_ticker_or_reaches_the_holdout():
    cols = ["date", "ticker", "adj_close", "close", "volume", "source"]
    daily = rows("A", ["2020-01-02"], [1.0])[cols]
    fill = pd.concat([rows("A", ["2020-01-03"], [2.0]), rows("B", ["2020-01-02", "2025-01-02"],
                                                             [3.0, 4.0])])[cols]  # fmt: skip
    assert p.merge_fill(daily, fill).ticker.tolist() == ["A", "B"]
