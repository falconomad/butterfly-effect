"""Health, the daily run, saved state, the API and the schemas. No network."""

import json
import os
import signal
import sqlite3
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from globalintel import api, health, pipeline, schema
from globalintel.pipeline import Context, Step, Stop
from globalintel.store import Document, Store

NOW = datetime(2026, 12, 26, 12, tzinfo=UTC)
REAL = Path(os.environ.get("KGI_DATA", "/home/user/kgi-data/live")) / "site"
SOURCE = {"url": "https://www.bis.gov/x", "publisher": "BIS", "title": "Rule",
          "published_at": "2026-12-24", "retrieved_at": "2026-12-26T06:00:00+00:00",
          "official": True, "language": "en"}


def event(name="ev-1", **more):
    return {"event_id": name, "title": "New chip rule", "category": "export_control",
            "summary": "BIS published a rule.", "evidence_class": "fact", "countries": ["CN"],
            "actors": ["BIS"], "organisations": [], "companies": ["NVDA"], "location": None,
            "first_seen": "2026-12-24T14:00:00+00:00", "first_public": "2026-12-24",
            "latest_development": "2026-12-25", "verification": "official", "status": "escalating",
            "dimensions": {"severity": 0.5, "novelty": None, "escalation": 0.2, "credibility": 1,
                           "uncertainty": 0.4, "economic_significance": None},
            "history": [{"at": "2026-12-24", "kind": "new_event", "title": "Rule",
                         "sources": [SOURCE]}],
            "independent_sources": 1, "languages": ["en"], "related": [], "impact_id": "chips",
            "sources": [SOURCE]} | more


IMPACT = {"id": "chips", "title": "Chips", "status": "In force", "order": 0, "meaning": "",
          "first": "2026-12-24", "date": "24 Dec 2026", "checked": "26 Dec 2026", "summary": "",
          "own": "", "totals": {"cost": [-1, -2, -3], "gain": [0, 0, 0], "sales": [1, 2, 3]},
          "sectors": [["Technology", [-1, -2, -3], [0, 0, 0], [1, 2, 3]]], "no_dollars": 0,
          "evidence": [["From a company filing", ""]], "notes": [], "assumptions": ["One year"],
          "sources": [], "words": [],
          "rows": [["NVDA", 0, [], 0, [[1, 2, 3], [0.1, 0.2, 0.3]]],
                   ["AMD", 0, [], [[-1, -2, -3], [-0.1, -0.2, -0.3], 0, [-1, -1, 0]], 0],
                   ["KO", 0, [], 0, 0]]}


def write(path, body):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(body))


@pytest.fixture
def data(tmp_path):
    """A small, sound data folder as it is after a run at noon."""
    folder = tmp_path / "live"
    folder.mkdir()
    store = Store(folder / "engine.db")
    doc = Document("white_house", "a", "https://x", "t", "2026-12-25T10:00:00+00:00", {"a": 1})
    store.run("white_house", [doc], backfilled=False)
    with store.db:
        store.db.execute("UPDATE job_run SET started_at=?, finished_at=?",
                         ("2026-12-26T11:00:00+00:00", "2026-12-26T11:00:05+00:00"))
    store.db.close()
    made = "2026-12-26T11:30:00+00:00"
    site = folder / "site"
    write(site / "events.json", {"generated_at": made, "events": [event(), event("ev-2",
          status="new", countries=["DE"], impact_id=None, companies=[],
          latest_development="2026-12-01")]})
    write(site / "scenarios.json", {"built_at": made, "note": "", "unit": "", "scenarios": [
        {"id": name, "title": name, "summary": "", "impact_id": impact, "sources": [SOURCE],
         "evidence_class": "scenario", "alternative_explanations": [], "cases": [
             {"id": case, "title": case, "evidence_class": "scenario", "horizon": "a year",
              "needs": [], "evidence_for": [], "invalidated_by": [],
              "file": f"scenarios/{name}-{case}.json"} for case in ("resolves", "continues")]}
        for name, impact in (("chips-next", "chips"), ("other", None))]})
    write(site / "impacts" / "chips.json", IMPACT)
    write(site / "impacts.json", {"generated_at": made, "model_version": "m1", "impacts": [
        {"impact_id": "chips", "title": "Chips", "status": "In force", "first": "2026-12-24",
         "summary": "", "totals": {}, "sources": [], "companies": 3,
         "file": "impacts/chips.json"}]})
    health.save(site / "health.json", health.build(folder, now=NOW))
    return folder


