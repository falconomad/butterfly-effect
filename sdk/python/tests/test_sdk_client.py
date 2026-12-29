"""How the client behaves when all is well and when it is not."""

import logging
import pickle
import random
import time
import traceback
from datetime import UTC, datetime, timedelta
from email.utils import format_datetime

import httpx
import pytest
from fault_server import FaultServer, http
from sample_answers import age, aggregate, company, health, meta, pages, refusal, reply

import kaibo_intel_client as sdk
from kaibo_intel_client import Client
from kaibo_intel_client import models as m

KEY = "kbi_dev_abcdefghijkl_this-is-the-secret-part"
EVENT = {"event_id": "e1", "type": "news", "title": "T", "category": "tariff", "summary": "S",
         "status": "new", "evidence_class": "fact", "verification": "official",
         "confidence": "high", "countries": ["US"], "regions": ["europe"], "dimensions": {},
         "first_public": None, "latest_development": None, "assessment_id": None,
         "in_effect": None}


def make(answers, **options):
    """A client whose server gives these answers in turn, then the last one again."""
    asked = []

    def answer(request):
        asked.append(request)
        found = answers(request) if callable(answers) else (
            answers[min(len(asked), len(answers)) - 1])
        if isinstance(found, Exception):
            raise found
        return found if isinstance(found, httpx.Response) else reply(*found)

    client = Client("https://example.test", KEY, transport=httpx.MockTransport(answer), **options)
    client.asked, client.slept = asked, []
    client._sleep = client.slept.append
    return client


# ---------------------------------------------------------------- the key and the address


@pytest.mark.parametrize("url", ["http://example.test", "ftp://example.test", "example.test",
                                 "https://user:pw@example.test", "https://example.test?a=1", ""])
def test_an_unsafe_address_is_refused(url):
    with pytest.raises(ValueError, match="base_url"):
        Client(url, KEY)


@pytest.mark.parametrize("url", ["https://example.test", "https://example.test/api/v1/",
                                 "http://127.0.0.1:8321", "http://localhost:1", "http://[::1]:1"])
def test_https_and_this_machine_are_allowed(url):
    assert Client(url, KEY).base_url.count("/api/v1") == 1


def test_key_comes_from_the_parameter_or_the_environment(monkeypatch):
    monkeypatch.delenv("KAIBO_INTEL_API_KEY", raising=False)
    with pytest.raises(ValueError, match="KAIBO_INTEL_API_KEY"):
        Client("https://example.test")
    monkeypatch.setenv("KAIBO_INTEL_API_KEY", KEY)
    client = Client("https://example.test", transport=httpx.MockTransport(
        lambda r: reply(aggregate([])) if r.headers["authorization"] == f"Bearer {KEY}" else None))
    assert client.get_company_impact("TSTA").data.impacts == []
    with pytest.raises(ValueError, match="space") as wrong:
        Client("https://example.test", KEY + "\n")
    assert "secret" not in str(wrong.value)


def test_the_key_is_never_shown(caplog):
    caplog.set_level(logging.DEBUG)
    echo = refusal(401, KEY, message=f"bad key {KEY}")
    client = make([echo])
    with pytest.raises(sdk.AuthenticationError) as wrong:
        client.get_event("e1")
    exc = wrong.value
    chain = "".join(traceback.format_exception(exc))
    assert exc.__context__ is None
    for text in (repr(client), str(client), repr(vars(client)), str(exc), repr(exc),
                 repr(vars(exc)), chain, caplog.text):
        assert "secret" not in text
    with pytest.raises(TypeError):
        pickle.dumps(client)
    with FaultServer("cut") as server, Client(server.url, KEY, retries=0) as real:
        with pytest.raises(sdk.NetworkError) as wrong:
            real.get_event("e1")
        assert KEY in server.requests[0]
        assert "secret" not in "".join(traceback.format_exception(wrong.value)) + caplog.text


