"""The API over an invented data folder. No network and no real key."""

import json
import re
import sqlite3
from datetime import timedelta

import pytest
from api_data import EXPORT, FUEL, NEXT, NOW, OLD, SECTORS, change, make, news
from fastapi.testclient import TestClient

from globalintel.webapi import __main__ as command
from globalintel.webapi.app import create_app
from globalintel.webapi.auth import KAIBO, SCOPES, Audit, Keys, Limiter

BASE = "/api/v1"
EVERY = [f"{BASE}{p}" for p in (
    "/events", f"/events/{FUEL}", f"/events/{FUEL}/timeline", f"/events/{FUEL}/impact",
    f"/events/{FUEL}/companies", f"/events/{FUEL}/graph", "/companies", "/companies/AIRX",
    "/companies/AIRX/scorecard", "/companies/AIRX/network", "/scorecards",
    "/companies/AIRX/exposures", "/companies/AIRX/events", "/companies/AIRX/impact",
    f"/companies/AIRX/impact/{FUEL}", f"/companies/AIRX/impact/{FUEL}/history",
    "/companies/AIRX/event-exposure", "/sectors/Energy/event-exposure", "/impact-matrix",
    f"/events/{FUEL}/evidence", "/companies/AIRX/scorecard/history", "/storylines", "/storylines/line-dispute-cn-us", "/freshness")]


class Clock:
    def __init__(self):
        self.now, self.ticks = NOW, 0.0

    def move(self, **by):
        self.now += timedelta(**by)
        self.ticks += timedelta(**by).total_seconds()


class Site:
    """The app with its own keys, clock and audit log."""

    def __init__(self, folder, environment="development"):
        self.folder, self.clock = folder, Clock()
        self.keys = Keys(folder / "state" / "keys.db", environment, lambda: self.clock.now)
        self.log = folder / "audit.jsonl"
        self.app = create_app(folder / "live", self.keys, Audit(self.log), lambda: self.clock.now,
                              Limiter(lambda: self.clock.ticks))
        self.client = TestClient(self.app, raise_server_exceptions=False)
        self.key_id, self.key = self.keys.create("tester", list(SCOPES), per_minute=6000)

    def get(self, path, key=None, headers=None, **query):
        head = {"Authorization": f"Bearer {key or self.key}"} | (headers or {})
        return self.client.get(BASE + path, params=query, headers=head)

    def data(self, path, **query):
        answer = self.get(path, **query)
        assert answer.status_code == 200, answer.text
        return answer.json()["data"]

    def ids(self, **query):
        return [e["event_id"] for e in self.data("/events", **query)]


def code(answer):
    return answer.status_code, answer.json()["error"]["code"]


@pytest.fixture(scope="module")
def shared(tmp_path_factory):
    """For tests that change nothing."""
    folder = tmp_path_factory.mktemp("api")
    make(folder / "live")
    return Site(folder)


@pytest.fixture
def site(tmp_path):
    make(tmp_path / "live")
    return Site(tmp_path)


# ---------------------------------------------------------------- keys


def test_a_key_is_needed_and_must_be_right(site):
    for path in EVERY + [f"{BASE}/metrics"]:
        answer = site.client.get(path)
        assert code(answer) == (401, "missing_key"), path
        assert answer.headers["www-authenticate"] == "Bearer"
    assert code(site.get("/events", key="nonsense")) == (401, "invalid_key")
    other = site.key[:-1] + ("A" if site.key[-1] != "A" else "B")
    assert code(site.get("/events", key=other)) == (401, "invalid_key")
    basic = site.client.get(f"{BASE}/events", headers={"Authorization": f"Basic {site.key}"})
    assert code(basic) == (401, "missing_key")
    assert code(site.client.get(f"{BASE}/events?api_key={site.key}")) == (401, "missing_key")


def test_a_key_ends_and_can_be_revoked(site):
    key_id, key = site.keys.create("short", ["events:read"], days=1)
    assert site.get("/events", key=key).status_code == 200
    site.clock.move(hours=24)
    assert code(site.get("/events", key=key)) == (401, "expired_key")
    site.keys.revoke(site.key_id)
    assert code(site.get("/events")) == (401, "revoked_key")
    for wrong in (site.key_id, "nobody"):
        with pytest.raises(ValueError, match="no usable key"):
            site.keys.revoke(wrong)
    with pytest.raises(ValueError, match="no usable key"):
        site.keys.rotate(key_id)