# ---------------------------------------------------------------- schemas


def test_validator_finds_each_kind_of_mistake():
    good = {"generated_at": "2026-12-26T11:30:00Z", "events": [event()]}
    assert schema.errors(good, "events") == []

    def wrong(**more):
        return schema.errors({**good, "events": [event(**more)]}, "events")

    assert "not an allowed value" in wrong(category="gossip")[0]
    assert "outside the limits" in wrong(dimensions=event()["dimensions"] | {"severity": 1.2})[0]
    assert "total is not allowed" in wrong(dimensions=event()["dimensions"] | {"total": 1})[0]
    assert "wrong form" in wrong(sources=[SOURCE | {"url": "javascript:alert(1)"}])[0]
    assert "fits none" in wrong(first_seen="2026-12-24T14:00:00")[0]  # no time zone
    assert "expected integer or null" in wrong(independent_sources=True)[0]
    assert "events is missing" in schema.errors({"generated_at": "2026-12-26"}, "events")[0]


def test_validator_refuses_a_keyword_it_does_not_know(tmp_path):
    write(tmp_path / "x.json", {"type": "object", "oneOf": []})
    with pytest.raises(schema.SchemaError, match="oneOf"):
        schema.errors({}, "x", tmp_path)


def test_every_schema_can_be_used():
    for name in schema.names():
        schema.errors({}, name)
    assert set(health.MAX_AGE_HOURS) <= set(schema.names())


@pytest.mark.parametrize("name", [*health.MAX_AGE_HOURS])
def test_real_files_fit(name):
    path = REAL / f"{name}.json"
    if not path.exists():
        pytest.skip("not made yet")
    assert schema.errors(json.loads(path.read_text()), name) == []


def test_real_impact_files_fit():
    paths = [*sorted((REAL / "impacts").glob("*.json")), *(REAL / "scenarios").glob("*.json")]
    if not paths:
        pytest.skip("not made yet")
    for path in paths:
        assert schema.errors(json.loads(path.read_text()), "impact") == [], path.name


# ---------------------------------------------------------------- health


def add_run(db, job, finished, error=None, seen=3):
    with sqlite3.connect(db) as con:
        con.execute("INSERT INTO job_run (job, started_at, finished_at, seen, added, error)"
                    " VALUES (?,?,?,?,0,?)", (job, finished or "2026-12-26T02:00:00+00:00",
                                              finished, seen, error))
    con.close()


