"""The questions of kaibo, asked to the real server over invented data."""

import json
import subprocess
import sys

import fixture_data as data
import pytest
from api_process import CLIENT_PATHS
from kaibo_client import questions as q
from kaibo_intel_client import (
    Client,
    ContextReader,
    DataChanged,
    NotAssessed,
    NotFound,
    Status,
)


@pytest.fixture(scope="module")
def client(api, key):
    with Client(api.url, key) as found:
        yield found


def test_latest_significant_events(client):
    found = q.latest_significant_events(client)
    ids = [e["event_id"] for e in found]
    assert set(ids) == {data.NEWS, data.FUEL, data.EXPORT}  # no rumour and no ended duty
    assert [e["at"] for e in found] == sorted((e["at"] for e in found), reverse=True)


def test_companies_exposed_to_an_event(client):
    found = {c["ticker"]: c for c in q.exposed_companies(client, data.FUEL)}
    assert found["TSTA"]["direction"] == "negative"
    assert found["TSTB"]["direction"] == "positive"
    assert found["TSTC"]["direction"] == "mixed"
    assert found["TSTE"]["direction"] == "neutral"
    assert not {"TSTD", "TSTG"} & found.keys()  # unknown, so not listed as exposed
    assert q.exposed_companies(client, data.NEWS) == q.exposed_companies(client, data.FUEL)


def test_impact_of_a_ticker(client):
    found = {i["event_id"]: i for i in q.impact_of(client, "TSTA")}
    assert found[data.FUEL]["profit_effect_usd"] == -940e6
    assert found[data.FUEL]["net"] == "negative"
    assert found[data.EXPORT]["coverage"] == "no_link_found"
    assert found[data.EXPORT]["profit_effect_usd"] is None  # unknown, not 0
    assert data.OLD not in found


def test_the_score_of_a_company(client):
    found = q.score_of(client, "TSTA")
    assert 0 < found["low"] < found["score"] < found["high"] < 50
    assert found["change"] == found["score"] - 50  # the test history says 50 for yesterday
    assert [(d["event_id"], d["kind"]) for d in found["drivers"]] == [
        (data.FUEL, "measure"), (data.QUAKE, "news")]
    assert found["could_come_next"] == [{"event_id": data.QUAKE, "title": "Dearer test fuel",
                                         "status": "Possible next step", "score_if": None}]
    assert q.score_of(client, "TSTB")["score"] > 50
    planned = q.score_of(client, "TSTC")
    assert [n["event_id"] for n in planned["could_come_next"]] == [data.PLAN]
    assert planned["could_come_next"][0]["score_if"] < planned["score"]
    only_news = q.score_of(client, "TSTD")
    assert only_news["score"] < 50
    assert only_news["without_news"] is None
    nothing = q.score_of(client, "TSTG")
    assert (nothing["score"], nothing["confidence"]) == (None, "insufficient")  # not 50
    assert "not a probability" in client.get_scorecard("TSTA").meta.notice
    with pytest.raises(NotFound):
        client.get_scorecard("NOPE")


def test_the_network_of_a_company(client):
    def lines(ticker):
        return {(e["from"], e["to"]): e["event_ids"] for e in q.network_of(client, ticker)}

    quake = "Test earthquake hits Qatar, blackout nationwide"
    assert lines("TSTA") == {
        ("Test fuel price shock", "A dearer raw material raises costs"): [data.FUEL],
        ("A dearer raw material raises costs", "Test Airline (synthetic)"): [data.FUEL],
        (quake, "QA"): [data.QUAKE], ("QA", "Test Airline (synthetic)"): [data.QUAKE]}
    # By way of its supplier.
    assert lines("TSTE")["Test Software (synthetic)", "Test Bank (synthetic)"] == [data.QUAKE]
    assert lines("TSTG") == {}
    for ticker, *_ in data.FIRMS:
        net, card = client.get_company_network(ticker).data, client.get_scorecard(ticker).data
        assert net.score == card.score
        assert {i for e in net.edges for i in e.event_ids} == {d.event_id for d in card.drivers}


def test_the_list_of_scores(client):
    found = client.collect(client.list_scorecards, limit=3)
    assert len(found) == len(data.FIRMS)
    known = [c.score for c in found[:-1]]
    assert known == sorted(known)
    assert (found[-1].ticker, found[-1].score) == ("TSTG", None)
    assert all(c.score == client.get_scorecard(c.ticker).data.score for c in found)
    assert "TSTG" not in {c["ticker"] for c in q.lowest_scores(client)}
    assert {c.ticker for c in client.list_scorecards(sector="Energy").data} == {"TSTB", "TSTC"}
    assert [c.ticker for c in client.list_scorecards(min_score=51).data] == ["TSTB"]
    assert client.list_scorecards(sort="highest", limit=1).data[0].ticker == "TSTB"


def test_events_that_affect_a_company(client):
    assert q.events_of_company(client, "TSTA") == [data.FUEL, data.NEWS]
    assert q.events_of_company(client, "TSTF") == [data.EXPORT, data.FUEL]


def test_gains_and_losses_stay_apart(client):
    assert q.gains_and_losses(client, "TSTC", data.FUEL) == {
        "positive": {"gain": 650e6}, "negative": {"own_costs": -700e6}}


def test_the_path_from_event_to_company(client):
    found = q.paths(client, data.FUEL, "TSTA")
    assert found == [["Test fuel price shock", "A dearer raw material raises costs", "QA",
                      "Test fuel", "Test air transport", "Test Airline"]]


def test_change_since_the_last_version(client):
    found = q.change_since_last_version(client, "TSTA", data.FUEL)
    assert found["change_usd"] == -240e6
    assert (found["from_version"], found["to_version"]) == (1, 2)
    assert q.change_since_last_version(client, "TSTF", data.EXPORT) is None