def test_rotation_leaves_time_to_change_the_key(site):
    new_id, new = site.keys.rotate(site.key_id, grace_hours=2)
    assert site.get("/events").status_code == site.get("/events", key=new).status_code == 200
    site.clock.move(hours=3)
    assert code(site.get("/events")) == (401, "expired_key")
    assert site.get("/events", key=new).status_code == 200
    rows = {r["key_id"]: r for r in site.keys.listed()}
    assert rows[site.key_id]["replaced_by"] == new_id
    assert rows[new_id]["scopes"] == rows[site.key_id]["scopes"]


def test_a_key_works_in_its_own_environment_only(site):
    live = Site(site.folder, "production")  # the same key file
    assert live.key.startswith("kbi_live_") and site.key.startswith("kbi_dev_")
    assert live.get("/events").status_code == 200
    assert code(live.get("/events", key=site.key)) == (401, "invalid_key")
    assert code(site.get("/events", key=live.key)) == (401, "invalid_key")
    # The other prefix in front of a real key does not help.
    assert code(live.get("/events", key=site.key.replace("kbi_dev", "kbi_live"))) == (
        401, "invalid_key")


def test_each_address_needs_its_permission(site):
    spec = site.app.openapi()["paths"]
    for path in EVERY:
        shape = next(p for p in spec if re.fullmatch(re.sub(r"{\w+}", "[^/]+", p), path) and (
            "{" not in p or p.count("/") == path.count("/")))
        scope = spec[shape]["get"]["x-permission"]
        rest = [s for s in SCOPES if s != scope]
        few, one = (site.keys.create("part", s, per_minute=600)[1] for s in (rest, [scope]))
        short = path.removeprefix(BASE)
        assert code(site.get(short, key=few)) == (403, "missing_permission"), path
        assert site.get(short, key=one).status_code == 200, path
    kaibo = site.keys.create("kaibo", list(KAIBO))[1]
    assert code(site.get("/metrics", key=kaibo)) == (403, "missing_permission")


def test_only_the_hash_of_a_key_is_stored(site):
    secret = site.key.rsplit(f"{site.key_id}_", 1)[1]
    path = site.folder / "state" / "keys.db"
    assert secret.encode() not in path.read_bytes() and path.stat().st_mode & 0o077 == 0
    with sqlite3.connect(path) as con:
        row = con.execute("SELECT * FROM api_key").fetchone()
    con.close()
    assert not any(secret in str(v) for v in row)
    assert not any("secret_sha256" in r for r in site.keys.listed())


def test_a_key_is_never_logged(site):
    site.get("/events", q=site.key)  # by mistake in the address
    site.get("/events", headers={"X-Request-Id": site.key})
    site.client.get(f"{BASE}/companies/{site.key}", headers={"Authorization": site.key})
    site.client.get(f"{BASE}/{site.key}")
    site.get("/companies", key=site.key + "x")
    text = site.log.read_text()
    assert len(text.splitlines()) == 5 and site.key not in text
    assert site.key.rsplit("_", 1)[1] not in text
    first = json.loads(text.splitlines()[0])
    assert (first["service"], first["key_id"], first["status"]) == ("tester", site.key_id, 400)


def test_bad_settings_for_a_key_are_refused(site):
    for name, scopes, more in (("Upper", ["events:read"], {}), ("ok", ["orders:write"], {}),
                               ("ok", [], {}), ("ok", ["events:read"], {"days": 0}),
                               ("ok", ["events:read"], {"per_minute": 0})):
        with pytest.raises(ValueError):
            site.keys.create(name, scopes, **more)
    with pytest.raises(ValueError, match="environment"):
        Keys(site.folder / "x.db", "test")


# ---------------------------------------------------------------- limits and methods


def test_nothing_can_be_written(shared):
    assert all(s.endswith(":read") for s in SCOPES)
    for path, item in shared.app.openapi()["paths"].items():
        assert set(item) == {"get"}, path
    for path in EVERY:
        for method in ("POST", "PUT", "PATCH", "DELETE"):
            answer = shared.client.request(method, path, headers={
                "Authorization": f"Bearer {shared.key}"})
            assert code(answer) == (405, "read_only"), (method, path)


