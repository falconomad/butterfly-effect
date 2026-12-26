"""ContextReader: never raises, never late, never a guess."""

import dataclasses
import threading
import time
from datetime import UTC, datetime, timedelta

import httpx
import pytest
from fault_server import FaultServer
from sample_answers import (
    age,
    aggregate,
    driver,
    exposure,
    impact,
    refusal,
    reply,
    scorecard,
)

from butterfly_effect_client import Client, ContextReader, Status
from butterfly_effect_client import context as c

BOTH = [exposure("negative", -5e6), exposure("positive", 2e6, "gain")]


def reader(answer, card=None, clock=None, **options):
    def serve(request):
        found = answer
        if request.url.path.endswith("/scorecard"):
            found = card or scorecard(ticker=request.url.path.split("/")[-2])
        elif callable(answer):
            found = answer(request)
        if isinstance(found, Exception):
            raise found
        return found if isinstance(found, httpx.Response) else reply(found)

    client = Client("https://example.test", "a-key", transport=httpx.MockTransport(serve),
                    retries=0, **options)
    return ContextReader(client, **({"clock": clock} if clock else {}))


def one(*args, **options):
    return reader(*args, **options).read(["TSTA"])["TSTA"]


def test_gains_and_losses_are_apart_and_the_lowest_confidence_counts():
    found = one(aggregate([impact("e1", exposures=BOTH), impact(
        "e2", exposures=[exposure("negative", None)], confidence="low")]))
    assert found.status == Status.ok
    assert found.usable
    assert [p.usd for p in found.positive] == [2e6]
    assert [p.usd for p in found.negative] == [-5e6, None]  # None is unknown, not zero
    assert found.confidence == "low"
    assert found.evidence_ids == ("src_0123456789abcdef",)
    assert found.freshness.state == "fresh"
    assert found.use == "context only"


def test_unknown_is_kept_apart_from_zero():
    found = one(aggregate([impact("e1", exposures=BOTH), impact("small", "below_floor"),
                           impact("none", "no_link_found")]))
    assert found.status == Status.ok
    assert [n.event_id for n in found.near_zero] == ["small"]
    assert [n.event_id for n in found.unknown] == ["none"]
    known_zero = one(aggregate([impact("small", "below_floor")]))
    assert (known_zero.status, known_zero.positive, known_zero.negative) == (Status.ok, (), ())
    nothing = one(aggregate([impact("none", "no_link_found")]), scorecard(None, drivers=[]))
    assert (nothing.status, nothing.positive, nothing.negative) == (Status.not_covered, None, None)
    assert "does not mean no effect" in nothing.reasons[0]


@pytest.mark.parametrize("answer", [
    aggregate([impact("e1", exposures=BOTH)], gaps=[{"part": "links", "code": "missing",
                                                      "text": "Links are missing."}]),
    aggregate([impact("e1", exposures=BOTH)], complete=False),
    aggregate([impact("e1", exposures=BOTH), impact("e2", "not_assessed")]),
    aggregate([impact("e1", exposures=BOTH), impact("e2", "a_new_word")]),
    aggregate([impact("e1", exposures=[*BOTH, exposure("sideways", 1.0)])])])
def test_partial_says_what_is_missing(answer):
    found = one(answer)
    assert found.status == Status.partial
    assert found.usable
    assert found.reasons
    assert len(found.negative) == 1


def test_a_damaged_event_file_makes_the_result_partial():
    gaps = [{"part": "impacts/e9", "code": "unreadable", "text": "The figures of e9 are damaged."}]
    found = one(aggregate([impact("e1", exposures=BOTH)], gaps=gaps))
    assert found.status == Status.partial
    assert found.reasons == ("The figures of e9 are damaged.",)


# ---------------------------------------------------------------- the score


KNOWN = aggregate([impact("e1", exposures=BOTH)])
EMPTY = {"score": None, "score_low": None, "score_high": None, "score_without_news": None,
         "change": None, "score_confidence": None, "drivers": (), "could_come_next": ()}


