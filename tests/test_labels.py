"""The buy and sell labels reach the page only with a responsible person, and only while they are fresh."""

import json
from datetime import UTC, datetime

from globalintel import network_page

NOW = datetime(2027, 1, 2, tzinfo=UTC)
BOOK = {"day": "2026-12-24", "labels": {"AAPL": ["hold", [0.1]]}, "by": {"name": "A. Tester", "holdings": "None."}}


def shown(tmp_path, **change) -> bool:
    path = tmp_path / "in.json"
    path.write_text(json.dumps(BOOK | change))
    out = network_page.labels(tmp_path, NOW, path)
    assert (tmp_path / "signals.json").exists() == out
    return out


def test_with_a_name_and_holdings(tmp_path):
    assert shown(tmp_path)


def test_never_without_a_name_or_holdings(tmp_path):
    assert shown(tmp_path)    # a file of an earlier run must go
    assert not shown(tmp_path, by={"name": " ", "holdings": "None."})
    assert not shown(tmp_path, by={"name": "A. Tester"})
    assert not shown(tmp_path, by=None)


def test_old_labels_go(tmp_path):
    assert not shown(tmp_path, day="2026-11-01")


def test_without_a_file(tmp_path):
    assert not network_page.labels(tmp_path, NOW, tmp_path / "none.json")