def test_the_limit_is_per_key(site):
    one, two = (site.keys.create(n, ["events:read"], per_minute=3)[1] for n in ("one", "two"))
    left = [site.get("/events", key=one).headers["ratelimit-remaining"] for _ in range(3)]
    assert left == ["2", "1", "0"]
    no = site.get("/events", key=one)
    assert code(no) == (429, "rate_limited") and no.json()["error"]["retryable"]
    assert int(no.headers["retry-after"]) >= 20 and no.headers["ratelimit-limit"] == "3"
    assert site.get("/events", key=two).status_code == 200
    site.clock.move(seconds=int(no.headers["retry-after"]))
    assert site.get("/events", key=one).status_code == 200


def test_guessing_keys_is_slowed_down(site):
    got = [site.get("/events", key="guess").status_code for _ in range(61)]
    assert got == [401] * 60 + [429]
    assert int(site.get("/events", key="guess").headers["retry-after"]) >= 1
    assert site.get("/events").status_code == 200  # a good key from the same place still works


# ---------------------------------------------------------------- pages, filters, order


@pytest.mark.parametrize("path", ["/events", "/companies", "/scorecards", "/impact-matrix",
                                  f"/events/{FUEL}/companies", "/sectors/Energy/event-exposure"])
def test_pages_join_to_the_whole_list(shared, path):
    def items(body):
        return body["data"]["rows"] if path == "/impact-matrix" else body["data"]
    whole, seen, cursor = shared.get(path).json(), [], None
    assert whole["page"]["next_cursor"] is None
    while True:
        body = shared.get(path, limit=2, **({"cursor": cursor} if cursor else {})).json()
        assert len(items(body)) <= 2 and body["page"]["total"] == whole["page"]["total"]
        seen += items(body)
        cursor = body["page"]["next_cursor"]
        if not cursor:
            break
    assert seen == items(whole) and len(seen) == whole["page"]["total"]


def test_a_cursor_belongs_to_one_question_and_one_state(site):
    cursor = site.get("/events", limit=1, status="new").json()["page"]["next_cursor"]
    assert site.get("/events", limit=1, status="new", cursor=cursor).status_code == 200
    assert site.get("/events", limit=2, status="new", cursor=cursor).status_code == 200
    for path, query in (("/events", {"status": "developing"}), ("/events", {}),
                        ("/companies", {"status": "new"})):
        assert site.get(path, cursor=cursor, **query).status_code == 400
    for bad in ("x", "e30=", "W10=", "bnVsbA==", "é"):
        assert code(site.get("/events", status="new", cursor=bad)) == (400, "invalid_cursor")
    change(site.folder / "live", "events", generated_at="2026-12-26T11:30:00+00:00")
    no = site.get("/events", limit=1, status="new", cursor=cursor)
    assert code(no) == (409, "data_changed") and no.json()["error"]["retryable"]


@pytest.mark.parametrize(("query", "expected"), [
    ({"type": "news"}, {"ev-strait", "ev-china", "ev-rumour"}),
    ({"type": "assessed_measure"}, {FUEL, EXPORT, NEXT, OLD}),
    ({"category": "disaster"}, {"ev-china"}), ({"country": "cn"}, {"ev-china"}),
    ({"region": "latin_america"}, {"ev-rumour"}), ({"status": "proposed"}, {NEXT}),
    ({"status": "ended"}, {OLD}), ({"min_severity": 0.85}, {"ev-strait"}),
    ({"min_economic_significance": 0.5}, {"ev-strait", "ev-china"}),
    ({"since": "2026-12-26"}, set()), ({"since": "2026-12-23"}, {"ev-china", "ev-strait", FUEL}),
    ({"until": "2026-12-15"}, {"ev-rumour"}),
    ({"min_confidence": "high"}, {FUEL, EXPORT, NEXT, OLD}),
    ({"industry": "air"}, {FUEL, "ev-strait"}), ({"industry": "energy"}, {FUEL, "ev-strait"}),
    ({"company": "airx"}, {"ev-strait", FUEL, NEXT, OLD}),
    ({"has_figures": True}, {FUEL, EXPORT, NEXT, OLD, "ev-strait"}),
    ({"has_figures": False}, {"ev-china", "ev-rumour"})])
def test_event_filters(shared, query, expected):
    assert set(shared.ids(**query)) == expected


