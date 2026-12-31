import json
from datetime import date

import numpy as np
import pandas as pd
import pytest

from globalintel import markets as m


def test_eia_page_gives_the_right_weekdays_and_skips_gaps():
    row = "<tr><td>&nbsp;&nbsp;{}</td>{}</tr>"
    cells = "".join(f"<td>{v}</td>" for v in ["1,000.5", "", "-37.63", "NA", "5"])
    page = "<table>" + row.format("2026 Jun- 1 to Jun- 5", cells) + "</table>"
    assert m.parse_eia(page) == [("2026-06-01", 1000.5), ("2026-06-03", -37.63), ("2026-06-05", 5)]
    with pytest.raises(ValueError):
        m.parse_eia("<table></table>")


def test_ecb_rates_become_units_per_dollar():
    got = {k: (d, v) for k, d, v in m.parse_ecb("Date,USD,JPY,CNY,\n2026-12-24,1.10,165,N/A,\n")}
    assert got == {"eurusd": ("2026-12-24", 1.10), "usdjpy": ("2026-12-24", 150.0)}


def test_h15_reads_columns_by_name_and_skips_holidays():
    text = ('"Time Period","RIFLGFCY10_N.B","RIFLGFCY02_N.B"\n2026-12-21,5.02,4.86\n'
            "2026-12-25,ND,ND\n")
    assert set(m.parse_h15(text)) == {("ust_10y", "2026-12-21", 5.02), ("ust_2y", "2026-12-21", 4.86),
                                      ("ust_10y_2y", "2026-12-21", 0.16)}


def test_a_revision_is_added_and_the_old_value_stays():
    empty = pd.DataFrame(columns=m.COLUMNS)
    one = m.add(empty, [("a", "2026-01-01", 1.0), ("a", "2026-01-02", 2.0)], "2026-01-03T00:00")
    same = m.add(one, [("a", "2026-01-02", 2.0)], "2026-01-04T00:00")
    assert len(same) == 2
    two = m.add(same, [("a", "2026-01-02", 2.5)], "2026-01-05T00:00")
    assert two["value"].tolist() == [1.0, 2.0, 2.5]
    assert m.latest(two)["value"].tolist() == [1.0, 2.5]


def daily(values, end="2026-12-20"):
    return pd.Series(values, index=pd.date_range(end=end, periods=len(values)), dtype=float)


def test_unusual_move_is_flagged_and_a_normal_one_is_not():
    rng = np.random.default_rng(1)
    s = next(s for s in m.SERIES if s.id == "brent")
    calm = 80 * np.exp(np.cumsum(rng.normal(0, 0.01, 600)))
    assert m.alerts_for(s, daily(calm)) == []
    jump = calm.copy()
    jump[-3:] *= 1.4
    found = m.alerts_for(s, daily(jump))
    assert {a["days"] for a in found} == {5, 20} and all(a["z"] > 3 for a in found)


def test_ships_are_compared_with_the_same_weeks_last_year():
    s = next(s for s in m.SERIES if s.id == "ships_suez")
    values = np.full(400, 50.0)
    values[-14:] = 30
    alert = m.alerts_for(s, daily(values))[0]
    assert alert["kind"] == "ships_down" and alert["change"] == -40
    values[-14:] = 45
    assert m.alerts_for(s, daily(values)) == []


def test_calendars():
    page = ("<div class='panel panel-default'><h4>2027 FOMC Meetings</h4>"
            "<div class='row fomc-meeting'><div class='fomc-meeting__month'>Apr/May</div>"
            "<div class='fomc-meeting__date'>30-1*</div></div></div>")
    assert [(e["date"], e["title"]) for e in m.parse_fomc(page)] == [
        ("2027-05-01", "Fed rate decision with new forecasts")]
    page = ("<dl><dt>03/02/2027</dt><dd>Governing Council: monetary policy meeting (Day 1)</dd>"
            "<dt>04/02/2027</dt><dd>Governing Council: monetary policy meeting (Day 2)</dd>"
            "<dt>24/02/2027</dt><dd>non-monetary policy meeting</dd></dl>")
    assert [e["date"] for e in m.parse_ecb_calendar(page)] == ["2027-02-04"]


def test_one_broken_source_does_not_stop_the_others(tmp_path, monkeypatch):
    def broken(_client, _first):
        raise ValueError("daily threshold reached")

    good = m.Source("p", "u", "l", 10, lambda c, f: [("brent", "2026-12-22", 93.05)])
    monkeypatch.setattr(m, "SOURCES", {"eia": good, "bls": m.Source("p", "u", "l", 9, broken)})
    monkeypatch.setattr(m, "fetch_calendar", lambda c: ([], []))
    state = m.collect(tmp_path, client=object())
    assert state["sources"]["eia"]["added"] == 1 and "threshold" in state["sources"]["bls"]["error"]
    monkeypatch.setattr(m, "SERIES", [s for s in m.SERIES if s.id in ("brent", "us_cpi")])
    m.site(tmp_path, today=date(2027, 2, 1))
    out = json.loads((tmp_path / "site/series.json").read_text())
    assert out["series"][0]["stale"] is True and out["missing"][0]["series_id"] == "us_cpi"


def test_portwatch_waits_when_it_is_asked_to(monkeypatch):
    waited, answers = [], [{"error": {"code": 429}}, {"features": []}]
    monkeypatch.setattr(m.time, "sleep", waited.append)

    class Client:
        def get(self, *_, **__):
            return type("Answer", (), {"json": lambda self: answers.pop(0)})()
    assert list(m.fetch_portwatch(Client(), first=False)) == [] and waited == [65]