def test_evidence(client):
    found = q.evidence_for(client, "TSTA", data.FUEL)
    assert {e["kind"] for e in found} == {"source", "company_link"}
    assert any(e["quote"] and "test country" in e["quote"] for e in found)
    assert all(e["url"].startswith("https://") for e in found)


def test_freshness(client):
    found = q.freshness(client)
    assert {"events", "impacts", "companies", "links", "channels"} <= found.keys()
    assert all(f["problem"] is None for f in found.values())


def test_low_confidence_conclusions(client):
    found = {i["ticker"]: i for i in q.low_confidence(client, data.FUEL)}
    assert "TSTA" not in found  # its own filing is used
    assert found["TSTC"]["confidence"] == "low"
    assert any("assume" in why for why in found["TSTC"]["why"])
    assert found["TSTD"]["confidence"] == "insufficient"


def test_context_for_kaibo(client):
    found = ContextReader(client).read(["TSTA", "TSTB", "TSTC", "TSTD", "TSTF", "TSTG", "NOPE"])
    assert {t: c.status.value for t, c in found.items()} == {
        "TSTA": "ok", "TSTB": "ok", "TSTC": "ok", "TSTD": "partial", "TSTF": "ok",
        "TSTG": "not_covered", "NOPE": "not_covered"}
    a = found["TSTA"]
    assert a.positive == ()
    assert sorted(p.usd for p in a.negative) == [-900e6, -40e6]
    assert [n.event_id for n in a.unknown] == [data.EXPORT]
    assert a.confidence == "medium"
    assert a.evidence_ids
    assert a.freshness.state == "fresh"
    assert len(found["TSTC"].positive) == len(found["TSTC"].negative) == 1
    assert [p.kind for p in found["TSTF"].negative if p.event_id == data.EXPORT] == ["sales"]
    assert found["TSTG"].positive is None
    assert found["TSTG"].score is None
    assert a.score == client.get_scorecard("TSTA").data.score
    assert [d.event_id for d in a.drivers] == [data.FUEL, data.QUAKE]
    assert a.drivers[1].evidence_ids
    assert client.get_evidence(a.drivers[1].evidence_ids[0]).data.url
    # News reaches it, but no event has a figure for it.
    assert found["TSTD"].positive is None
    assert found["TSTD"].score < 50


def test_every_other_operation_answers_in_the_agreed_shape(client, api):
    """Together with the questions, this reads each operation once from the real server."""
    assert client.get_live().status == "ok"
    assert client.get_health().status == "ok"
    assert client.get_event(data.NEWS).data.assessment_id == data.FUEL
    assert client.get_event_impact(data.FUEL).data.companies_assessed == 7
    assert client.get_event_timeline(data.FUEL).data[-1].kind in ("assessment", "new_event")
    assert client.get_company("TSTG").data.accounts is None
    assert client.list_company_exposures("TSTA").data[0].counterpart == "country:QA"
    assert client.get_company_event_exposure("TSTA").data.company.ticker == "TSTA"
    assert client.list_sector_event_exposure("Energy").data[0].event.event_id == data.FUEL
    assert client.get_event_graph(data.FUEL, include="all_companies").data.nodes
    pages = client.collect(client.list_companies, limit=2)
    assert [c.ticker for c in pages] == [f[0] for f in data.FIRMS]
    rows = client.collect(client.get_impact_matrix, limit=3,
                          ticker=["TSTA", "TSTB", "TSTC", "TSTD"])
    assert [len(r.cells) for r in rows] == [1, 1, 1, 0]
    with Client(api.url, api.key("--scope", "ops:read")[1]) as operator:
        assert operator.get_metrics().requests > 0
    with pytest.raises(NotAssessed):
        client.get_event_impact("test-news-rumour")
    with pytest.raises(NotFound) as wrong:
        client.get_event("no-such-event")
    assert not isinstance(wrong.value, NotAssessed)
    assert wrong.value.request_id


def test_an_unchanged_answer_comes_from_the_cache_and_the_id_reaches_the_audit_log(client, api):
    first = client.get_company("TSTA")
    second = client.get_company("TSTA")
    assert second.data == first.data
    # Around a full minute the server may make the answer again, but it is then the same.
    assert second.call.from_cache
    log = [json.loads(line) for line in (api.home / "audit.jsonl").read_text().splitlines()]
    mine = next(e for e in log if e["request_id"] == second.call.request_id)
    assert (mine["status"], mine["trace_id"]) == (304, second.call.traceparent.split("-")[1])


def test_data_that_changes_between_two_pages(own_api):
    with Client(own_api.url, own_api.key()[1]) as client:
        items = client.iterate(client.list_companies, limit=2)
        next(items), next(items)
        path = own_api.data / "site" / "companies.json"
        path.write_text(path.read_text() + "\n")
        with pytest.raises(DataChanged):
            next(items)
        assert len(client.collect(client.list_companies, limit=2)) == 7


def test_the_program_prints_all_answers(api, key):
    done = subprocess.run(
        [sys.executable, "-m", "kaibo_client", "--url", api.url, "--ticker", "TSTA", "--event",
         data.FUEL], check=False, capture_output=True, text=True, timeout=30,
        env={"KAIBO_INTEL_API_KEY": key, "PYTHONPATH": ":".join(map(str, CLIENT_PATHS))})
    assert done.returncode == 0, done.stderr
    assert done.stdout.count("\n# ") == 13
    assert key not in done.stdout + done.stderr
    assert "no answer" not in done.stdout


def test_status_words_are_the_agreed_ones():
    assert {s.value for s in Status} == {"ok", "stale", "not_covered", "partial", "unavailable",
                                         "unauthorised"}