def test_event_order(shared):
    assert shared.ids(sort="severity")[:2] == shared.ids(sort="economic_significance")[:2] == [
        "ev-strait", "ev-china"]
    times = [e["latest_development"] for e in shared.data("/events")]
    assert times == sorted(times, reverse=True)


@pytest.mark.parametrize(("query", "expected"), [
    ({}, ["OILX", "AIRX", "REFX"]), ({"sort": "confidence"}, ["OILX", "AIRX", "REFX"]),
    ({"sort": "relevance"}, ["OILX", "AIRX", "REFX"]), ({"direction": "positive"}, ["OILX"]),
    ({"direction": "mixed"}, ["REFX"]), ({"min_magnitude": 60}, ["OILX"]),
    ({"max_magnitude": 55}, ["REFX"]), ({"min_confidence": "medium"}, ["OILX", "AIRX"]),
    ({"sector": "energy"}, ["OILX", "REFX"]), ({"exposure_type": "supply_chain"}, ["AIRX"]),
    ({"exposure_type": "gain"}, ["OILX", "REFX"]), ({"time_horizon": "short_term"}, []),
    ({"direction": "unknown"}, ["CHPX", "HLDX", "SHPX"])])
def test_company_filters_of_an_event(shared, query, expected):
    found = [r["company"]["ticker"] for r in shared.data(f"/events/{FUEL}/companies", **query)
             if r["company"]["ticker"] != "SOFX"]
    assert found == expected


@pytest.mark.parametrize(("query", "expected"), [
    ({}, "CHPX AIRX SOFX REFX OILX HLDX SHPX"),
    ({"sort": "highest"}, "OILX REFX SOFX AIRX CHPX HLDX SHPX"),
    ({"sort": "ticker"}, "AIRX CHPX OILX REFX SOFX HLDX SHPX"),
    ({"sort": "largest_change"}, "AIRX CHPX OILX REFX SOFX HLDX SHPX"),
    ({"min_score": 80}, "OILX"), ({"max_score": 21}, "CHPX AIRX"),
    ({"min_confidence": "medium"}, "CHPX AIRX OILX"), ({"sector": "technology"}, "CHPX SOFX")])
def test_scorecard_filters(shared, query, expected):
    assert [c["ticker"] for c in shared.data("/scorecards", **query)] == expected.split()


def test_other_filters(shared):
    assert [c["ticker"] for c in shared.data("/companies", q="invented o")] == ["OILX"]
    assert [c["ticker"] for c in shared.data("/companies", q="chpx")] == ["CHPX"]
    assert len(shared.data("/companies", sector="Energy")) == 2
    assert shared.data("/companies/AIRX/exposures") == []
    old = shared.data("/companies/AIRX/exposures", current_only=False)
    assert [(d["counterpart"], d["current"]) for d in old] == [("country:DE", False)]
    assert len(shared.data("/companies/CHPX/exposures")) == 2
    assert [d["stated_by"] for d in shared.data("/companies/CHPX/exposures", kind="supplier")] == [
        "counterpart"]
    assert len(shared.data("/companies/CHPX/exposures", min_confidence="high")) == 1


def test_the_network_with_its_dates(shared):
    rows = shared.data("/network")
    assert len(rows) == 3 and all(r["relation_id"].startswith("rel_") for r in rows)
    assert {r["evidence_class"] for r in rows} == {1}
    assert len(shared.data("/network", current_only=False)) == 4
    published = rows[0]["known_from"]
    assert len(shared.data("/network", at=published)) == 3
    assert shared.data("/network", at="2001-01-01") == []
    assert shared.data("/companies/CHPX/exposures", at="2001-01-01") == []
    assert shared.data("/companies/CHPX")["known"] is None  # made before this was measured


def test_which_events_name_a_company(shared):
    now = [e["event_id"] for e in shared.data("/companies/AIRX/events")]
    everything = [e["event_id"] for e in shared.data(
        "/companies/AIRX/events", include_inactive=True)]
    assert now == [FUEL, "ev-strait"] and set(everything) == {FUEL, NEXT, OLD, "ev-strait"}


