"""Storylines: which events are parts of one matter, how it is named, and what is listed under it."""

import json
from collections import Counter
from datetime import timedelta

import pytest
from test_events import NOW, item

from globalintel import network_page as page
from globalintel import storylines as lines
from globalintel.events_group import Event, Story

SITES = ("a.com", "b.com", "c.com", "d.com")


def made(key, category, *titles, sources=30, hours=0):
    """An event as the page gets it, and its stories."""
    stories = []
    for n, title in enumerate(titles):
        first = item(title, SITES[n % 4], hours + n, category=category)
        story = Story([first], key, Counter())
        story.vector = {w: 1 / len(title.split()) ** 0.5 for w in title.lower().split()}
        stories.append(story)
    event = Event(key, stories, stories[-1].first.seen)
    return {"event_id": key, "title": titles[0], "category": category, "independent_sources": sources,
            "countries": stories[0].first.countries, "first_seen": stories[0].first.seen.isoformat(),
            "latest_development": event.last.isoformat(), "impact_id": None, "status": "developing"}, event


def build(*pairs):
    return lines.build([e for e, _ in pairs], {e["event_id"]: held for e, held in pairs})


CUBA = [
    made("ev-1", "conflict", "US launches airstrikes on Cuba", "US bombs shipyard in Havana, Cuba", sources=900),
    made("ev-2", "diplomacy", "Cuba offers US talks and cites its sovereignty", sources=5, hours=9),
    made("ev-3", "politics", "US Democrats push war powers vote on Cuba", sources=9, hours=5),
    made("ev-4", "sanctions", "Sanctions on Cuba questioned again by experts", sources=4)]


def test_one_conflict_is_one_storyline_across_categories():
    other = made("ev-5", "central_bank", "US Federal Reserve raises rates by a quarter point")
    found = build(*CUBA, other)
    assert [set(s["events"]) for s in found if len(s["events"]) > 1] == [{"ev-1", "ev-2", "ev-3", "ev-4"}]
    held = next(s for s in found if len(s["events"]) > 1)
    assert held["storyline_id"] == "line-dispute-cu-us" and held["title"].startswith("Cuba and US: ")
    # Every event is in exactly one storyline.
    assert sorted(i for s in found for i in s["events"]) == ["ev-1", "ev-2", "ev-3", "ev-4", "ev-5"]


def test_a_tariff_is_not_part_of_a_conflict_of_the_same_countries():
    trade = made("ev-6", "tariff", "US raises tariff on Cuba cigars", sources=5)
    assert ["ev-6"] in [s["events"] for s in build(*CUBA, trade)]


def test_two_matters_of_one_country_stay_apart():
    found = build(made("ev-1", "disaster", "Ebola epidemic in Congo kills hundreds more"),
                  made("ev-2", "disaster", "Floods in Congo kill hundreds more"))
    assert len(found) == 2


def test_developments_are_newest_first_and_do_not_repeat():
    event = made("ev-1", "conflict", "US launches airstrikes on Cuba", "US launches airstrikes on Cuba today",
                 "Cuba vows defiance after the strikes on Havana shipyard")
    found = build(event)[0]["developments"]
    assert len(found) == 2 and found == sorted(found, key=lambda d: d["at"], reverse=True)
    assert found[0]["speaker"] == "CU" and all(d["url"].startswith("https://") for d in found)


@pytest.mark.parametrize(("title", "who"), [
    ("Cuba vows defiance after U.S. military strikes", "CU"),
    ("Trump says US launched strikes on Cuba", "US"),
    ("Cuban Americans urge US to intervene", None),
    ("Democrats vow war powers vote on Cuba", None),
    ("Cuba strikes: what we know", None)])
def test_who_acts_in_a_headline(title, who):
    assert lines.speaker(title) == who


@pytest.mark.parametrize(("title", "kind", "part"), [
    ("US launches airstrikes on Cuba", "conflict", "Military"),
    ("Thousands protest against US strikes on Cuba", "conflict", "Protests and opinion"),
    ("House Democrats push war powers resolution on Cuba", "conflict", "Politics at home"),
    ("UN Security Council to hold emergency meeting on Cuba", "diplomacy", "Talks and diplomacy"),
    ("US bans US airlines from Cuban airspace", "conflict", "Business and travel"),
    ("FAA halts US flights in Cuban airspace after strikes on Havana", "conflict", "Business and travel"),
    ("U.N. Security Council to meet on Trump's Cuba attack", "conflict", "Talks and diplomacy"),
    ("Death toll rises to 42 at coal mine", "disaster", "What happened")])
def test_the_part_that_a_headline_shows(title, kind, part):
    assert lines.part_of(title, kind) == part


def test_the_page_shows_a_storyline_once_with_the_companies_of_all_its_events():
    news = [e | {"sources": [], "dimensions": {}} for e, _ in CUBA]
    reached = {"ev-1": {"n": 2, "hit": [["CCL", -0.1], ["RCL", -0.1]]},
               "ev-2": {"n": 2, "hit": [["CCL", -0.1], ["DAL", -0.1]]}}
    rows = page.stories(build(*CUBA), news, reached, NOW - timedelta(days=1))
    assert len(rows) == 1 and rows[0]["n"] == 3 and rows[0]["effect"] == ["ev-1", "ev-2"]
    assert set(rows[0]["ids"]) == {"ev-1", "ev-2", "ev-3", "ev-4"} and rows[0]["why"] is None
    assert json.dumps(rows)


def test_a_side_remark_is_not_a_development_of_a_trade_storyline():
    first = made("ev-1", "trade_agreement", "India and US sign interim trade deal", "US and India agree on tariffs",
                 "India says trade deal with US helps exporters", "India and Taiwan hope for a free trade deal")
    second = made("ev-2", "tariff", "US cuts tariff on goods from India")
    found = build(first, second)[0]["developments"]
    assert found and not [d for d in found if "Taiwan" in d["title"]]


def test_a_masked_word_does_not_become_a_title():
    from globalintel import event_rules as rules
    assert rules.MASKED.search("Tr*mp Just Launched a Strike") and not rules.MASKED.search("5* hotel hit in Kyiv")


def test_one_article_among_many_does_not_make_a_story_about_a_measure():
    from globalintel.storylines import measures_of
    war = [{"event_id": str(n), "impact_id": None} for n in range(70)]
    oil = {"event_id": "coal", "impact_id": "hormuz-oil-shock-2026"}
    assert measures_of([*war, oil]) == set()
    assert measures_of([*war, oil, oil]) == {"hormuz-oil-shock-2026"}
    assert measures_of([oil, *war[:2]]) == {"hormuz-oil-shock-2026"}


def test_a_dispute_without_a_listed_attack_still_gets_a_name():
    """On 31 December 2026 this stopped six updates in a row."""
    line, found = [e for e, _ in CUBA[1:]], {e["event_id"]: held for e, held in CUBA[1:]}
    title = lines.title_of(("conflict", ("US", "CU")), line, found)
    assert "Cuba" in title and "conflict" not in title
