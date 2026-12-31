"""How far a measure has come. A proposal must never look like a law."""

import pytest

from globalintel import stage


@pytest.mark.parametrize("title, right", [
    ("US DOE Proposes Rule Restricting Power Grid Equipment Imports", "proposed"),
    ("China's top legislature mulls draft AI law", "proposed"),
    ("EU to ban all Russian LNG imports from January 2027", "announced"),
    ("US Senate passes Chinese car ban through at least 2042", "passed"),
    ("Indonesia and US Sign Amended 18% Tariff Cap Trade Deal", "enacted"),
    ("Provisional tariff imposed on US imports of LLDPE", "in_force"),
    ("Services domestic regulation disciplines enter into force for the Philippines", "in_force"),
    ("Supreme Court stays High Court order to demolish houses", "paused"),
    ("US lifts sanctions on Syria", "ended"),
    ("Senate rejects tariff bill", "refused"),
    ("India-EU trade: what to know", None),
])
def test_the_wording_of_one_headline(title, right):
    assert stage.of_title(title) == right


def test_a_tie_goes_to_the_weaker_claim():
    told = stage.of_event("tariff", ["Minister proposes steel tariff", "Country imposes steel tariff"])
    assert told["stage"] == "proposed" and told["headline"] == "Minister proposes steel tariff"


def test_only_measures_have_a_stage_and_silence_stays_silence():
    assert stage.of_event("conflict", ["Senate passes war bill"]) is None
    assert stage.of_event("tariff", ["Steel prices in focus"] * 3) is None


def test_a_measure_among_technology_or_oil_news_has_a_stage():
    of = stage.of_event
    assert of("technology", ["Biden signs CHIPS Act to boost semiconductors", "Chip bill signed into law"])["stage"] == "enacted"
    assert of("technology", ["Biden to sign chip law", "Biden plans to sign chips act", "New phone may launch"])["stage"] == "announced"
    assert of("resource_disruption", ["G7 agrees price cap on Russian oil", "EU approves $60 cap on oil"])["stage"] == "passed"
    assert of("technology", ["Epic Games bans the use of its code for AI training"]) is None
    # The news of a product or a price is no measure, whatever verb it has.
    assert of("technology", ["Nvidia passes Apple as most valuable company", "Apple plans new phone"]) is None
    assert of("resource_disruption", ["Oil ends higher", "Gas prices could rise"]) is None


def test_announced_duties_are_announced_and_not_in_force():
    assert stage.of_title("Trump announces sweeping 'reciprocal' tariffs") == "announced"
    assert stage.of_title("White House Announces New Restrictions on Chip Exports to China") == "announced"
    assert stage.of_title("Biden to set huge new tariffs on electric vehicles") == "announced"
    assert stage.of_title("Biden considers raising tariffs") == "proposed"


def test_many_reactions_do_not_hide_the_stage():
    told = ["Trump signs order on tariffs", "Tariffs signed by the president", "President signs tariff order today"]
    talk = [f"World leaders condemn tariffs, day {n}" for n in range(14)]
    assert stage.of_event("tariff", told + talk)["stage"] == "enacted"
    assert stage.of_event("tariff", told[:1] + talk) is None    # one headline is too few