def test_wrong_questions_are_named(shared):
    for path, query in (("/events", {"statu": "new"}), ("/events", {"limit": 0}),
                        ("/events", {"limit": 201}), ("/events", {"sort": "price"}),
                        ("/events", {"since": "monday"}), ("/events", {"country": "China"}),
                        ("/events/a%20b", {}), ("/evidence/x", {}),
                        ("/scorecards", {"min_score": 101}),
                        ("/companies/AIRX/scorecard", {"horizon": "1d"})):
        answer = shared.get(path, **query)
        assert code(answer) == (400, "invalid_request"), (path, query)
        assert answer.json()["error"]["details"] or "since" in query
    for path, word in (("/events/none", "event_not_found"), ("/companies/ZZZ", "company_not_found"),
                       ("/orders", "not_found"),
                       ("/sectors/Magic/event-exposure", "sector_not_found"),
                       ("/events/ev-china/impact", "not_assessed"),
                       ("/evidence/src_0000000000000000", "evidence_not_found")):
        assert code(shared.get(path)) == (404, word), path


# ---------------------------------------------------------------- caching, age and gaps


def test_etag(site):
    first = site.get("/events")
    same = site.get("/events", headers={"If-None-Match": first.headers["etag"]})
    assert same.status_code == 304 and not same.content
    assert same.headers["etag"] == first.headers["etag"]
    weak = site.get("/events", headers={"If-None-Match": f'"x", W/{first.headers["etag"]}'})
    assert weak.status_code == 304
    assert site.get("/events", limit=1).headers["etag"] != first.headers["etag"]
    # A key without the right gets no 304 either.
    few = site.keys.create("few", ["graph:read"])[1]
    no = site.get("/events", key=few, headers={"If-None-Match": first.headers["etag"]})
    assert no.status_code == 403
    make(site.folder / "live", [news("ev-new", "Something new")])
    changed = site.get("/events", headers={"If-None-Match": first.headers["etag"]})
    assert changed.status_code == 200
    assert changed.headers["x-data-version"] != first.headers["x-data-version"]


def test_old_data_says_so(site):
    fresh = site.get("/events", require_fresh=True)
    assert fresh.json()["meta"]["freshness"] == {
        "state": "fresh", "as_of": "2026-12-26T11:00:00+00:00",
        "fresh_until": "2026-12-27T23:00:00+00:00", "max_age_hours": 36}
    site.clock.move(hours=37)
    old = site.get("/events")
    assert old.status_code == 200 and old.headers["x-data-freshness"] == "stale"
    assert old.json()["meta"]["freshness"]["state"] == "stale"
    no = site.get("/events", require_fresh=True)
    assert code(no) == (503, "stale_data") and int(no.headers["retry-after"]) > 0
    assert no.json()["error"]["freshness"]["state"] == "stale" and "data" not in no.json()
    tagged = site.get("/events", require_fresh=True, headers={"If-None-Match": old.headers["etag"]})
    assert tagged.status_code == 503
    assert site.client.get(f"{BASE}/health").json()["status"] == "degraded"


def test_news_is_as_old_as_its_collection(site):
    live = site.folder / "live"
    change(live, "health", collected_at="2026-12-20T00:00:00+00:00")
    assert site.get("/companies/AIRX/scorecard").json()["meta"]["freshness"]["state"] == "stale"
    assert site.get("/companies/AIRX").json()["meta"]["freshness"]["state"] == "fresh"
    change(live, "health", collected_at=None)
    answer = site.get("/events", type="news")
    assert answer.json()["meta"]["freshness"]["state"] == "unknown"
    assert code(site.get("/events", require_fresh=True)) == (503, "stale_data")
    change(live, "companies", generated_at="2027-06-01T00:00:00+00:00")  # a wrong clock
    assert site.get("/companies").json()["meta"]["freshness"]["state"] == "unknown"