# ---------------------------------------------------------------- answers


def test_new_fields_and_new_words_are_accepted():
    body = {"data": [EVENT | {"status": "a_new_word", "new_field": 1}],
            "page": {"total": 1, "limit": 50, "next_cursor": None}, "meta": meta(new=2)}
    found = make([(body,)]).list_events()
    assert found.data[0].status == "a_new_word"
    assert found.data[0].type is m.EventType.news


@pytest.mark.parametrize("change", [{"title": None}, {"title": 5}, {"countries": "US"},
                                    {"dimensions": {"severity": 1.5}}])
def test_a_wrong_shape_is_an_error_without_the_value(change):
    body = {"data": EVENT | change, "meta": meta()}
    with pytest.raises(sdk.BadAnswer, match="agreed shape"):
        make([(body,)]).get_event("e1")


@pytest.mark.parametrize("raw", [b"", b"{", b"[]", b"null", b"<html>", b"\xff\xfe",
                                 b'{"status": NaN}', b"[" * 100_000])
def test_damaged_json_is_an_error(raw):
    with pytest.raises(sdk.BadAnswer):
        make([(raw,)]).get_health()


@pytest.mark.parametrize(("answer", "kind"), [
    (refusal(400, "invalid_request"), sdk.InvalidRequest),
    (refusal(401, "revoked_key"), sdk.AuthenticationError),
    (refusal(403, "missing_permission"), sdk.PermissionDenied),
    (refusal(404, "event_not_found"), sdk.NotFound),
    (refusal(404, "not_assessed"), sdk.NotAssessed),
    (refusal(409, "data_changed"), sdk.DataChanged),
    (refusal(429, "rate_limited", retry_after="60"), sdk.RateLimited),
    (refusal(500, "internal_error"), sdk.ServerError),
    (refusal(503, "stale_data", retry_after="3600", freshness=age(50, "stale")), sdk.StaleData),
    (refusal(503, "part_unavailable", retry_after="3600"), sdk.PartUnavailable),
    (reply(b"<html>proxy</html>", 502), sdk.ServerError),
])
def test_each_refusal_has_its_type(answer, kind):
    client = make([answer], retries=0)
    with pytest.raises(sdk.ApiError) as wrong:
        client.get_event("e1")
    assert type(wrong.value) is kind
    assert wrong.value.status == answer.status_code
    if kind is sdk.StaleData:
        assert wrong.value.freshness.state == "stale"
        assert wrong.value.retry_after == 3600


def test_values_for_the_path_are_checked_before_sending():
    client = make([(aggregate([]),)])
    for bad in ("..", "", "A/B", "A?x=1", None, "TOOLONGTICKER"):
        with pytest.raises(sdk.InvalidRequest):
            client.get_company_impact(bad)
    with pytest.raises(sdk.InvalidRequest):
        client.get_event("../health")
    with pytest.raises(sdk.InvalidRequest, match="empty list"):
        client.get_impact_matrix(ticker=[])
    with pytest.raises(sdk.InvalidRequest, match="zone"):
        client.list_events(since=datetime(2026, 1, 1))
    assert client.asked == []


def test_a_redirect_is_not_followed():
    client = make([reply(b"", 302, location="https://elsewhere.test/")])
    with pytest.raises(sdk.BadAnswer, match="redirect"):
        client.get_event("e1")
    assert len(client.asked) == 1


def test_a_large_answer_is_cut_off():
    with FaultServer(http("200 OK", b" " * 300_000)) as server, Client(
            server.url, KEY, max_response_bytes=100_000) as client, pytest.raises(
            sdk.BadAnswer, match="larger"):
        client.get_health()


def test_a_compressed_answer_is_refused():
    client = make([reply(b"x", content_encoding="gzip")])
    with pytest.raises(sdk.BadAnswer, match="compressed"):
        client.get_health()
    assert client.asked[0].headers["accept-encoding"] == "identity"


