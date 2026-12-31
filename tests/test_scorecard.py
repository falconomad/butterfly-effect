"""One score per company, on invented data. The expected numbers are worked out by hand."""

import ast
import json
import math
import re
from datetime import timedelta
from pathlib import Path

import pytest
from api_data import FUEL, NEXT, NOW, change, companies, link, make, news

from globalintel import scorecard as sc

SRC = Path(sc.__file__).parent


def cards(folder, **more):
    make(folder, **more)
    return read(folder)


def read(folder):
    body = json.loads((folder / "site" / "scorecards.json").read_text())
    return {c["ticker"]: c for c in body["cards"]} | {"file": body}


def test_the_scale_and_the_formula():
    assert [round(sc.magnitude(p)) for p in (0, 0.1, 1, 10, 100, 1e9)] == [0, 26, 50, 75, 100, 100]
    assert sc.magnitude(-3) == 0
    assert sc.score(0, 0) == 50 and sc.score(1e9, 0) == 100 and sc.score(0, 1e9) == 0
    assert sc.score(2, 2) == 50 and sc.score(1, 0) + sc.score(0, 1) == 100
    assert sc.score(0, 2) == round(50 - 25 * math.log10(201) / 2) == 21


def test_figures_of_measures_in_force_make_the_score(tmp_path):
    found = cards(tmp_path, events=[])
    air, oil, chip = found["AIRX"], found["OILX"], found["CHPX"]
    assert air["negative"]["pct_sales"] == 2 and air["score"] == 21 == air["score_without_news"]
    assert oil["positive"]["pct_sales"] == 4 and oil["score"] == sc.score(4, 0) == 83
    # 5% of sales is lost. Only the margin of 40% on them is lost profit.
    assert chip["negative"]["pct_sales"] == pytest.approx(2)
    assert (air["confidence"], found["REFX"]["confidence"]) == ("medium", "low")


def test_what_is_not_in_force_is_named_but_not_counted(tmp_path):
    air = cards(tmp_path, events=[])["AIRX"]
    assert [d["event_id"] for d in air["drivers"]] == [FUEL]  # not the proposed, not the ended one
    assert [(c["event_id"], c["score_if"]) for c in air["could_come_next"]] == [
        (NEXT, sc.score(0, 3))]


def test_news_that_belongs_to_a_measure_is_not_counted_twice(tmp_path):
    hit = {"category": "disaster", "countries": ["CN"], "severity": 0.8}
    title = "China port hit by massive explosion"
    alone = cards(tmp_path / "a", events=[news("ev-1", title, **hit)])["CHPX"]
    tied = cards(tmp_path / "b", events=[news("ev-1", title, **hit, impact_id=FUEL)])["CHPX"]
    assert [d["kind"] for d in alone["drivers"]] == ["measure", "news"]
    assert [d["kind"] for d in tied["drivers"]] == ["measure"]
    over = cards(tmp_path / "c", events=[news("ev-1", title, **hit, status="resolved")])["CHPX"]
    assert [d["kind"] for d in over["drivers"]] == ["measure"]


def test_the_figure_of_a_news_event(tmp_path):
    event = news("ev-1", "China port hit by massive explosion nationwide", "disaster", ["CN"], 0.8)
    driver = cards(tmp_path, events=[event])["CHPX"]["drivers"][1]
    central = 0.4 * 0.8 * 1 * sc.STAKE  # share in China x severity x credibility x stake
    assert driver["down"] == pytest.approx([central / 3, central, central * 3], abs=1e-4)
    assert driver["path"] == ["ev-1", "country:CN", "company:CHPX"]
    local = news("ev-1", "China port hit by massive explosion", "disaster", ["CN"], 0.8)
    small = cards(tmp_path / "b", events=[local])["CHPX"]["drivers"][1]
    assert small["down"][1] == pytest.approx(central * sc.LOCAL, abs=1e-4)