def test_health_names_failing_stale_and_unknown_sources(data):
    db = data / "engine.db"
    add_run(db, "ofac_sdn", "2026-12-23T06:00:00+00:00")
    add_run(db, "fr_bis", "2026-12-26T06:00:00+00:00")
    add_run(db, "fr_bis", "2026-12-26T07:00:00+00:00",
            "HTTPError: https://h.gov/a?api_key=SECRET at /home/someone/x.py token=abc")
    add_run(db, "fr_ofac", None)
    add_run(db, "screening_list", "2026-12-26T06:00:00+00:00", seen=0)
    add_run(db, "gdelt", "2026-12-26T06:00:00+00:00")
    write(data / "markets_status.json", {"sources": {
        "eia": {"last_success": "2026-12-26T06:00:00+00:00", "last_try": None, "error": None},
        "fred": {"last_success": None, "last_try": "2026-12-26T06:00:00+00:00", "error": "403"}}})
    body = health.build(data, now=NOW)
    assert schema.errors(body, "health") == []
    state = {s["job"]: s["status"] for s in body["sources"]}
    assert state["ofac_sdn"] == "stale" and state["fr_bis"] == "failing"
    assert state["fr_ofac"] == "failing" and state["screening_list"] == "failing"
    assert state["gdelt"] == "ok" and state["fr_ustr"] == "never_run"
    assert state["markets: eia"] == "ok" and state["markets: fred"] == "failing"
    bis = next(s for s in body["sources"] if s["job"] == "fr_bis")
    assert bis["last_success"] == "2026-12-26T06:00:00+00:00"
    assert not any(w in json.dumps(body) for w in ("SECRET", "abc", "/home/someone"))
    assert body["status"] == "degraded" and body["collected_at"] == "2026-12-26T11:00:05+00:00"


def test_quiet_source_is_not_called_broken(data):
    with sqlite3.connect(data / "engine.db") as con:
        con.execute("UPDATE job_run SET finished_at='2027-01-10T06:00:00+00:00'")
    con.close()
    rows = health.build(data, now=datetime(2027, 1, 10, 12, tzinfo=UTC))["sources"]
    assert next(s for s in rows if s["job"] == "white_house")["status"] == "quiet"


def test_health_without_a_database(tmp_path):
    body = health.build(tmp_path, now=NOW)
    assert body["status"] == "failed" and schema.errors(body, "health") == []


def test_health_marks_files(data):
    write(data / "site" / "links.json", {"generated_at": "2026-12-01T00:00:00Z", "links": []})
    write(data / "site" / "series.json", {"series": []})
    (data / "site" / "reactions.json").write_text("{half")
    found = {f["file"]: f["status"] for f in health.build(data, now=NOW)["files"]}
    assert found["events.json"] == "ok" and found["links.json"] == "stale"
    assert found["series.json"] == "invalid" and found["reactions.json"] == "unreadable"
    assert found["forecasts.json"] == "missing"


def test_evaluation_takes_numbers_and_leaves_long_tables(tmp_path):
    write(tmp_path / "study" / "a" / "results.json", {"p": 0.05, "deep": {"n": 3}, "long": {
        str(i): i for i in range(30)}})
    found = health.evaluations(tmp_path)
    assert found == [{"file": "study/a/results.json", "readable": True,
                      "results": [{"p": 0.05, "deep.n": 3}]}]


# ---------------------------------------------------------------- the daily run


@pytest.fixture
def modules(tmp_path, monkeypatch):
    """Steps that run small scripts instead of the real modules."""
    package = tmp_path / "code" / "src" / "globalintel"
    package.mkdir(parents=True)
    (package / "__init__.py").write_text("")
    monkeypatch.setattr(pipeline, "ROOT", tmp_path / "code")
    monkeypatch.setattr(pipeline, "installed", lambda m: (package / f"{m}.py").exists())

    def make(name, code, minutes=1.0, kind="build", **more):
        if code is not None:
            (package / f"{name}.py").write_text(code)
        return Step(name, name, lambda c: [c.data], minutes, kind, **more)
    return make


JOB = """
import sqlite3, sys
from datetime import UTC, datetime
now = datetime.now(UTC).isoformat(timespec="seconds")
con = sqlite3.connect(sys.argv[1] + "/engine.db")
for job, error in {jobs}:
    con.execute("INSERT INTO job_run (job, started_at, finished_at, error) VALUES (?,?,?,?)",
                (job, now, now, error))
con.commit()
sys.exit({code})
"""


def lines(folder):
    return [json.loads(x) for x in (folder / "runs.jsonl").read_text().splitlines()]