def test_a_missing_or_damaged_part_is_named_and_the_rest_works(site):
    live = site.folder / "live" / "site"
    (live / "scorecards.json").unlink()
    no = site.get("/companies/AIRX/scorecard")
    assert code(no) == (503, "part_unavailable")
    assert no.json()["error"]["details"] == ["scorecards: missing"]
    assert site.get(f"/events/{FUEL}/companies").status_code == 200
    (live / "events.json").write_text("{half")
    body = site.get("/events").json()
    assert {e["type"] for e in body["data"]} == {"assessed_measure"}
    assert not body["meta"]["complete"]
    assert [(g["part"], g["code"]) for g in body["meta"]["gaps"]] == [("events", "unreadable")]
    assert code(site.get("/events/ev-china")) == (503, "part_unavailable")  # not "there is none"
    (live / "impacts" / f"{EXPORT}.json").write_text('{"id": "x"}')
    body = site.get("/companies/CHPX/impact").json()
    assert ("impacts/chip-limit", "invalid") in {
        (g["part"], g["code"]) for g in body["meta"]["gaps"]}
    assert code(site.get(f"/events/{EXPORT}")) == (503, "part_unavailable")
    with (site.folder / "live" / "ledger.jsonl").open("a") as out:
        out.write('{"cut')
    health = site.client.get(f"{BASE}/health").json()
    assert health["status"] == "degraded"
    assert {g["part"] for g in health["gaps"]} == {"scorecards", "events", "impacts/chip-limit",
                                                  "ledger"}


def test_an_empty_folder_is_unavailable_but_alive(tmp_path):
    site = Site(tmp_path)
    assert site.client.get(f"{BASE}/health").json()["status"] == "unavailable"
    assert site.client.get(f"{BASE}/health/live").json() == {"status": "ok"}
    assert code(site.get("/events")) == (503, "part_unavailable")
    assert code(site.get("/companies/AIRX/scorecard")) == (503, "part_unavailable")


# ---------------------------------------------------------------- meaning


def test_unknown_is_not_zero(shared):
    unknown = shared.data(f"/companies/HLDX/impact/{FUEL}")
    assert unknown["assessment"]["direction"] == "unknown"
    assert unknown["assessment"]["coverage"] == "not_assessed"
    assert unknown["assessment"]["overall_magnitude"] is None
    assert set(unknown["figures"].values()) == {None}
    none = shared.data(f"/companies/SHPX/impact/{FUEL}")["assessment"]
    assert none["coverage"] == "no_link_found"
    small = shared.data(f"/companies/SOFX/impact/{FUEL}")["assessment"]
    assert (small["direction"], small["coverage"]) == ("neutral", "below_floor")
    card = shared.data("/companies/HLDX/scorecard")
    assert card["score"] is None and card["confidence"] == "insufficient"


def test_both_sides_are_shown(shared):
    both = shared.data(f"/companies/REFX/impact/{FUEL}")
    assert both["assessment"]["direction"] == "mixed"
    assert both["assessment"]["positive_magnitude"] > 0 < both["assessment"]["negative_magnitude"]
    assert {(e["type"], e["usd"]) for e in both["exposures"]} == {
        ("own_costs", -600e6), ("gain", 550e6)}
    assert both["figures"]["profit_effect_usd"]["central"] == -50e6
    totals = shared.data(f"/events/{FUEL}/impact")
    assert totals["gains_usd"]["central"] == 2550e6 and totals["costs_usd"]["central"] < 0
    for ticker in SECTORS:
        card = shared.data(f"/companies/{ticker}/scorecard")
        assert {"positive", "negative"} <= card.keys()


def test_no_field_calls_a_score_a_probability(shared):
    def walk(node, where=""):
        if isinstance(node, dict):
            for key, value in node.items():
                assert not re.search("prob|chance|likel|odds", key) or key == "not_a_probability", (
                    where, key)
                walk(value, f"{where}.{key}")
        elif isinstance(node, list):
            for value in node:
                walk(value, where)
        elif isinstance(node, str):
            for said in re.findall(r"[^.]*\bprobabilit\w*", node):
                assert re.search(r"\b(?:not?|never|none)\b", said, re.IGNORECASE), (where, node)
    walk(shared.app.openapi())
    for path in EVERY:
        walk(shared.client.get(path, headers={"Authorization": f"Bearer {shared.key}"}).json())


@pytest.mark.parametrize("query", [{}, {"include": "all_companies"}, {"min_confidence": "high"},
                                   {"relationship": "speculative"}])
def test_every_edge_of_a_graph_ends_at_a_node(shared, query):
    graph = shared.data(f"/events/{FUEL}/graph", **query)
    ids = [n["id"] for n in graph["nodes"]]
    assert len(ids) == len(set(ids)) and f"event:{FUEL}" in ids
    assert all(e["source"] in ids and e["target"] in ids for e in graph["edges"])
    if query.get("include"):
        assert {"company:AIRX", "company:OILX", "company:REFX"} <= set(ids)
    if query.get("relationship"):
        assert [e["direction"] for e in graph["edges"]] == ["unknown"]
        assert graph["edges"][0]["usd"] is None