def test_repeated_news_fades(tmp_path):
    many = [news(f"ev-{n}", f"China quake kills {n} people nationwide", "disaster", ["CN"], 0.8)
            for n in range(2, 6)]
    found = [d for d in cards(tmp_path, events=many)["CHPX"]["drivers"] if d["kind"] == "news"]
    assert [d["counted"] for d in found] == [1, 0.5, 0.25, 0.125]
    assert sum(d["down"][1] for d in found) < 2 * found[0]["down"][1]


def test_events_of_one_storyline_count_once():
    def driver(key, size):
        return {"event_id": key, "kind": "news", "group": "g", "up": [0, 0, 0], "down": [0, size, size]}
    drivers = [driver("a", 0.2), driver("b", 0.4), driver("c", 0.3)]
    sc.fade(drivers, {"a": "line-1", "b": "line-1", "c": "line-2"})
    assert {d["event_id"]: d["down"][1] for d in drivers} == {"b": 0.4, "c": 0.15}


@pytest.mark.parametrize("title", [
    "China could be hit by an earthquake", "China denies that a blast hit its port",
    "Anniversary of the China quake that killed thousands", "China plans for a strike on its ports",
    "Study: China floods of 1931 killed millions", "Threat of a blackout in China"])
def test_what_did_not_happen_is_ignored(tmp_path, title):
    assert sc.NOT_SO.search(title)
    found = cards(tmp_path, events=[news("ev-1", title, "disaster", ["CN"], 1)])
    assert [d["kind"] for d in found["CHPX"]["drivers"]] == ["measure"]
    assert found["file"]["coverage"]["news_without_a_rule"] == 1


def meaning(title, kind, countries, goods=()):
    return [(w, x, round(s, 2)) for w, x, s, _ in sc.meaning(
        news("e", title, kind, countries), list(goods))]


def test_direction_of_news():
    assert meaning("US imposes sanctions on China", "sanctions", ["US", "CN"]) == [
        ("place", "CN", -1)]
    assert meaning("EU imposes sanctions on China", "sanctions", ["CN"]) == []  # not the US
    assert meaning("US and Vietnam sign trade deal", "trade_agreement", ["US", "VN"]) == [
        ("place", "VN", 1)]
    assert meaning("Oil terminal struck", "shipping", [], ["crude_oil"]) == [
        ("goods", "crude_oil", -0.1)]
    assert meaning("Oil terminal reopens", "shipping", [], ["crude_oil"]) == [
        ("goods", "crude_oil", 0.1)]
    # A bridge that opens again after an attack is not a new attack.
    assert meaning("Crimea bridge re-opens after strikes", "infrastructure_attack", ["UA"]) == []


def story(*titles, title=None, kind="trade_agreement", countries=("US", "CN"), **more):
    """A story with these English headlines, one a day, and the title that was picked for it."""
    sources = [{"title": t, "language": "en", "published_at": f"2026-12-{n + 1:02}T00:00:00+00:00"}
               for n, t in enumerate(titles)]
    return news("ev", title or titles[-1], kind, countries, history=[], sources=sources, **more)


def read_story(*titles, **more):
    return [(which, round(sign, 2)) for _, which, sign, _ in sc.reading(story(*titles, **more), [])]


DEAL, SAME = "US and China sign trade deal", "US-China trade deal is done, minister says"
BAN = "US imposes sanctions on China"


def test_a_new_wording_of_the_title_changes_nothing():
    for title in (DEAL, SAME):
        assert read_story(DEAL, DEAL + " in Geneva", SAME, title=title) == [("CN", 1)]
    # The case of 27 December 2026: one headline of many said "agree", and that was the title.
    many = [f"US-China trade truce extended by six months, report {n}" for n in range(12)]
    odd = "US, China agree to extend trade truce for 6 months"
    assert read_story(*many, odd, title=odd) == read_story(*many, odd, title=many[0]) == []


def test_the_shown_headline_tells_what_was_counted():
    told = story(DEAL, DEAL + " in Geneva", "Colombia announces US deal")
    assert sc.label(told, sc.reading(told, []), []) == DEAL + " in Geneva"
    assert sc.label(told | {"title": DEAL}, sc.reading(told, []), []) == DEAL


