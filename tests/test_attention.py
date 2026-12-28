from collections import Counter
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace

import pytest

from globalintel import attention

NOW = datetime(2026, 12, 28, 12, tzinfo=UTC)


def page(site, hours, copies=(), official=False):
    return SimpleNamespace(voice=site, publisher=site, copies=list(copies), official=official,
                           seen=NOW - timedelta(hours=hours))


def test_speed_compares_publishers_and_not_pages():
    old = [page(f"site{n}.fr", 30) for n in range(7)]
    new = [page(f"site{n}.de", 3) for n in range(15)]
    told = attention.measure(old + new + new, NOW)
    assert (told["publishers_last_day"], told["publishers_day_before"]) == (15, 7)
    assert told["speed"] == 70    # one doubling
    assert attention.speed(3, 1) is None and attention.speed(9, 9) == 50 and attention.speed(0, 900) == 0


def test_spread():
    assert attention.spread(Counter(FR=9)) == 0
    assert attention.spread(Counter(FR=9, DE=9)) == 23
    assert attention.spread(Counter({f"C{n}": 2 for n in range(20)})) == 100
    assert attention.spread(Counter(FR=2)) is None


def test_persistence_sees_gaps():
    told = attention.measure([page("a.fr", 1), page("b.fr", 24 * 6), page("b.fr", 24 * 7)], NOW)
    assert (told["days_with_reports"], told["days_since_start"], told["longest_gap"]) == (3, 8, 5)
    assert told["alive"] == pytest.approx(37, abs=1)
    assert attention.measure([page("gov", 1, official=True)], NOW) is None


def test_home_of_a_publisher():
    assert attention.home("0-100.it") == "IT"
    assert attention.home("not-in-the-list-at-all.gr") == "GR"
    assert attention.home("not-in-the-list-at-all.com") == ""


def test_together_and_evidence():
    event = {"companies": ["NVDA", "AMD"], "independent_sources": 4, "event_id": "ev-1"}
    assert attention.together([event])[0]["companies"] == ["AMD", "NVDA"]
    def level(told, credibility=0.7):
        return attention.evidence({"verification": told, "dimensions": {"credibility": credibility}})
    assert [level("official"), level("corroborated"), level("single_source"), level("disputed")] == [1, 2, 3, 4]
    assert level("corroborated", 0.4) == 4    # only state media and aggregators