def test_network_of_a_company(shared):
    card = shared.data("/companies/SOFX/scorecard")
    net = shared.data("/companies/SOFX/network")
    ids = {n["id"] for n in net["nodes"]}
    assert all(e["source"] in ids and e["target"] in ids for e in net["edges"])
    assert {"event:ev-china", "country:CN", "company:CHPX", "company:SOFX"} <= ids
    into = sum(e["negative_pct_sales"] for e in net["edges"] if e["target"] == "company:SOFX")
    assert into == pytest.approx(card["negative"]["pct_sales"], abs=1e-4)


def test_scorecard_answer(shared):
    card = shared.data("/companies/airx/scorecard")
    assert card["score"] == 21 and card["score_low"] <= 21 <= card["score_high"]
    assert card["drivers"][0]["direction"] == "negative" and card["drivers"][0]["evidence_ids"]
    assert card["could_come_next"][0]["event_id"] == NEXT
    assert "not" in card["method"]["not_a_probability"]


def test_matrix(shared):
    whole = shared.data("/impact-matrix")
    assert {e["event_id"] for e in whole["events"]} == {FUEL, EXPORT}  # in force only
    assert len(whole["rows"]) == len(SECTORS)
    cells = {(r["company"]["ticker"], c["event_id"]) for r in whole["rows"] for c in r["cells"]}
    assert cells == {(t, FUEL) for t in ("AIRX", "OILX", "REFX", "SOFX")} | {("CHPX", EXPORT)}
    big = shared.data("/impact-matrix", min_magnitude=60)
    assert [r["company"]["ticker"] for r in big["rows"]] == ["CHPX", "OILX"]
    some = shared.data("/impact-matrix", event_id=["ev-strait", NEXT], ticker=["AIRX", "hldx"])
    assert [e["event_id"] for e in some["events"]] == [FUEL, NEXT]
    assert [len(r["cells"]) for r in some["rows"]] == [2, 0]
    assert len(shared.data("/impact-matrix", include_inactive=True)["events"]) == 4


def test_sector_and_company_across_events(shared):
    rows = shared.data("/sectors/energy/event-exposure")
    assert rows[0]["event"]["event_id"] == FUEL and rows[0]["companies"] == 2
    assert [c["ticker"] for c in rows[0]["most_affected"]] == ["OILX", "REFX"]
    assert rows[0]["companies_by_direction"] == {
        "positive": 1, "negative": 0, "mixed": 1, "neutral": 0, "unknown": 0}
    seen = shared.data("/companies/AIRX/event-exposure")["events"]
    assert {r["event"]["event_id"]: r["assessment"]["coverage"] for r in seen} == {
        FUEL: "estimated", EXPORT: "no_link_found"}
    overlap = shared.data("/companies/AIRX/event-exposure", include_inactive=True)["may_overlap"]
    assert [set(group) for group in overlap] == [{NEXT, OLD}]
    total = shared.data("/companies/AIRX/impact")
    assert total["total_usd"] is None and total["events_assessed"] == 1
    assert total["largest_negative"]["usd"] == -1000e6 and total["largest_positive"] is None


def test_history(shared):
    found = shared.data(f"/companies/AIRX/impact/{FUEL}/history")["versions"]
    assert [v["profit_effect_usd"]["central"] for v in found] == [-700e6, -1000e6]
    assert [v["change_central_usd"] for v in found] == [None, -300e6]
    assert len({v["record_hash"] for v in found}) == 2
    none = shared.data(f"/companies/OILX/impact/{FUEL}/history")["versions"]
    assert [v["profit_effect_usd"] for v in none] == [None, None]
    kinds = [s["kind"] for s in shared.data(f"/events/{FUEL}/timeline")]
    assert kinds == ["first_public", "new_event", "assessment", "assessment"]


def test_evidence_can_be_followed(shared):
    event = shared.data("/events/ev-merged")  # the old id leads to the event it was joined with
    assert event["event_id"] == "ev-china"
    card = shared.data("/companies/CHPX/scorecard")
    ids = next(d for d in card["drivers"] if d["event_id"] == "ev-china")["evidence_ids"]
    found = [shared.data(f"/evidence/{i}") for i in ids]
    assert [f["kind"] for f in found] == ["source", "company_link"]
    assert found[1]["quote"] == "CHPX names country:CN."


