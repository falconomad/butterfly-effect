"""The fixed rules that took the place of an editor: noise, repeats, category, title, summary, link."""

import csv
import json
import re

import pytest
from test_events import FILLER, NOW, data, grouper, item, news, story, two  # noqa: F401

from globalintel import event_rules as rules
from globalintel import events, rates, swings
from globalintel import events_auto as auto
from globalintel.health import ROOT
from globalintel.store import Store


@pytest.mark.parametrize(("name", "ai"), [
    ("Claude (daily review)", True), ("GPT-5 editor", True), ("AI reader", True),
    ("Claudia Bauer", False), ("A. Reader", False), ("Maira", False)])
def test_who_counts_as_an_ai(name, ai):
    assert auto.by_ai(name) is ai


def test_edits_of_an_ai_are_left_out_but_kept_in_the_file(two):  # noqa: F811
    folder, rows = two
    ship, bank = rows["shipping"]["event_id"], rows["central_bank"]["event_id"]
    events.attach_edit(folder, ship, "Claude (daily review)", title="Written by a model")
    events.attach_edit(folder, bank, "A. Reader", title="Written by a person")
    before = (folder / "event_edits.json").read_bytes()
    result = events.build(folder, now=NOW)
    titles = {e["event_id"]: e["title"] for e in result["events"]}
    assert titles[ship] == rows["shipping"]["title"] and titles[bank] == "Written by a person"
    assert result["coverage"]["ai_edits_not_used"] == 1 and result["method"] == "fixed rules"
    assert (folder / "event_edits.json").read_bytes() == before
    both = events.build(folder, now=NOW, with_ai_edits=True)
    assert {e["title"] for e in both["events"]} == {"Written by a model", "Written by a person"}


@pytest.mark.parametrize(("title", "hidden"), [
    ("Zelenskyy celebrates Christmas with troops", True),
    ("Gold price today: yellow metal steadies near record", True),
    ("India and Oman discuss ways to strengthen bilateral ties", True),
    ("Trump signs order for 100% tariff on anthracite coal imports", False),
    ("Iran says it fired missiles at US base in Kuwait", False)])
def test_noise(title, hidden):
    event = {"title": title, "verification": "corroborated"}
    assert bool(auto.noise(event, [title], [])) is hidden
    assert auto.noise(event | {"verification": "official"}, [title], []) is None


def test_two_events_on_one_rate_decision_are_one_matter():
    made = grouper([item(t, s, h) for t, s, h in [
        ("ECB raises interest rates by 25 basis points", "a.com", 0),
        ("ECB raises interest rates by a quarter point to 3%", "b.com", 1),
        ("Lagarde: interest rate decision of ECB was unanimous after long debate", "c.com", 9),
        ("Unanimous ECB decided on interest rate, Lagarde tells reporters after debate", "d.com", 10),
        ("Bank of Japan hikes interest rates to 31-year high", "e.com", 3),
        ("Bank of Japan lifts interest rates, highest in 31 years", "f.com", 4)]])
    pairs = auto.same_matter(made)
    joined = {i for pair in pairs for i in pair}
    japan = {e.id for e in made.events.values() if "Japan" in e.stories[0].first.title}
    assert len(pairs) == len(made.events) - 2 and not joined & japan


@pytest.mark.parametrize(("title", "kind"), [
    ("Japan unemployment rate rises to 2.5% in November", "macro_data"),
    ("India and EU sign free trade agreement, tariffs to fall", "trade_agreement"),
    ("Oil prices rise after tanker attack", "resource_disruption"),
    ("Pentagon chief summoned to testify before Congress over war", "politics")])
def test_category(title, kind):
    one = story(title, "a.com", "b.com")
    assert auto.category([one], one.first) == kind


def test_two_words_with_a_second_sense():
    assert "strait" not in rules.concepts("48 yaşındaki adam boğazı kesilmiş halde bulundu", "tur")
    assert "strait" in rules.concepts("Hürmüz Boğazı kapandı, gemiler bekliyor", "tur")
    assert "missile" not in rules.concepts("Ракету «Союз-2.1б» запустили с космодрома", "rus")
    assert "missile" in rules.concepts("Россия выпустила ракеты по Киеву", "rus")