def test_the_score_and_how_it_is_made():
    found = one(KNOWN, scorecard(drivers=[driver("e1"), driver("e2", 0.2, 0, "news")]))
    assert found.status == Status.ok
    assert (found.score, found.score_low, found.score_high) == (23, 10, 40)
    assert (found.score_without_news, found.change, found.score_confidence) == (30, -4, "low")
    assert found.confidence == "medium"  # of the figures, not of the score
    assert [(d.event_id, d.kind, d.positive_pct_sales, d.negative_pct_sales)
            for d in found.drivers] == [("e1", "measure", 0, 1.5), ("e2", "news", 0.2, 0)]
    assert found.drivers[0].path[-1] == "company:TSTA"
    assert [(n.event_id, n.score_if) for n in found.could_come_next] == [("e5", 20)]
    assert found.to_dict()["score"] == 23
    assert "never a probability" in c.CompanyContext.__doc__


def test_a_score_from_news_alone_is_usable_and_says_so():
    found = one(aggregate([impact("none", "no_link_found")]),
                scorecard(45, card={"score_without_news": None}))
    assert (found.status, found.score, found.score_without_news) == (Status.partial, 45, None)
    assert found.positive is None
    assert "No active event has a figure" in found.reasons[0]


@pytest.mark.parametrize("card", [
    scorecard(None, drivers=[]), scorecard(ticker="OTHER"), scorecard(version="v-2"),
    scorecard(freshness=age(50, "stale")), scorecard(freshness=age(50, "fresh")),
    scorecard(freshness=age(1, "unknown")), refusal(503, "part_unavailable"),
    refusal(503, "stale_data"), refusal(404, "not_found"), refusal(500, "internal_error"),
    refusal(429, "rate_limited"), refusal(403, "missing_permission"), reply(b"{"),
    reply(scorecard(card={"score": 101})), httpx.ConnectError("x")])
def test_without_a_usable_score_it_is_none_and_the_figures_stay(card):
    found = one(KNOWN, card)
    assert found.status == Status.partial
    assert {k: getattr(found, k) for k in EMPTY} == EMPTY
    assert any(r.startswith("No score: ") for r in found.reasons)
    assert len(found.negative) == 1


def test_a_gap_in_the_score_is_named_once():
    gap = {"part": "companies", "code": "missing", "text": "Companies are missing."}
    found = one(KNOWN, scorecard(gaps=[gap]))
    assert (found.status, found.score, found.reasons) == (
        Status.partial, 23, ("Companies are missing.",))
    both = one(aggregate([impact("e1", exposures=BOTH)], gaps=[gap]), scorecard(gaps=[gap]))
    assert both.reasons == ("Companies are missing.",)
    assert one(KNOWN, scorecard(complete=False)).status == Status.partial


@pytest.mark.parametrize("about", [
    {"freshness": age(50, "stale")},
    {"freshness": age(50, "fresh")},  # the server is wrong, our clock is not
    {"freshness": age(1, "unknown")},
    {"freshness": age(-1)},
    {"freshness": age(1) | {"as_of": None}},
    {"freshness": age(1) | {"fresh_until": "no time"}},
    {"generated_at": (datetime.now(UTC) + timedelta(hours=1)).isoformat()}])
def test_old_data_or_data_of_unknown_age_is_not_usable(about):
    found = one(aggregate([impact("e1", exposures=BOTH)], **about))
    assert found.status == Status.stale
    assert not found.usable
    assert found.positive is None
    assert found.negative is None
    assert found.reasons
    assert found.freshness.state != "fresh"


def test_freshness_is_checked_with_our_own_clock():
    later = datetime.now(UTC) + timedelta(hours=40)
    found = one(aggregate([impact("e1", exposures=BOTH)]), clock=lambda: later)
    assert found.status == Status.stale
    assert "own clock" in found.reasons[0]