# ---------------------------------------------------------------- running it


def test_metrics_and_health(site):
    site.get("/events")
    site.client.get(f"{BASE}/events")
    body = site.get("/metrics").json()
    assert body["by_status"] == {"200": 1, "401": 1} and body["auth_failures"] == 1
    assert body["by_route"] == {f"{BASE}/events": 2} and body["latency_ms_p95"] > 0
    health = site.client.get(f"{BASE}/health").json()
    assert health["status"] == "ok" and health["release_stage"] == "preview"


def test_a_request_can_be_followed(site):
    trace = "4bf92f3577b34da6a3ce929d0e0e4736"
    answer = site.get("/events/none", headers={
        "X-Request-Id": "kaibo-run-0001", "traceparent": f"00-{trace}-00f067aa0ba902b7-01"})
    assert answer.headers["x-request-id"] == answer.json()["request_id"] == "kaibo-run-0001"
    assert answer.headers["traceparent"].split("-")[1] == trace
    line = json.loads(site.log.read_text().splitlines()[-1])
    assert (line["request_id"], line["trace_id"], line["status"]) == ("kaibo-run-0001", trace, 404)
    assert line["route"] == f"{BASE}/events/{{event_id}}"
    for bad in ("short", "a b c d e f g h", "x" * 65):
        made = site.get("/events", headers={"X-Request-Id": bad, "traceparent": "zz"})
        assert re.fullmatch("[0-9a-f]{24}", made.headers["x-request-id"])
        assert re.fullmatch("00-[0-9a-f]{32}-[0-9a-f]{16}-01", made.headers["traceparent"])


def test_a_failure_on_our_side_tells_nothing_about_it(site, monkeypatch):
    def broken():
        raise RuntimeError(f"/secret/path {site.key}")
    monkeypatch.setattr(site.app.state.store, "current", broken)
    answer = site.get("/events")
    assert code(answer) == (500, "internal_error")
    assert "secret" not in answer.text + site.log.read_text()
    assert '"error": "RuntimeError"' in site.log.read_text()


def test_outside_this_machine_tls_is_needed(tmp_path, monkeypatch, capsys):
    started = []
    monkeypatch.setattr("uvicorn.run", lambda app, **k: started.append(k))
    base = ["--state", str(tmp_path / "s"), "serve", "--data", str(tmp_path)]
    for environment in ("production", "development"):
        for host in ("0.0.0.0", "10.0.0.5", "example.org", "::"):
            assert command.main([*base, "--environment", environment, "--host", host]) == 2
    assert "needs TLS" in capsys.readouterr().err and not started
    assert command.main([*base, "--host", "0.0.0.0", "--tls-cert", "c"]) == 2  # half is not enough
    for more in ([], ["--host", "::1"], ["--host", "0.0.0.0", "--behind-tls-proxy"],
                 ["--host", "0.0.0.0", "--tls-cert", "c", "--tls-key", "k"]):
        assert command.main([*base, "--environment", "production", *more]) == 0
    assert [k["workers"] for k in started] == [1] * 4 and started[3]["ssl_certfile"] == "c"


def test_keys_on_the_command_line(tmp_path, capsys):
    def run(*words):
        done = command.main(["--state", str(tmp_path), "keys", *words])
        return done, capsys.readouterr()
    done, said = run("create", "--service", "kaibo", "--environment", "production")
    key_id, key = re.search(r"id  (\w+)\nkey (\S+)", said.out).groups()
    assert done == 0 and key.startswith("kbi_live_")
    _, said = run("list", "--environment", "production")
    assert key_id in said.out and key not in said.out and " ".join(sorted(KAIBO)) in said.out
    assert run("revoke", key_id)[0] == 2  # it belongs to production, not to development
    assert run("revoke", key_id, "--environment", "production")[0] == 0
    assert run("rotate")[0] == 2


def test_events_by_how_much_business_they_touch(shared):
    rows = shared.data("/events", sort="reach")
    assert len(rows) == len(shared.data("/events"))
    one = shared.data(f"/events/{rows[0]['event_id']}")
    assert one["reach"] is None or one["reach"]["rank"] == 1
