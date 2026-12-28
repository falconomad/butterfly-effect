"""Stories that an earlier version misread, read again from their real headlines."""

import pytest

from globalintel import scorecard
from globalintel.readings import FULL, LEAST, Stories, grown


@pytest.fixture(scope="module")
def stories():
    return Stories()


def places(stories, *titles):
    return {(t["country"], t["sign"]) for t in stories.story(list(titles))["touches"]}


@pytest.mark.parametrize("title, right", [
    ("U.S. launches military strike on Cuba", {("CU", -1)}),
    ("Russian strikes on Ukraine kill 4 and bring new blackouts in the capital, Kyiv", {("UA", -1)}),
    ("Pakistan airstrike kills 12 in Afghanistan", {("AF", -1)}),
    ("Urgent: 1 killed, 2 injured in attack on Jazan port in southwestern Saudi Arabia", {("SA", -1)}),
    ("Iran launches retaliatory missile attack against U.S. military assets in Kuwait", {("KW", -1)}),
    ("Brazil sends humanitarian mission to Paraguay as floods kill more than 25", {("PY", -1)}),
    ("U.S. and Vietnam Sign Trade Deal After Vietnam Approves New Trump Tower", {("VN", 1)}),
    # Nothing that lasts, or nothing that happened.
    ("Zimbabwe weighs delay to lithium export ban", set()),
    ("Thousands rally against Israel's new government", set()),
    ("US and China agree to extend their trade truce for 6 months", set()),
    ("Thousands of goldfish found in Hurricane pond, prompting emergency fishing limit change", set()),
    ("The U.S. Military Buildup Near Cuba Is Accelerating. A Strike May Be Imminent.", set()),
])
def test_one_headline(stories, title, right):
    assert places(stories, title) == right


def test_the_headlines_of_a_story_decide_together(stories):
    strike = ["U.S. launches military strike on Cuba", "Trump says US launched military strike against Cuba"]
    talk = [f"Cuban leader number {n} speaks to the nation" for n in range(12)]
    assert places(stories, *strike, talk[0]) == {("CU", -1)}
    assert places(stories, *strike, *talk) == set()    # a story on something else
    assert places(stories, *strike * 20, *talk) == set()    # the same text counts once


def test_one_headline_more_changes_little():
    assert grown(LEAST) == 0 and grown(FULL) == grown(1) == 1
    assert grown((LEAST + FULL) / 2) == pytest.approx(0.5)


def test_a_lifted_measure_is_not_a_law_without_signature(stories):
    assert stories.lifted("US lifts sanctions on Syria")
    assert not stories.lifted("Trump says he won't sign AI chip export bill but will let it become law")


def test_a_strike_reaches_cruise_lines_through_their_region(stories):
    told = stories.story(["U.S. launches military strike on Cuba"])
    sized, only = scorecard.regional({"reading": told}, {"CCL", "RCL", "LMT", "AAPL"})
    part, hit, region, _ = sized["CCL"]
    assert region == "Caribbean" and hit.sign < 0 and 0 < part < hit.share.high
    # Royal Caribbean reports only a larger region, and no source says how much an arms maker gains.
    assert {(o["ticker"], o["sign"]) for o in only} == {("RCL", -1), ("LMT", 1)}
    assert "AAPL" not in sized
    assert scorecard.regional({"title": "not read"}, {"CCL"}) == ({}, [])


def test_a_good_is_lost_only_if_most_headlines_say_it_is_done(stories):
    done = ["Zimbabwe bans lithium exports", "Zimbabwe halts all lithium exports"]
    assert "lithium" in stories.story(done)["loss"]
    assert stories.story(["Zimbabwe weighs delay to lithium export ban"])["loss"] == {}