def test_a_failed_step_does_not_stop_the_next(data, modules, capsys):
    c = Context(data, data / "engine.db")
    steps = [modules("a", JOB.format(jobs=[("good", None), ("bad", "403")], code=1), kind="collect"),
             modules("b", None), modules("c", "print('fine')")]
    assert pipeline.daily(c, steps=steps) == 0
    assert [x["status"] for x in lines(data)] == ["partial", "not installed", "ok", "partial"]
    assert "Sources that failed: bad." in capsys.readouterr().out
    steps[2] = modules("c", "raise ValueError('no rows')")
    assert pipeline.daily(c, steps=steps) == 1
    assert "no rows" in lines(data)[-2]["note"]


def test_a_step_that_writes_nothing_is_not_called_good(data, modules):
    c = Context(data, data / "engine.db")
    assert pipeline.daily(c, steps=[modules("a", "", makes=("new.json",))]) == 1
    assert "did not write new.json" in lines(data)[0]["note"]
    os.utime(c.site / "events.json", (1, 1))  # an old file is not a new result
    assert pipeline.daily(c, steps=[modules("a", "", makes=("events.json",))]) == 1
    code = "import sys, pathlib; pathlib.Path(sys.argv[1], 'site/new.json').write_text('{}')"
    assert pipeline.daily(c, steps=[modules("a", code, makes=("new.json",))]) == 0


def test_a_weekly_step_waits_until_it_is_due(data, modules, monkeypatch):
    c, step = Context(data, data / "engine.db"), modules("a", "", days=7)
    for _ in range(2):
        assert pipeline.daily(c, steps=[step]) == 0
    assert [x["status"] for x in lines(data)][::2] == ["ok", "not due"]
    later = pipeline.utcnow() + timedelta(days=6, hours=20)  # a day early by a few hours is fine
    monkeypatch.setattr(pipeline, "utcnow", lambda: later)
    pipeline.daily(c, steps=[step])
    assert lines(data)[-2]["status"] == "ok"


def test_no_source_at_all_is_a_failed_run(data, modules):
    steps = [modules("a", JOB.format(jobs=[("bad", "403")], code=0), kind="collect")]
    assert pipeline.daily(Context(data, data / "engine.db"), steps=steps) == 1


def test_time_limit_also_ends_what_the_step_started(data, modules, tmp_path):
    mark = tmp_path / "child"
    code = ("import subprocess, sys, time\n"
            f"p = subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(60)'])\n"
            f"open({str(mark)!r}, 'w').write(str(p.pid))\ntime.sleep(60)\n")
    begun = time.monotonic()
    assert pipeline.daily(Context(data, data / "engine.db"),
                          steps=[modules("slow", code, 0.03)]) == 1
    assert time.monotonic() - begun < 20 and lines(data)[0]["status"] == "timed out"
    time.sleep(0.2)
    stat = Path(f"/proc/{mark.read_text()}/stat")
    assert not stat.exists() or stat.read_text().split()[2] == "Z"


def test_two_runs_cannot_overlap(data, modules):
    with pipeline.lock(data), pytest.raises(Stop) as stop:
        pipeline.daily(Context(data, data / "engine.db"), steps=[modules("a", "")])
    assert stop.value.code == 3
    assert pipeline.daily(Context(data, data / "engine.db"), steps=[modules("a", "")]) == 0


def test_an_interrupted_run_goes_on_where_it_stopped(data, modules, tmp_path):
    seen = tmp_path / "seen"
    note = f"open({str(seen)!r}, 'a').write(__spec__.name[-1])"
    steps = [modules("a", note), modules("b", note)]
    c = Context(data, data / "engine.db")
    assert pipeline.daily(c, steps=steps, stop_after=-1) == 75  # stops before the first step
    assert pipeline.daily(c, steps=steps[:1]) == 0 and seen.read_text() == "a"
    state = json.loads((data / "state" / "pipeline.json").read_text())
    write(data / "state" / "pipeline.json", state | {"finished_at": None})  # as after a crash
    assert pipeline.daily(c, steps=steps) == 0 and seen.read_text() == "ab"
    assert pipeline.daily(c, steps=steps) == 0 and seen.read_text() == "abab"  # a new run