def test_a_real_turn_changes_the_reading():
    floods = [f"Floods kill {n} in Peru" for n in range(20, 26)]
    peace = ["Peru rebels agree ceasefire", "Peru and rebels sign ceasefire deal"]
    def told(*titles):
        return read_story(*titles, kind="conflict", countries=["PE"])
    assert told(*floods) == [("PE", -0.1)]
    assert told(*floods, peace[0]) == [("PE", -0.1)]  # one headline is not enough
    assert told(*floods, *peace) == [("PE", 1)]
    assert told(*floods, *peace, "Peru: 9 killed in attack", "Peru: blast kills 4") == [("PE", -0.1)]


def test_a_story_without_an_english_headline():
    def made(title, kind):
        return sc.reading(story(title=title, kind=kind, title_from="data"), [])
    assert made("News on sanctions: United States, China", "sanctions") == []
    # The list of countries is ours. It does not say in which of them it happened.
    assert made("Attack on energy sites reported: Ukraine, Moldova, Russia", "infrastructure_attack") == []
    assert read_story(BAN, kind="sanctions") == [("CN", -1)]


def test_a_maker_gains_from_what_hurts_a_buyer(tmp_path):
    event = news("ev-1", "All oil exports halted as fuel depots are struck, blockade goes on",
                 "resource_disruption", [], 1)
    found = cards(tmp_path, events=[event])
    maker = next(d for d in found["OILX"]["drivers"] if d["kind"] == "news")
    buyer = next(d for d in found["AIRX"]["drivers"] if d["kind"] == "news")
    assert maker["up"][1] == pytest.approx(0.8 * sc.STAKE) and maker["down"][1] == 0
    assert buyer["down"][1] == pytest.approx(0.2 * sc.STAKE) and buyer["up"][1] == 0


def test_a_blow_is_passed_on_one_step_and_no_further(tmp_path):
    ties = [link("SOFX", "CHPX", "supplier"), link("SHPX", "SOFX", "supplier")]
    found = cards(tmp_path, ties=ties)
    first = next(d for d in found["CHPX"]["drivers"] if d["kind"] == "news")
    second = next(d for d in found["SOFX"]["drivers"] if d["kind"] == "chain")
    assert second["path"] == ["ev-china", "country:CN", "company:CHPX", "company:SOFX"]
    assert second["down"][1] == pytest.approx(first["down"][1] * sc.SECOND)
    assert not found["SHPX"]["drivers"]
    # A gain at a supplier is not passed on.
    gain = news("ev-1", "US and China sign trade deal", "trade_agreement", ["US", "CN"], 1)
    assert not [d for d in cards(tmp_path / "b", events=[gain], ties=ties)["SOFX"]["drivers"]
                if d["kind"] == "chain"]


def test_unknown_is_null_and_not_fifty(tmp_path):
    none = cards(tmp_path)["HLDX"]
    assert none["confidence"] == "insufficient"
    assert {none[k] for k in ("score", "score_low", "score_high", "score_without_news",
                              "better_than_pct", "change", "part_from_figures")} == {None}


def test_the_range_holds_the_score(tmp_path):
    found = cards(tmp_path)
    known = [c for t, c in found.items() if t != "file" and c["score"] is not None]
    assert len(known) == 5
    assert all(c["score_low"] <= c["score"] <= c["score_high"] for c in known)
    # A gain in the low case and a cost in the high case must not turn the range around.
    size = sc.from_figures(["X", 0, [], [None, [1, 0.5, -2], None, []], 0], 0.4)
    assert size == {"up": [0, 0.5, 1], "down": [0, 0, 2]}


def test_change_against_the_last_day(tmp_path):
    first = cards(tmp_path, events=[], now=NOW - timedelta(days=2))
    assert first["file"]["compared_with"] is None and first["CHPX"]["change"] is None
    second = cards(tmp_path)
    assert second["file"]["compared_with"] == "2026-12-24"
    assert second["CHPX"]["change"] == second["CHPX"]["score"] - first["CHPX"]["score"] < 0
    assert second["AIRX"]["change"] == 0 and second["HLDX"]["change"] is None
    sc.build(tmp_path, NOW)  # again on the same day: still against the day before
    assert read(tmp_path)["file"]["compared_with"] == "2026-12-24"


