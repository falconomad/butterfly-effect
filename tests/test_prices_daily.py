import json
from datetime import UTC, datetime

import pandas as pd
import pytest

from globalintel import prices_daily as p

NOW = datetime(2026, 12, 24, 15, 0, tzinfo=UTC)  # 10:00 in New York, the session is still open


def bars(*rows):
    return [{"t": f"{d}T05:00:00Z", "c": c, "v": v} for d, c, v in rows]


def answer(data, token=None):
    return json.dumps({"_alpaca_mcp_security": {}, "data": {"bars": data, "next_page_token": token}})


def test_reads_wrapped_answers_and_refuses_a_cut_off_one():
    assert p.read_answer(answer({"A": []})) == {"A": []}
    assert p.read_answer(json.dumps([{"type": "text", "text": answer({"A": []})}])) == {"A": []}
    with pytest.raises(ValueError):
        p.read_answer(answer({"A": []}, "next"))


def test_an_unfinished_session_is_left_out():
    data = {"A": bars(("2026-12-23", 10, 5), ("2026-12-24", 11, 5))}
    assert p.to_frame(data, NOW)["date"].dt.day.tolist() == [23]
    assert len(p.to_frame(data, NOW.replace(hour=22))) == 2


def frame(*rows):
    return p.to_frame({"A": bars(*rows)}, NOW)


def test_new_days_are_joined_on_the_stored_scale_after_a_split():
    old = frame(("2026-12-17", 100, 10), ("2026-12-18", 110, 10))
    new = frame(("2026-12-17", 50, 20), ("2026-12-18", 55, 20), ("2026-12-21", 60.5, 30))
    out, notes = p.append(old, new)
    assert out["adj_close"].round(6).tolist() == [100, 110, 121] and not notes
    assert out["volume"].tolist() == [10, 10, 15]


def test_a_gap_or_other_prices_are_refused():
    old = frame(("2026-12-17", 100, 10), ("2026-12-18", 110, 10))
    out, notes = p.append(old, frame(("2026-12-21", 60, 1)))
    assert len(out) == 2 and "refused" in notes[0]
    wrong = frame(("2026-12-17", 100, 1), ("2026-12-18", 150, 1), ("2026-12-21", 60, 1))
    out, notes = p.append(old, wrong)
    assert len(out) == 2 and "differ" in notes[0]


def test_ingest_goes_on_after_a_bad_file_and_repeats_safely(tmp_path):
    good, bad, target = tmp_path / "good", tmp_path / "bad", tmp_path / "x/daily.parquet"
    good.write_text(answer({"A": bars(("2020-01-02", 1, 1), ("2020-01-03", 2, 1))}))
    bad.write_text("no json")
    assert "skipped" in p.ingest([bad, good], target)[0]
    assert p.ingest([good], target) == ["0 rows added, 2 stored"]
    assert len(pd.read_parquet(target)) == 2