def test_a_cut_off_log_line_costs_only_that_line(data):
    (data / "runs.jsonl").write_text('{"kind": "step", "st')
    pipeline.log_line(data, {"kind": "run", "run_id": "2"})
    assert health.run_log(data / "runs.jsonl") == [{"kind": "run", "run_id": "2"}]


# ---------------------------------------------------------------- saved state


def add_document(data, key):
    store = Store(data / "engine.db")
    store.add(Document("s", key, "https://x", "t", "2026-12-25", {"k": key}), backfilled=False)
    store.db.close()


def test_state_comes_back_on_a_new_machine(data, tmp_path):
    shared, other = tmp_path / "shared", tmp_path / "new" / "live"
    write(data.parent / "impact" / "names.json", {"a": 1})
    write(data / "logs" / "x.log", "not saved")
    about = pipeline.pack(data, shared)
    assert about["documents"] == 1 and not list(shared.glob("*.part"))
    pipeline.unpack(other, shared)
    assert json.loads((other / "site" / "events.json").read_text())["events"]
    assert (other.parent / "impact" / "names.json").exists() and not (other / "logs").exists()
    assert pipeline.documents(other / "engine.db") == 1
    assert pipeline.unpack(other, shared)["already_here"]
    add_document(other, "b")
    pipeline.pack(other, shared)
    with pytest.raises(Stop, match="Another machine"):  # the first machine is now behind
        pipeline.pack(data, shared)
    assert pipeline.unpack(data, shared, force=True)["put_aside"]
    assert pipeline.documents(data / "engine.db") == 2


def test_only_three_versions_stay_and_damage_is_skipped(data, tmp_path, capsys):
    shared = tmp_path / "shared"
    for key in "abcd":
        add_document(data, key)
        pipeline.pack(data, shared)
    found = pipeline.versions(shared)
    assert [v["documents"] for v in found] == [5, 4, 3] and len(list(shared.iterdir())) == 6
    with (shared / found[0]["archive"]).open("r+b") as f:
        f.seek(100)
        f.write(b"damage")
    assert pipeline.unpack(tmp_path / "n" / "live", shared)["documents"] == 4
    assert "damaged" in capsys.readouterr().err


def test_an_empty_or_smaller_state_never_replaces_a_good_one(data, tmp_path):
    shared, empty = tmp_path / "shared", tmp_path / "e" / "live"
    pipeline.pack(data, shared)
    empty.mkdir(parents=True)
    Store(empty / "engine.db").db.close()
    with pytest.raises(Stop, match="Nothing was saved"):
        pipeline.pack(empty, shared, force=True)
    about = json.loads(next(shared.glob("*.json")).read_text())
    write(next(shared.glob("*.json")), about | {"documents": 9})
    with pytest.raises(Stop, match="never deleted"):
        pipeline.pack(data, shared)
    with pytest.raises(Stop) as stop:
        pipeline.unpack(tmp_path / "x", tmp_path / "nothing")
    assert stop.value.code == 4


def test_site_folder_has_an_index_and_drops_old_files(data, tmp_path):
    out = tmp_path / "out"
    index = pipeline.site(data, out)
    names = {f["file"] for f in index["files"]}
    assert {"data/events.json", "data/impacts/chips.json"} <= names
    assert index["total_bytes"] == sum((out / n).stat().st_size for n in names)
    write(out / "data" / "mine.json", {})
    (data / "site" / "scenarios.json").unlink()
    pipeline.site(data, out)
    assert not (out / "data" / "scenarios.json").exists() and (out / "data" / "mine.json").exists()