def test_rank_and_missing_input(tmp_path):
    found = cards(tmp_path)
    assert found["OILX"]["better_than_pct"] == 80  # better than 4 of the 5 with a score
    assert found["CHPX"]["better_than_pct"] == 0
    with pytest.raises(SystemExit, match="companies.json"):
        sc.build(tmp_path / "empty", NOW)
    change(tmp_path, "impacts", impacts=[])
    assert sc.build(tmp_path, NOW)["coverage"]["measures_counted"] == 0


def test_a_link_that_was_not_named_again_counts_no_more(tmp_path):
    ties = [link("SHPX", "commodity:crude_oil", "uses_commodity"),
            link("SOFX", "commodity:crude_oil", "uses_commodity", status="not named again")]
    firms = {f["ticker"]: sc.Firm(f, [x for x in ties if x["from"] == f["ticker"]], {})
             for f in companies()}
    assert firms["SHPX"].uses["crude_oil"][0] == sc.STATED and not firms["SOFX"].uses


def test_no_ai_model_is_used_anywhere():
    """No module of an AI provider is imported, and no address of one is in the code."""
    banned = {"openai", "anthropic", "google.generativeai", "google.genai", "vertexai", "cohere",
              "mistralai", "groq", "litellm", "langchain", "llama_index", "llama_cpp", "ollama",
              "transformers", "torch", "tensorflow", "huggingface_hub", "sentence_transformers",
              "replicate", "together", "boto3", "dspy"}
    hosts = ("api.openai", "api.anthropic", "generativelanguage", "api.mistral", "api.cohere",
             "api.groq", "openrouter", "huggingface", ":11434")
    paths = sorted(SRC.rglob("*.py"))
    assert len(paths) > 30
    for path in paths:
        text = path.read_text(encoding="utf-8")
        for node in ast.walk(ast.parse(text)):
            names = [a.name for a in node.names] if isinstance(node, ast.Import) else (
                [f"{node.module}.{a.name}" for a in node.names] + [node.module]
                if isinstance(node, ast.ImportFrom) and node.module and not node.level else [])
            for name in names:
                assert not any(name == b or name.startswith((f"{b}.", f"{b}_")) for b in banned), (
                    path.name, name)
        assert not [h for h in hosts if h in text], path.name


def test_the_network_page_holds_what_the_scorecards_say(tmp_path):
    from globalintel import network_page
    data, out = make(tmp_path / "live"), tmp_path / "out"
    made = network_page.build(data, out)
    cards = {c["ticker"]: c for c in json.loads(
        (data / "site" / "scorecards.json").read_text())["cards"]}
    start = json.loads((out / "start.json").read_text())
    assert made["companies"] == len(cards) == len(start["companies"])
    for ticker, _, _, score, part, top in start["companies"]:
        card = json.loads((out / "cards" / f"{part}.json").read_text())[ticker]
        assert score == card["score"] == cards[ticker]["score"]
        assert len(card["drivers"]) == len(cards[ticker]["drivers"])
        assert top in {d["id"] for d in card["drivers"]} | {None}
        for d in card["drivers"]:   # an event names every company that it has an effect on
            if d["up"] != d["down"]:
                hit = dict(map(tuple, start["events"][d["id"]]["hit"]))
                assert hit[ticker] == pytest.approx(d["up"] - d["down"], abs=1e-5)
    assert "world" not in start
    for told in start["stories"]:
        assert told["why"] is None if told["n"] else told["why"]
        assert told["n"] == len({t for i in told["effect"] for t, _ in start["events"][i]["hit"]})
    page = (out / "index.html").read_text()
    code = {f.name: f.read_text() for f in out.glob("*.js")}
    assert not [n for n, c in code.items() for bad in ("innerHTML", "insertAdjacentHTML", "document.write", "eval(")
                if bad in c + page]
    assert "It is not a probability, a price forecast, a recommendation" in code["app.js"]
    for name, text in code.items():     # every module that is asked for is there
        for wanted in re.findall(r"""(?:from|import) ?\(?["`]\./([\w.]+)["`]""", text):
            assert (out / wanted).is_file(), (name, wanted)
    for wanted in re.findall(r"""view\("(\w+)", "(\w+)"\)""", code["app.js"]):
        assert re.search(rf"export (?:async )?function {wanted[1]}\b", code[f"{wanted[0]}.js"]), wanted
    for wanted in re.findall(r"url\(([\w.-]+)\)", (out / "app.css").read_text()):
        assert (out / wanted).is_file(), wanted
    named = set(re.findall(r'<link rel="(?:icon|apple-touch-icon|manifest)" href="([^"]+)"', page))
    named |= {i["src"] for i in json.loads((out / "site.webmanifest").read_text())["icons"]}
    assert len(named) == 7 and all((out / name).is_file() for name in named)


