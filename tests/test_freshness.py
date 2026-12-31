"""How fresh each step is, and the alarm when a subject goes silent."""

import json
from datetime import UTC, datetime, timedelta

from globalintel import freshness, page_files
from globalintel.store import Document, Store

NOW = datetime(2026, 12, 31, 12, tzinfo=UTC)


def folder(tmp_path, lost):
    store, docs = Store(tmp_path / "engine.db"), []
    for day in range(8):
        for n in range(60):
            kind = "technology" if n % 2 else "conflict"
            if day == 0 and kind == lost:
                continue
            seen = (NOW - timedelta(days=day, hours=1, minutes=n)).isoformat()
            docs.append(Document(source="gdelt", source_key=f"{day}-{n}", url="https://example.org", title="x",
                                 published_at=seen, payload={"seen": seen, "language": "en", "category": kind}))
    store.run("gdelt", docs, backfilled=False)
    (tmp_path / "site").mkdir()
    for name in ("events", "scorecards"):
        (tmp_path / "site" / f"{name}.json").write_text(json.dumps({"generated_at": NOW.isoformat()}))
    return tmp_path


def test_nothing_is_wrong_when_all_arrives(tmp_path):
    made = freshness.build(folder(tmp_path, None), NOW)
    assert not [r for r in made["reports"] if r["low"]]
    assert {r["what"] for r in made["reports"]} >= {"all reports", "in English", "subject: technology"}


def test_a_subject_that_goes_silent_is_an_alarm(tmp_path):
    made = freshness.build(folder(tmp_path, "technology"), NOW)
    assert made["status"] == "attention"
    assert any(a.startswith("subject: technology: 0 in the last day") for a in made["alarms"])
    assert not any("conflict" in a for a in made["alarms"])


def test_an_old_step_is_an_alarm(tmp_path):
    made = freshness.build(folder(tmp_path, None), NOW + timedelta(hours=5))
    assert any(a.startswith("events built: 5.0 hours ago") for a in made["alarms"])


def test_the_page_takes_the_newer_state_of_a_source(tmp_path):
    old, new = "2026-12-30T12:00:00+00:00", "2026-12-31T12:00:00+00:00"
    (tmp_path / "about_daily.json").write_text(json.dumps({
        "at": old, "documents": {}, "sources": [["Fed", "ok", old, 36, 1], ["Prices", "ok", old, 36, 2]]}))
    (tmp_path / "freshness.json").write_text(json.dumps({
        "generated_at": new, "alarms": [], "steps": [], "reports": [], "sources": [{
            "name": "Fed", "status": "ok", "last_success": new, "expected_every_hours": 36, "seen": 5}]}))
    made = page_files.about(tmp_path)
    assert made["at"] == new
    assert made["sources"] == [["Fed", "ok", new, 36, 5], ["Prices", "ok", old, 36, 2]]


def test_a_failing_source_of_the_daily_run_is_an_alarm(tmp_path):
    old, new = "2026-12-28T12:00:00+00:00", "2026-12-31T12:00:00+00:00"
    (tmp_path / "about_daily.json").write_text(json.dumps({"at": old, "documents": {}, "sources": [
        ["Markets: bls", "failing", old, 36, None], ["Markets: eia", "ok", old, 36, None]]}))
    (tmp_path / "freshness.json").write_text(json.dumps({
        "generated_at": new, "alarms": ["x"], "steps": [], "reports": [], "sources": []}))
    assert page_files.about(tmp_path)["alarms"] == ["x", "Markets: bls: failing, last success 2026-12-28"]