def test_a_stop_signal_ends_the_step_and_frees_the_lock(data):
    """The real command, stopped while it runs a step."""
    code = ("import sys; from pathlib import Path; from globalintel import pipeline as p\n"
            "p.STEPS = [p.Step('wait', 'http', lambda c: [], 1)]\n"
            "p.installed = lambda m: True\n"
            "import subprocess; real = subprocess.Popen\n"
            "p.subprocess.Popen = lambda cmd, **k: real(['sleep', '30'], **k)\n"
            f"sys.exit(p.main(['daily', '--data', {str(data)!r}]))")
    run = subprocess.Popen([sys.executable, "-c", code], stdout=subprocess.DEVNULL)
    logs = data / "logs"
    for _ in range(100):
        if logs.exists() and list(logs.rglob("*.log")):
            break
        time.sleep(0.05)
    run.send_signal(signal.SIGTERM)
    assert run.wait(15) == 143
    with pipeline.lock(data):
        pass


# ---------------------------------------------------------------- the API


def call(app, path, query="", method="GET", **headers):
    got = {}

    def start(status, found):
        got.update(status=int(status[:3]), headers=dict(found))
    environ = {"REQUEST_METHOD": method, "PATH_INFO": path, "QUERY_STRING": query} | {
        f"HTTP_{k.upper()}": v for k, v in headers.items()}
    raw = b"".join(app(environ, start))
    return got["status"], json.loads(raw) if raw else None, got["headers"]


@pytest.fixture
def app(data):
    return api.Application(data / "site", lambda: NOW)


def test_events_and_filters(app):
    status, body, _ = call(app, "/v1/events")
    assert status == 200 and body["page"]["total"] == 2 and body["freshness"]["state"] == "fresh"
    assert body["generated_at"] == "2026-12-26T11:30:00+00:00" and body["model_version"]
    # As fresh as the last collection, not as the last time a file was written.
    assert body["freshness"]["as_of"] == "2026-12-26T11:00:05+00:00"
    for query, ids in (("country=CN", ["ev-1"]), ("status=new", ["ev-2"]), ("company=NVDA", ["ev-1"]),
                       ("since=2026-12-10", ["ev-1"]), ("limit=1&offset=1", ["ev-2"])):
        assert [e["event_id"] for e in call(app, "/v1/events", query)[1]["data"]] == ids
    assert call(app, "/v1/events/ev-2")[1]["data"]["event_id"] == "ev-2"
    found = call(app, "/v1/scenarios", "event_id=chips")[1]["data"]
    assert [s["id"] for s in found] == ["chips-next"]


def test_only_reading_and_only_known_addresses(app):
    for method in ("POST", "PUT", "DELETE", "PATCH", "HEAD"):
        status, _, headers = call(app, "/v1/events", method=method)
        assert status == 405 and headers["Allow"] == "GET"
    for path, query, status in (
            ("/v1/events/none", "", 404), ("/v1/orders", "", 404), ("/v2/events", "", 404),
            ("/v1/impacts/..%2f..", "", 400), ("/v1/impacts/engine", "", 404),
            ("/v1/events", "limit=9999", 400), ("/v1/events", "statu=new", 400),
            ("/v1/events", "since=monday", 400), ("/v1/events", "status=a&status=b", 400)):
        assert call(app, path, query)[0] == status, (path, query)


def test_etag(app, data):
    _, _, headers = call(app, "/v1/events")
    status, body, _ = call(app, "/v1/events", if_none_match=headers["ETag"])
    assert status == 304 and body is None
    path = data / "site" / "events.json"
    write(path, json.loads(path.read_text()) | {"events": []})
    assert call(app, "/v1/events", if_none_match=headers["ETag"])[0] == 200


def test_old_data_is_refused_even_with_an_etag(app):
    tag = call(app, "/v1/events")[2]["ETag"]
    app.files.now = lambda: NOW + timedelta(hours=36)
    status, body, headers = call(app, "/v1/events", if_none_match=tag)
    assert status == 503 and body["error"]["code"] == "stale" and "data" not in body
    assert headers["Retry-After"]
    status, body, _ = call(app, "/v1/events", "allow_stale=1")
    assert status == 200 and body["freshness"]["state"] == "stale"
    assert call(app, "/v1/health")[0] == 200