def test_the_page_of_a_measure_has_a_short_name_a_summary_and_its_latest_news(tmp_path):
    from globalintel.network_page import describe
    now, oil = NOW, "hormuz-oil-shock-2026"
    held = {oil: {"t": "Long title"}, "ev-1": {"t": "Port hit"}, "new-measure": {"t": "Its own title"}}
    told = [news(n, t, "conflict", ["IR"], independent_sources=v, first_seen=now.isoformat(),
                 latest_development=(now - timedelta(days=d)).isoformat(), impact_id=i)
            for n, t, v, d, i in [("ev-1", "Port hit", 9, 0, None), ("ev-2", "Tanker hit", 50, 0, oil),
                                  ("ev-3", "Less told", 5, 0, oil), ("ev-4", "Old", 99, 9, oil)]]
    describe(held, told, tmp_path, now)
    assert held[oil]["t"] != "Long title" == held[oil]["full"] and held[oil]["sum"]
    assert held[oil]["head"] == "Tanker hit" and held[oil]["since"] == "2026-02-28"
    assert held["ev-1"]["since"] == now.date().isoformat() and held["ev-1"]["pub"] == 9
    assert held["new-measure"]["t"] == "Its own title"     # no short name yet: the full one is used


def test_a_story_that_reaches_nobody_is_still_listed():
    from globalintel.network_page import stories
    now = NOW
    def hours(n):
        return (now - timedelta(hours=n)).isoformat()
    titles = {"a": "US strikes Cuba", "b": "War goes on", "c": "Tanker hit", "d": "Quiet since"}
    def made(name, voices, last, **more):
        return news(name, titles[name], "conflict", ["CU", "US"], independent_sources=voices,
                    latest_development=last, first_seen=hours(200)) | more
    told = [made("a", 200, hours(0)), made("b", 900, hours(5)),
            made("c", 50, hours(2), impact_id="oil"), made("d", 999, hours(9 * 24))]
    lines = [{"storyline_id": e["event_id"], "title": e["title"], "kind": "topic", "countries": e["countries"],
              "first_seen": e["first_seen"], "latest_development": e["latest_development"],
              "independent_sources": e["independent_sources"], "events": [e["event_id"]], "developments": []}
             for e in told]
    rows = stories(lines, told, {"oil": {"n": 7, "hit": [[str(i), 1] for i in range(7)]}}, now)
    assert [r["id"] for r in rows] == ["a", "c", "b"]     # latest report first, old news not at all
    assert rows[0]["n"] == 0 and "No company in our data" in rows[0]["why"]
    assert rows[1]["n"] == 7 and rows[1]["effect"] == ["oil"] and rows[1]["why"] is None
    assert "no clear effect" in rows[2]["why"]