@pytest.mark.parametrize(("title", "clean"), [
    ("Breaking News: Iran closes strait to all tankers | World News | Example.com",
     "Iran closes strait to all tankers"),
    ("Iran closes strait to all tankers - The Example Times", "Iran closes strait to all tankers"),
    ("Tanker hit by mine near Hormuz - UKMTO says", "Tanker hit by mine near Hormuz - UKMTO says")])
def test_site_names_are_stripped(title, clean):
    assert auto.tidy(title) == clean


def test_a_title_from_the_data_when_no_headline_is_english(data):  # noqa: F811
    Store(data / "engine.db").run("test", [
        news(t, s, h, "spa") for t, s, h in [
            ("Ataque a un petrolero de Irán en el golfo, dice Omán", "elpais.com", 5),
            ("Omán confirma ataque a petrolero de Irán en el golfo", "b.es", 4),
            ("Petrolero de Irán arde tras ataque en el golfo de Omán", "c.es", 3)]], backfilled=False)
    made = [e for e in events.build(data, now=NOW)["events"] if e["title_from"] == "data"]
    assert len(made) == 1 and made[0]["title"].startswith("Attack on ships reported")
    assert "put together from the data" in made[0]["summary"]


def test_a_summary_holds_only_facts_of_the_data(data):  # noqa: F811
    (event,) = events.build(data, now=NOW)["events"]
    assert event["title_from"] == "headline"
    text = re.sub(r"\"[^\"]*\"", "", event["summary"])
    assert "3 independent publishers" in text and "No official document yet" in text
    assert "25 December 2026" in text and "reuters.com" in text


@pytest.mark.parametrize(("titles", "found"), [
    (["Trump imposes 100% tariff on anthracite coal imports"], "section-232-anthracite-coal-2026"),
    (["Trump administration to impose 15% tariff on refined copper imports from January 1"],
     "section-232-refined-copper-2027"),
    (["Trump raises tariffs on Canadian cars to 35%"], "section-232-canada-autos-2027"),
    (["US keeps 50% tariff on copper pipes"], "section-232-copper"),
    (["Four tankers hit mines near Strait of Hormuz"], "hormuz-oil-shock-2026"),
    (["US Senate passes bill to curb chip exports to China"], "match-act-2026"),
    (["Trump says he won't sign chip export control bill but will let it become law"],
     "match-act-2026"),
    (["Trump won't sign AI chip export bill but will let it become law"],
     "ai-chip-limits-china-2026"),
    (["Congress passes bill banning Nvidia Blackwell sales to China"], "ai-chip-limits-china-2026"),
    (["Chipmaking equipment makers face China curbs under US bill"], "match-act-2026"),
    (["Nvidia shares fall as China demand slows"], None),
    (["India imposes anti-dumping duty on Chinese steel"], None),
    (["Canada slaps tariffs on US steel"], None),
    (["Trump and Xi meet", "Xi visits Miami", "Oil prices rise on Iran war"], None)])
def test_link_to_a_known_measure(titles, found):
    assert auto.impact_id([story(t, "a.com") for t in titles]) == found


def test_a_title_and_a_fifth_of_the_headlines_are_enough_for_a_link():
    names = ["China warns US over chip bill on exports", "Trump and Xi meet in China", "US and China talk",
             "Xi visits US"]
    stories = [story(t, "a.com") for t in names]
    assert auto.impact_id(stories) is None
    assert auto.impact_id(stories, names[0]) == "match-act-2026"


def test_every_link_rule_names_a_file_and_says_why():
    with auto.MEASURES.open(encoding="utf-8", newline="") as file:
        rows = list(csv.DictReader(file))
    for row in rows:
        # The daily run writes these files.
        if row["impact_id"] in {rates.NAME, swings.DOLLAR, *(m[0] for m in swings.MATERIALS.values())}:
            continue
        shock = json.loads((ROOT / "shocks" / f"{row['impact_id']}.json").read_text())
        assert shock["status"] not in ("ended", "withdrawn") and row["words"] and row["why"]