def test_damaged_future_and_missing_files_are_refused(app, data):
    site = data / "site"

    def code(path="/v1/events", query="allow_stale=1"):
        status, body, _ = call(app, path, query)
        return status, body["error"]["code"]

    assert code("/v1/reactions") == (503, "missing")
    old_health = (site / "health.json").read_text()
    (site / "health.json").unlink()
    assert code(query="") == (503, "unknown_freshness")
    (site / "health.json").write_text(old_health)
    write(site / "events.json", {"generated_at": "2026-12-26T11:30:00Z",
                                 "events": [event(category="gossip")]})
    assert code() == (503, "invalid")
    (site / "events.json").write_text("{")
    assert code() == (503, "unreadable")
    write(site / "links.json", {"generated_at": "2027-12-26T11:30:00Z", "links": []})
    assert code("/v1/links") == (503, "future")


def test_combined_record(app):
    write(app.files.site / "reactions.json", {"generated_at": "2026-12-26T11:30:00Z", "limits": [],
          "events": [{"event_id": i, "title": "", "evidence_class": "inference", "status": "ok",
                      "sources": []} for i in ("chips", "other")]})
    status, body, _ = call(app, "/v1/events/ev-1/intelligence")
    assert status == 200 and schema.errors(body, "intelligence") == []
    data = body["data"]
    found = {c["ticker"]: c for c in data["affected_companies"]}
    assert set(found) == {"NVDA", "AMD"}  # no link found is not an affected company
    assert found["NVDA"]["basis"] == "named in the event"
    assert found["NVDA"]["sales_at_risk_usd_m"] == [1, 2, 3]
    assert found["AMD"]["profit_effect_usd_m"] == [-1, -2, -3]
    assert [s["id"] for s in data["scenarios"]] == ["chips-next"]
    assert {g["part"] for g in data["uncertainty"]["missing_parts"]} == {"channels"}
    assert [r["event_id"] for r in data["market_reaction"]] == ["chips"]
    assert not {"order", "quantity", "target_price", "signal", "score"} & set(data)


def test_over_http(data):
    now = datetime.now(UTC).isoformat(timespec="seconds")
    write(data / "site" / "links.json", {"generated_at": now, "links": []})
    with api.serve(data, port=0) as server:
        threading.Thread(target=server.serve_forever, daemon=True).start()
        base = f"http://127.0.0.1:{server.server_port}/v1"
        with urllib.request.urlopen(f"{base}/links", timeout=5) as r:
            assert r.status == 200 and r.headers["ETag"] and json.load(r)["data"] == []
        with pytest.raises(urllib.error.HTTPError) as no:
            urllib.request.urlopen(urllib.request.Request(f"{base}/links", b"{}"), timeout=5)
        assert no.value.code == 405
        no.value.close()
        server.shutdown()


def test_gather_joins_hand_files_and_published_drafts(tmp_path):
    published = tmp_path / "drafts" / "published"
    published.mkdir(parents=True)
    (published / "new-duty.json").write_text(json.dumps({"id": "new-duty", "assumptions": ["a"]}))
    (published / "hormuz-oil-shock-2026.json").write_text('{"id": "x"}')
    (tmp_path / "shocks").mkdir()
    (tmp_path / "shocks" / "gone.json").write_text("{}")
    names = pipeline.gather(tmp_path)
    made = json.loads((tmp_path / "shocks" / "new-duty.json").read_text())
    assert "No person has checked it" in made["assumptions"][0] and made["assumptions"][1] == "a"
    assert json.loads((tmp_path / "shocks/hormuz-oil-shock-2026.json").read_text())["id"] != "x"
    assert not (tmp_path / "shocks" / "gone.json").exists() and "new-duty.json" in names