# ---------------------------------------------------------------- tracing


def test_request_id_and_trace_are_sent_and_kept():
    trace = "00-" + "a" * 32 + "-" + "b" * 16 + "-01"
    client = make(lambda r: reply(health(), x_request_id=r.headers["x-request-id"]),
                  trace=lambda: trace)
    call = client.get_health().call
    sent = client.asked[0].headers
    assert call.request_id == sent["x-request-id"]
    assert sent["traceparent"].split("-")[1] == "a" * 32
    assert sent["traceparent"].split("-")[2] != "b" * 16
    assert call.traceparent == sent["traceparent"]
    with pytest.raises(sdk.NotFound) as wrong:
        make([refusal(404, "x", x_request_id="server-id")]).get_event("e1")
    assert wrong.value.request_id == "server-id"


# ---------------------------------------------------------------- trying again


@pytest.mark.parametrize("first", [
    httpx.ConnectError("x"), httpx.ReadTimeout("x"), httpx.RemoteProtocolError("x"),
    refusal(429, "rate_limited"), reply(b"", 502), reply(b"", 503), reply(b"", 504)])
def test_a_passing_problem_is_tried_again(first):
    client = make([first, (health(),)])
    assert client.get_health().call.attempts == 2
    assert len(client.slept) == 1
    ids = {r.headers["x-request-id"] for r in client.asked}
    assert len(ids) == 1


@pytest.mark.parametrize("answer", [
    refusal(400, "x"), refusal(401, "x"), refusal(403, "x"), refusal(404, "x"), refusal(409, "x"),
    refusal(500, "x", retryable=True), reply(b"{")])
def test_other_problems_are_not_tried_again(answer):
    client = make([answer])
    with pytest.raises(sdk.ApiError):
        client.get_health()
    assert len(client.asked) == 1


def test_the_wait_grows_and_has_a_random_part():
    random.seed(1)
    client = make([httpx.ConnectError("x")], retries=3, backoff=0.1)
    with pytest.raises(sdk.NetworkError):
        client.get_health()
    assert len(client.asked) == 4
    for n, wait in enumerate(client.slept):
        assert 0.05 * 2**n <= wait <= 0.1 * 2**n


def test_retry_after_is_kept_but_never_beyond_the_deadline():
    client = make([refusal(429, "x", retry_after="2"), (health(),)], deadline=5)
    client.get_health()
    assert 2 <= client.slept[0] < 2.3
    for value in ("60", format_datetime(datetime.now(UTC) + timedelta(seconds=60), usegmt=True)):
        client = make([refusal(503, "x", retry_after=value), (health(),)], deadline=5)
        with pytest.raises(sdk.ServerError) as wrong:
            client.get_health()
        assert client.slept == []
        assert 58 < wrong.value.retry_after <= 60


@pytest.mark.parametrize("mode", ["hang", "drip_head", "drip_body"])
def test_the_deadline_is_hard(mode):
    with FaultServer(mode) as server, Client(server.url, KEY, read_timeout=5) as client:
        began = time.monotonic()
        with pytest.raises(sdk.DeadlineExceeded):
            client.get_health(deadline=0.4)
        assert time.monotonic() - began < 0.8


def test_an_answer_that_breaks_off_is_a_network_error():
    with FaultServer("cut") as server, Client(server.url, KEY, backoff=0.01) as client:
        with pytest.raises(sdk.NetworkError):
            client.get_health()
        assert len(server.requests) == 3


# ---------------------------------------------------------------- the breaker