def test_a_war_weighs_more_than_a_disaster_or_a_truce_as_past_trade_shows():
    def size(kind):
        touch = {"country": "UA", "effect": "x", "kind": kind, "sign": -1, "size": 1.0, "part": 1.0, "why": "w"}
        return abs(sc.reading({"reading": {"touches": [touch], "loss": {}}}, [])[0][2])
    assert size("attack") == size("clash") == 3 * size("cyber") == 12 * size("disaster")
    assert size("truce") == size("disaster") < size("sanction") == 1


def test_the_parts_of_a_card_add_up_to_its_totals():
    def one(kind, up, down, path, sure="low", event="e"):
        return {"event_id": event, "kind": kind, "up": [0, up, 0], "down": [0, down, 0], "path": path,
                "why": "War where it does business: it has plants there.", "confidence": sure}
    drivers = [one("measure", 0, 0.6, ["m", "mechanism:import_duty", "company:A"], "medium"),
               one("news", 0, 0.1, ["e", "country:IL", "company:A"]),
               one("news", 0.1, 0, ["f", "country:IL", "company:A"], event="papers"),
               one("chain", 0, 0.2, ["e", "company:B", "company:A"])]
    parts = sc.made_of(drivers)
    assert sum(p["up"] for p in parts) == pytest.approx(0.1)
    assert sum(p["down"] for p in parts) == pytest.approx(0.9)
    assert parts[0]["through"] == "import duty" and parts[0]["part"] == 0.6
    assert [p["reach"] for p in parts].count("indirect") == 1
    assert sc.sure_of(drivers, {"papers"}) == {"event_documented": 0.7, "size_from_own_figures": 0.6}
    assert sc.sure_of([], set()) is None

def test_every_way_of_working_has_a_timing_or_says_not_known():
    from globalintel import timing
    assert timing.of('import duty')['known_from'] == 'definition'
    assert timing.of('something new') == {'starts': 'not known', 'lasts': 'not known', 'known_from': 'judgement'}


def test_an_attack_on_the_union_does_not_stop_the_scores():
    touch = {"kind": "attack", "country": "EU", "part": 1.0, "sign": -1, "size": 0.3, "headline": "Attack on EU ships"}
    event = {"reading": {"touches": [touch], "actor": [], "goods": [], "route": "", "site": ""}}
    assert sc.regional(event, {"RCL"}) == ({}, [])


def limits(*titles, countries=("CN",)):
    told = {"touches": [], "loss": dict.fromkeys(("gallium_germanium", "vegetable_oils", "semiconductors", "crude_oil"), "t")}
    sources = [{"language": "en", "title": t, "published_at": f"2026-12-0{n}"} for n, t in enumerate(titles, 1)]
    event = {"category": "export_control", "countries": list(countries), "title": titles[0], "sources": sources,
             "reading": told}
    return [(what, which, sign < 0) for what, which, sign, _ in sc.reading(event, sc.goods_words())]


def test_a_limit_on_exports_makes_a_good_scarce_for_its_users():
    assert limits("China imposes export curbs on gallium and germanium") == [("goods", "gallium_germanium", True)]
    assert limits("Indonesia bans palm oil exports", countries=("ID",)) == [("goods", "vegetable_oils", True)]
    # What the US keeps at home is not scarce for US companies. A plan is not a limit.
    assert limits("US announces new export controls on semiconductors for China", countries=("US", "CN")) == []
    assert limits("China considers export curbs on gallium") == []


def test_the_reach_of_an_event_counts_dollars_and_not_headlines():
    class Firm:
        def __init__(self, sales): self.sales = sales
    big = {"event_id": "e1", "up": [0, 0, 0], "down": [0, 0.1, 0.3]}
    small = {"event_id": "e2", "up": [0, 1.0, 3], "down": [0, 0, 0]}
    got = sc.reach_of({"A": [big], "B": [small, big], "C": [big]}, {"A": Firm(5e11), "B": Firm(1e10), "C": Firm(None)})
    assert got["e1"] == {"rank": 1, "companies": 3, "gain_musd": 0.0, "loss_musd": 510.0}
    assert got["e2"] == {"rank": 2, "companies": 1, "gain_musd": 100.0, "loss_musd": 0.0}