@pytest.mark.parametrize(("answer", "status"), [
    (refusal(401, "revoked_key"), Status.unauthorised),
    (refusal(403, "missing_permission"), Status.unauthorised),
    (refusal(404, "company_not_found"), Status.not_covered),
    (refusal(404, "not_found"), Status.unavailable),  # a wrong address is not a statement
    (reply(b"<html>", 404), Status.unavailable),
    (refusal(429, "rate_limited"), Status.unavailable),
    (refusal(500, "internal_error"), Status.unavailable),
    (refusal(503, "stale_data"), Status.stale),
    (refusal(503, "part_unavailable"), Status.unavailable),
    (httpx.ConnectError("x"), Status.unavailable),
    (reply(b"{"), Status.unavailable),
    (reply({"data": 5}), Status.unavailable),
    (aggregate([], ticker="OTHER"), Status.unavailable)])
def test_each_failure_has_a_status(answer, status):
    found = one(answer)
    assert found.status == status
    assert not found.usable
    assert found.positive is None
    assert found.reasons


def test_one_bad_ticker_does_not_spoil_the_others_and_a_dead_server_is_asked_once():
    asked = []

    def answer(request):
        ticker = request.url.path.split("/")[-2]
        asked.append(ticker)
        return reply(b"{") if ticker == "BAD" else aggregate(
            [impact("e1", exposures=BOTH, ticker=ticker)], ticker=ticker)

    found = reader(answer).read(["BAD", "GOOD", "good", "not a ticker", ""])
    assert [r.status.value for r in found.values()] == [
        "unavailable", "ok", "ok", "not_covered", "not_covered"]
    asked.clear()

    def dead(request):
        asked.append(1)
        return httpx.ConnectError("x")

    found = reader(dead).read(["A", "B", "C"])
    assert {r.status for r in found.values()} == {Status.unavailable}
    assert [r.ticker for r in found.values()] == ["A", "B", "C"]
    assert len(asked) == 1


@pytest.mark.parametrize("mode", ["hang", "drip_head", "drip_body"])
def test_the_deadline_holds(mode):
    with FaultServer(mode) as server, Client(server.url, "a-key", read_timeout=60) as client:
        began = time.monotonic()
        found = ContextReader(client).read(["A", "B"], deadline_seconds=0.4)
        assert time.monotonic() - began < 0.7
        assert {r.status for r in found.values()} == {Status.unavailable}


def test_a_client_that_ignores_its_deadline_does_not_hold_us_up():
    free = threading.Event()

    class Stuck:
        def get_company_impact(self, ticker, include_unknown, deadline):
            free.wait(10)
            raise SystemError

    slow = ContextReader(Stuck())
    began = time.monotonic()
    assert slow.read(["A"], 0.2)["A"].status == Status.unavailable
    # The first reading still hangs. A second one must not pile up behind it.
    assert "not ended" in slow.read(["A"], 5)["A"].reasons[0]
    assert time.monotonic() - began < 0.6
    free.set()


@pytest.mark.parametrize("tickers", [None, 5, [None, 3, object()], [], ["A" * 5000], iter([]),
                                     ["../health"], "TSTA"])
@pytest.mark.parametrize("seconds", [1, 0, -1, float("nan"), None, "x"])
def test_it_never_raises(tickers, seconds):
    found = reader(httpx.ConnectError("x")).read(tickers, seconds)
    assert not any(r.usable for r in found.values())


def test_no_field_can_carry_a_trade():
    banned = ("order", "size", "signal", "quantity", "side", "target", "stop", "weight", "buy",
              "sell", "action", "price")
    for kind in (c.CompanyContext, c.Part, c.Driver, c.Coming, c.EventNote, c.Age):
        for field in dataclasses.fields(kind):
            assert not any(word in field.name for word in banned), field.name
    with pytest.raises(dataclasses.FrozenInstanceError):
        c.CompanyContext("A", Status.ok).use = "trade"
