"""Stories that an earlier version misread, read again from their real headlines."""

import pytest

from globalintel import scorecard
from globalintel.reader.meaning import SAYS, Meaning, statement
from globalintel.readings import FULL, LEAST, Stories, grown


@pytest.fixture(scope="module", params=["alone", "with the model of meaning"])
def stories(request):
    if request.param == "alone":
        return Stories(fast=True)
    if not Meaning.ready():
        pytest.skip("the model of meaning is not on this machine")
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
    ("Convicted Russian Spy and Trinity Alum Released in Brazilian Prisoner Swap", set()),
    ("Russia's FSB says terrorist attack against senior military officer foiled in Moscow, five detained", set()),
    ("Argentina Votes on Budget and US Trade Deal", set()),
    ("Indian seafarer killed in drone attack on vessel", set()),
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


def test_every_effect_has_a_statement():
    from globalintel.reader.effects import CARRIES
    assert SAYS.keys() == CARRIES.keys()
    assert statement("IR", "force") == "There was an attack, fighting or violent unrest in Iran."


def test_without_the_model_the_reader_works_as_before(monkeypatch):
    monkeypatch.setattr(Meaning, "ready", staticmethod(lambda: False))
    alone = Stories()
    assert alone.meaning is None
    assert places(alone, "U.S. launches military strike on Cuba") == {("CU", -1)}


@pytest.mark.skipif(not Meaning.ready(), reason="the model of meaning is not on this machine")
def test_a_statement_follows_from_other_words():
    model = Meaning()
    pairs = [("Missiles rain on Isfahan, Iran", statement("IR", "force")),
             ("Iran wins the volleyball final", statement("IR", "force"))]
    yes, no = model.fit(pairs)
    assert yes > 0 > no
    assert model.fit(pairs[::-1]) == pytest.approx([no, yes], abs=0.05)    # the order does not matter


def test_an_answer_that_is_known_is_not_asked_again():
    class Counting:
        version, asked = "test", 0

        def fit(self, pairs):
            self.asked += len(pairs)
            return [1.0] * len(pairs)

    first, model = Stories(), Counting()
    first.__dict__["meaning"] = model
    first.learn(["U.S. launches military strike on Cuba"])
    assert model.asked and first.used == first.answers.keys()
    before, second = model.asked, Stories()
    second.__dict__["meaning"], second.answers = model, dict(first.answers)
    second.learn(["U.S. launches military strike on Cuba"])
    assert model.asked == before and second.read == first.read


def test_a_cut_of_duties_on_us_goods_reaches_only_those_who_sell_there(stories):
    title = "India to cut tariffs on US industrial goods, 'including automobiles', says Trump"
    for touch in stories.story([title])["touches"]:
        assert (touch["country"], touch["reaches"]) == ("IN", "sellers")
    maker = scorecard.Firm({"ticker": "A", "name": "A", "sector": "", "plants_in": ["IN"]}, [], {})
    seller = scorecard.Firm({"ticker": "B", "name": "B", "sector": "",
                             "sales_in": [{"country": "IN", "share": 0.1}]}, [], {})
    assert scorecard.reached(maker, "market", "IN", 1) is None
    assert scorecard.reached(seller, "market", "IN", 1)[0] == 0.1


def test_a_ban_on_one_product_is_small(stories):
    for touch in stories.story(["US Congress passes Chinese car ban until 2042"])["touches"]:
        assert touch["size"] == 0.1


def test_a_coup_is_as_heavy_as_a_war_and_a_riot_is_not(stories):
    coup = stories.story(["Military coup in Thailand as army seizes power"])["touches"]
    assert [t.get("like") for t in coup] == ["coup"] * len(coup)
    riot = stories.story(["Violent protests in Tel Aviv against new government"])["touches"]
    assert not any("like" in t for t in riot)
    assert scorecard.MEASURED["coup"] == scorecard.MEASURED["attack"] > 1 > scorecard.MEASURED["trade_deal"]


def test_a_hack_of_one_firm_is_no_loss_for_the_others_in_the_country(stories):
    one = stories.story(["Hackers attack payment firm in China on Christmas Eve"]) or {"touches": []}
    assert not any(t["size"] for t in one["touches"] if t["kind"] == "cyber")
    grid = stories.story(["Cyberattack on Poland's power grid leaves thousands in the dark"]) or {"touches": []}
    assert all(t["size"] <= 0.1 for t in grid["touches"] if t["kind"] == "cyber")


def test_sanctions_over_human_rights_are_aimed_at_persons(stories):
    title = "Trump Signs Bill to Protect Falun Gong, Sanction Beijing's Forced Organ Harvesting"
    assert all(t["size"] == 0.1 for t in stories.story([title])["touches"] if t["effect"] == "trade_bad")
    wide = stories.story(["US imposes new sanctions on Iran's petroleum trade"])["touches"]
    assert any(t["size"] == 1.0 for t in wide)