def test_the_breaker_opens_tests_once_and_closes():
    broken = {"now": True}
    client = make(lambda r: httpx.ConnectError("x") if broken["now"] else reply(health()),
                  retries=0, breaker_failures=3, breaker_seconds=30)
    clock = {"t": 0.0}
    client._breaker.clock = lambda: clock["t"]
    for _ in range(3):
        with pytest.raises(sdk.NetworkError):
            client.get_health()
    assert client.circuit == "open"
    with pytest.raises(sdk.CircuitOpen) as wrong:
        client.get_health()
    assert wrong.value.retry_after == 30
    assert len(client.asked) == 3
    clock["t"] = 31  # one test call, which fails: open again
    assert client.circuit == "half_open"
    with pytest.raises(sdk.NetworkError):
        client.get_health()
    assert client.circuit == "open"
    clock["t"], broken["now"] = 62, False
    assert client._breaker.enter() is None  # the test call is on its way
    with pytest.raises(sdk.CircuitOpen):  # so another one must wait
        client.get_health()
    client._breaker.leave(True)
    client.get_health()
    assert client.circuit == "closed"


def test_refusals_and_old_data_do_not_open_the_breaker():
    for answer in (refusal(401, "x"), refusal(404, "x"), refusal(429, "x"),
                   refusal(503, "stale_data"), refusal(503, "part_unavailable")):
        client = make([answer], retries=0, breaker_failures=1)
        with pytest.raises(sdk.ApiError):
            client.get_event("e1")
        assert client.circuit == "closed"


# ---------------------------------------------------------------- the cache


def test_an_unchanged_answer_is_not_loaded_again():
    def answer(request):
        if request.headers.get("if-none-match") == '"one"':
            return reply(b"", 304, etag='"one"')
        return reply(aggregate([]), etag='"one"')

    client = make(answer)
    first, second = client.get_company_impact("TSTA"), client.get_company_impact("TSTA")
    assert first.data == second.data
    assert (first.call.from_cache, second.call.from_cache) == (False, True)
    client.get_company_impact("TSTA", include_unknown=True)  # another address, another answer
    assert "if-none-match" not in client.asked[2].headers


def test_the_cache_never_hides_a_refusal():
    client = make([reply(health(), etag='"one"'), refusal(401, "revoked_key")])
    client.get_health()
    with pytest.raises(sdk.AuthenticationError):
        client.get_health()
    with pytest.raises(sdk.BadAnswer, match="no copy"):
        make([reply(b"", 304)]).get_health()


# ---------------------------------------------------------------- pages


def paged(versions):
    """A server with 5 companies, 2 per page. `versions` gives the data version of each answer."""
    items, left = [company(t) for t in "ABCDE"], list(versions)

    def answer(request):
        start = int(request.url.params.get("cursor", 0))
        now = left.pop(0) if len(left) > 1 else left[0]
        if now is None:
            return refusal(409, "data_changed")
        return reply(pages(items, start, 2, now))

    return answer


def test_pages_are_joined():
    client = make(paged(["v1"]))
    assert [c.ticker for c in client.iterate(client.list_companies, q="x")] == list("ABCDE")
    assert all(r.url.params["q"] == "x" for r in client.asked)


@pytest.mark.parametrize("change", [None, "v2"])
def test_changed_data_is_never_mixed(change):
    client = make(paged(["v1", change, "v2"]))
    items = client.iterate(client.list_companies)
    assert [next(items).ticker, next(items).ticker] == ["A", "B"]
    with pytest.raises(sdk.DataChanged):
        next(items)
    client = make(paged(["v1", change, "v2"]))
    assert [c.ticker for c in client.collect(client.list_companies)] == list("ABCDE")
    client = make(paged(["v1", None]))
    with pytest.raises(sdk.DataChanged):
        client.collect(client.list_companies)


def test_pages_that_go_in_a_circle_end():
    body = pages([company("A")] * 9, 0, 1)
    client = make([(body,)])
    with pytest.raises(sdk.BadAnswer, match="circle"):
        client.collect(client.list_companies)


def test_a_closed_client_says_so():
    with make([(health(),)]) as client:
        client.get_health()
    with pytest.raises(RuntimeError, match="closed"):
        client.get_health()
