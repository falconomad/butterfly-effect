"""World news: feeds, GDELT rows, headline rules, grouping, history and the file for the site."""

import io
import json
import time
import zipfile
from datetime import UTC, datetime, timedelta

import pytest

from globalintel import event_rules as rules
from globalintel import events, places, schema
from globalintel.events_group import Event, Grouper, Item, Story, Weights, independent, tokens
from globalintel.sources import feeds, gdelt
from globalintel.store import Document, Store

NOW = datetime(2026, 12, 26, 12, tzinfo=UTC)


def item(title, site="a.com", hours=0.0, language="en", **more):
    at = NOW - timedelta(days=2) + timedelta(hours=hours)
    url = f"https://{site}/{abs(hash((title, hours)))}"
    code = "eng" if language == "en" else language
    base = {"source": "gdelt", "key": url, "url": url, "title": title, "language": language,
            "published": at, "seen": at, "received": at.isoformat(), "day_only": False,
            "publisher": site, "voice": rules.publisher_group(site),
            "category": rules.category(title, code) or "conflict", "official": False,
            "countries": places.in_title(title) if language == "en" else [],
            "concepts": rules.concepts(title, code)}
    return Item(**(base | more))


def grouper(items):
    made = Grouper(Weights([tokens(i) for i in items]))
    for one in items:
        made.add(one)
    return made


def story(title, *sites, **more):
    return Story([item(title, s, n / 10, **more) for n, s in enumerate(sites)], "e", {})


# ------------------------------------------------------------------------------- headline rules


@pytest.mark.parametrize(("title", "kind"), [
    ("US Treasury imposes new sanctions on Iranian oil network", "sanctions"),
    ("Trump signs order for 100% tariff on anthracite coal imports in 2027", "tariff"),
    ("Tanker hit near Iraq's Basrah Oil Terminal, UKMTO says", "shipping"),
    ("Bank of Japan set to hike rates to 31-year high", "central_bank"),
    ("Ukraine drones hit Russian oil refinery", "infrastructure_attack"),
    ("At least 600 injured after huge blast at explosives factory in Serbia", "disaster"),
    ("Venture Global and PTT Announce 20-Year LNG Sales and Purchase Agreement", "corporate"),
    ("Barcelona Airport Security Strikes Set for Christmas", None),
    ("Trai frees up domestic leased circuit tariffs", None),
    ("Bank of Korea workers declare 'all-out war' over relocation", None),
])
def test_category_of_a_headline(title, kind):
    assert rules.category(title) == kind


def test_other_languages_share_concepts():
    assert "sanction" in rules.concepts("Nuevas sanciones de la UE contra Rusia", "es")
    assert "sanction" in rules.concepts("США ввели санкции против Ирана", "ru")
    assert rules.category("De la Espriella sancionó la reforma tributaria", "es") != "sanctions"


def test_places_and_market_wraps():
    assert places.in_title("China and the UK meet in Congo")[:3] == ["CN", "GB", "CD"]
    assert rules.COMMENTARY.search("Dollar steadies near 21-month high ahead of US inflation data")


# ----------------------------------------------------------------------------------- the sources


RSS = b"""<?xml version="1.0"?><rss version="2.0"><channel><title>x</title><item>
<title>Security Council renews sanctions on Libya</title><link>https://news.un.org/a</link>
<description>Short &lt;b&gt;text&lt;/b&gt;.</description>
<pubDate>Fri, 25 Dec 2026 10:00:00 +0000</pubDate></item></channel></rss>"""


def test_feed_items_are_plain_text():
    (found,) = feeds.items(RSS)
    assert found["title"] == "Security Council renews sanctions on Libya"
    assert "<b>" not in json.dumps(found)


def test_feed_with_a_doctype_is_refused():
    with pytest.raises(ValueError):
        feeds.items(b'<?xml version="1.0"?><!DOCTYPE r [<!ENTITY a "b">]><rss>&a;</rss>')


def gkg(title, url="https://www.example.com/news/1", language=""):
    row = [""] * 27
    row[1], row[2], row[3], row[4] = "20261226100000", "1", "example.com", url
    row[10] = "1#Iran#IR#IR#32#53#IR#0#40"
    row[25] = language
    row[26] = f"<PAGE_TITLE>{title}</PAGE_TITLE>"
    return row


def test_gdelt_keeps_only_our_subjects_and_no_text():
    kept = gdelt.to_document(gkg("US imposes new sanctions on Iran oil exports"), {})
    assert kept.payload["category"] == "sanctions"
    assert kept.payload["title_countries"] == ["US", "IR"]
    assert not {"text", "body", "content"} & set(kept.payload)
    assert gdelt.to_document(gkg("Ten easy recipes for a quiet winter evening"), {}) is None
    assert gdelt.to_document(gkg("US imposes new sanctions on Iran", "javascript:alert(1)"), {}) is None


def test_gdelt_zip_and_slots():
    raw = io.BytesIO()
    with zipfile.ZipFile(raw, "w") as file:
        file.writestr("x.csv", "a\tb\nc\td\n")
    assert list(gdelt.rows(raw.getvalue())) == [["a", "b"], ["c", "d"]]
    start = datetime(2026, 12, 26, 10, 7, tzinfo=UTC)
    found = gdelt.slots(start, start + timedelta(hours=1))
    assert found and all(s.minute % 15 == 0 and s.second == 0 for s in found)


# ------------------------------------------------------------------------------------- grouping


def test_same_story_is_one_event_and_another_is_not():
    items = [item("Strong earthquake in northwest China kills at least 39", "a.com"),
             item("Earthquake in northwest China kills at least 61", "b.com", 3),
             item("Central bank of Egypt holds key interest rates at 20%", "c.com", 4)]
    member = grouper(items).member
    assert member[items[0].id] == member[items[1].id] != member[items[2].id]


def test_an_old_event_takes_no_new_document():
    title = "Strong earthquake in northwest China kills at least 39"
    items = [item(title, "a.com"), item(title, "b.com", 24 * 6)]
    assert len(grouper(items).events) == 2


def test_shared_page_furniture_is_not_a_copy():
    marks = {1, 2, 3, 4}
    items = [item("Russia and Ukraine begin ceasefire", "a.com", sketch=marks),
             item("Bank of Japan raises interest rates again", "b.com", 1, sketch=marks)]
    assert len(grouper(items).events) == 2


def test_commentary_never_starts_an_event():
    made = grouper([item("Why the war in Sudan matters", commentary=True)])
    assert not made.events


def test_syndicated_copies_count_once():
    agency = story("Blast hits port in Yemen", "a.com", "b.com", "c.com")
    assert independent([agency]) == 1
    second = story("Yemen port struck by blast", "a.com", "b.com", "c.com")
    assert independent([agency, second]) == 1          # one supplier, two of its texts
    assert independent([agency, story("Explosion at Yemen harbour", "d.com")]) == 2


# --------------------------------------------------------------------------------------- history


def test_history_names_each_kind():
    titles = [("Earthquake in northern Chile kills 10", "a.com", {}),
              ("Chile earthquake kills 40, rescuers say", "b.com", {}),
              ("Chile government denies earthquake warning was ignored", "c.com", {}),
              ("Statement on the earthquake in Chile", "gov.example", {"official": True})]
    event = Event("e", [Story([item(t, s, n * 3, **m)], "e", {}) for n, (t, s, m) in enumerate(titles)])
    entries, repeats = events.history(event, NOW)
    assert [e["kind"] for e in entries] == [
        "new_event", "material_change", "contradiction", "official_confirmation"]
    assert repeats == 0


def test_shorten_keeps_first_last_and_limit():
    entries = [{"at": f"2026-12-{10 + n // 3}T0{n % 3}:00", "kind": "new_development", "title": str(n),
                "share_new": 0.5} for n in range(30)]
    kept = events.shorten(entries)
    assert len(kept) == 10
    assert (kept[0]["title"], kept[-1]["title"]) == ("0", "29")


def test_deaths():
    assert events.deaths("At least 1,200 people killed in floods") == 1200
    assert events.deaths("Oil falls to lowest since 2003") is None


# ------------------------------------------------------------------------------ the whole build


def news(title, site, hours, language="en"):
    seen = (NOW - timedelta(hours=hours)).isoformat()
    code = "eng" if language == "en" else language
    url = f"https://{site}/{title[:20].replace(' ', '-')}"
    return Document("gdelt", url, url, title, seen, {
        "domain": site, "language": language, "seen": seen, "title_countries": places.in_title(title),
        "lead_countries": [], "people": [], "organisations": [], "names": [], "sketch": [],
        "place": None, "concepts": sorted(rules.concepts(title, code))})


FILLER = [  # all from one site, so never shown: they give words their weight
    f"{act} in {place}" for place in ("Peru", "Kenya", "Norway", "Chile", "Laos", "Fiji")
    for act in ("Parliament passes budget", "Flood kills 30", "Army launches offensive",
                "Government signs trade agreement")]


@pytest.fixture
def data(tmp_path):
    Store(tmp_path / "engine.db").run("test", [
        news("Tanker hit by drone near Iraq oil terminal", "reuters.com", 30),
        news("Iraq says drone struck tanker at Basrah oil terminal, two crew hurt", "b.com", 28),
        news("Tanker ablaze after drone attack near Basrah terminal in Iraq", "c.com", 27),
        news("Egypt central bank holds key interest rates at 20%", "d.com", 20),
        *[news(t, "filler.com", 40) for t in FILLER]], backfilled=False)
    return tmp_path


def test_build_writes_a_valid_file_and_drops_single_reports(data):
    result = events.build(data, now=NOW)
    assert not schema.errors(result, "events")
    (shown,) = result["events"]
    assert shown["category"] == "shipping"
    assert shown["verification"] == "corroborated"
    assert shown["independent_sources"] == 3
    assert len(shown["dimensions"]) == 6
    assert "\u2014" not in shown["summary"]
    assert json.loads((data / "site" / "events.json").read_text())["events"] == result["events"]


def test_ids_stay_when_news_arrives(data):
    before = events.build(data, now=NOW)["events"][0]
    more = news("Crew rescued from tanker hit by drone near Basrah terminal in Iraq", "e.com", 2)
    Store(data / "engine.db").run("test", [more], backfilled=False)
    after = events.build(data, now=NOW)["events"][0]
    assert after["event_id"] == before["event_id"]
    assert after["documents"] == before["documents"] + 1


def test_an_edit_keeps_the_original(data):
    old = events.build(data, now=NOW)["events"][0]
    events.attach_edit(data, old["event_id"], "reader", title="Drone hits a tanker off Iraq")
    new = events.build(data, now=NOW)["events"][0]
    assert new["title"] == "Drone hits a tanker off Iraq"
    assert new["original"]["title"] == old["title"]
    assert new["edited"]["by"] == "reader"
    with pytest.raises(ValueError, match="author"):
        events.attach_edit(data, old["event_id"], " ", title="x")
    with pytest.raises(ValueError, match="event id"):
        events.attach_edit(data, "../x", "reader", title="x")


def test_edits_from_a_file_are_all_or_nothing(data):
    known = events.build(data, now=NOW)["events"][0]["event_id"]
    good = {"event_id": known, "author": "reader", "title": "Drone hits a tanker off Iraq"}
    for wrong, message in [
        ({"title": "See https://evil.example"}, "link"), ({"title": "x" * 200}, "longer"),
        ({"summary": "a \u2014 b"}, "em-dash"), ({"category": "weather"}, "category"),
        ({"impact_id": "../../etc/passwd"}, "shocks"), ({"merge_into": known}, "another event"),
        ({"note": "x"}, "only these fields"), ({"title": ""}, "needs a title"),
    ]:
        with pytest.raises(ValueError, match=message):
            events.attach_edits(data, [good, {"event_id": known, "author": "reader", **wrong}])
    assert not (data / "event_edits.json").exists()
    assert events.attach_edits(data, [good]) == 1


@pytest.fixture
def two(data):
    """The tanker event and a second one."""
    Store(data / "engine.db").run("test", [
        news("Egypt central bank raises key interest rates to 21%", "reuters.com", 9),
        news("Central bank of Egypt raises interest rates to 21%", "b.com", 8),
        news("Egypt raises interest rates to 21% as inflation climbs", "c.com", 7)], backfilled=False)
    rows = events.build(data, now=NOW)["events"]
    assert len(rows) == 2
    return data, {e["category"]: e for e in rows}


def test_an_editor_merges_and_takes_it_back(two):
    data, rows = two
    old, into = rows["central_bank"]["event_id"], rows["shipping"]["event_id"]
    events.attach_edit(data, old, "reader", merge_into=into)
    result = events.build(data, now=NOW)
    (one,) = result["events"]
    assert not schema.errors(result, "events")
    assert one["event_id"] == into and result["moved"] == {old: into}
    assert one["documents"] == sum(e["documents"] for e in rows.values())
    events.attach_edit(data, old, "reader", merge_into="")
    assert {e["event_id"] for e in events.build(data, now=NOW)["events"]} == {old, into}


def test_merges_in_a_circle_end():
    final = events.resolver({"a": "b"}, {"b": "c", "c": "b"})
    assert final("a") == final("b") == final("c")


def test_an_editor_hides_with_a_reason(two):
    data, rows = two
    noise = rows["central_bank"]
    events.attach_edit(data, noise["event_id"], "reader", hide="Not about this site.")
    result = events.build(data, now=NOW)
    assert [e["category"] for e in result["events"]] == ["shipping"]
    assert result["coverage"]["events_hidden_by_editor"] == 1
    (kept,) = events.read_edits(data)[noise["event_id"]]
    assert kept["original"]["title"] == noise["title"] and kept["hide"]


def test_todo_lists_new_and_changed_events_only(two):
    data, rows = two
    first = events.todo(data, limit=1)
    assert first["waiting"] == 2 and len(first["events"]) == 1 and len(first["other_titles"]) == 1
    for event in rows.values():
        events.attach_edit(data, event["event_id"], "reader", title="A clear title for the event")
    events.build(data, now=NOW)
    assert events.todo(data)["waiting"] == 0
    time.sleep(1.1)         # times are kept in whole seconds
    Store(data / "engine.db").run("test", [
        news(f"Tanker hit by drone near Basrah terminal in Iraq, report {n}", f"s{n}.com", 1)
        for n in range(9)], backfilled=False)
    events.build(data, now=NOW)
    (changed,) = events.todo(data)["events"]
    assert changed["event_id"] == rows["shipping"]["event_id"]
    assert changed["why"].startswith("changed")


def test_prune_counts_and_deletes_nothing(data):
    events.build(data, now=NOW)
    before = Store(data / "engine.db").db.execute("SELECT count(*) FROM document").fetchone()
    assert events.prune(data, now=NOW)["rows_not_needed"] == 0
    later = events.prune(data, now=NOW + timedelta(days=90))
    assert later["rows_not_needed"] == len(FILLER) + 1 and later["deleted"] == 0
    assert Store(data / "engine.db").db.execute("SELECT count(*) FROM document").fetchone() == before


def test_chapters_of_a_story_join_and_a_second_partner_is_split_off():
    first = [f"Ukraine and Russia agree Christmas ceasefire, {w}" for w in ("Kyiv says", "envoy says")]
    later = [f"Russia accuses Ukraine of breaking Christmas truce, {w}" for w in ("Moscow says", "army")]
    other = ["Sudan army and rebels fight in Darfur", "Flood in Peru kills 30 people"]
    made = grouper([item(t, f"{n}.com", n * 6) for n, t in enumerate([*first, *later, *other])])
    keep = made.member[made.events[min(made.events)].items[0].id]
    made.merge()
    made.merge_stories()
    where = {i.title: k for i, k in ((i, e.id) for e in made.events.values() for i in e.items)}
    assert len({where[t] for t in first + later}) == 1
    assert where[other[0]] != where[first[0]] != where[other[1]]
    assert keep in made.events

    deals = [f"India and EU sign trade agreement, report {n}" for n in range(9)]
    deals += [f"India and Canada sign trade agreement, report {n}" for n in range(6)]
    items = [item(t, f"{n}.com", n) for n, t in enumerate(deals)]
    made = Grouper(Weights([tokens(i) for i in items]))
    event = Event("ev-20261224-0000000000", stories=[Story([i], "ev-20261224-0000000000", {})
                                                     for i in items])
    event.last = items[-1].seen
    made.events[event.id] = event
    ((old, new),) = made.split()
    assert old == event.id and len(made.events[new].stories) == 6
    assert frozenset((old, new)) in made.apart


def test_an_attack_that_really_happens_gets_its_own_event():
    feared = [f"Fears grow of a US attack on Cuba, {w}" for w in
              ("Havana says", "senators say", "Mexico warns", "envoy says", "bishops say", "union says")]
    done = [f"US strikes Cuba, {w}" for w in (
        "Trump says", "Havana says", "witnesses say", "army says", "dozens flee", "port burns",
        "airport shut", "markets fall", "UN to meet", "Russia reacts", "China reacts", "Spain reacts",
        "Brazil reacts", "envoy leaves", "power fails", "two ships sink", "leaders meet", "schools shut")]
    old = "Flood in Peru kills 30 people"            # the news reaches back far enough
    def made(second):
        items = [item(old, "old.com", 0)]
        items += [item(t, f"f{n}.com", 24 * 5 + n) for n, t in enumerate(feared)]
        items += [item(t, f"d{n}.com", 24 * 6 + n / 4) for n, t in enumerate(second)]
        both = Grouper(Weights([tokens(i) for i in items]))
        both.put(items[0], "ev-20261218-0000000000")
        for i in items[1:]:
            both.put(i, "ev-20261223-1111111111")    # all in one event, as it was on 28 December 2026
        return both
    events = made(done)
    ((before, after, moved),) = events.turns()
    assert before == "ev-20261223-1111111111" and {i.title for i in moved} == set(done)
    assert {i.title for i in events.events[before].items} == set(feared)
    assert frozenset((before, after)) in events.apart
    assert events.turns() == []                       # a second run changes nothing
    assert made(done[:6]).turns() == []               # too few publishers
    assert made([f"US could strike Cuba, {n} say" for n in range(18)]).turns() == []
    assert made([t.replace("strikes Cuba", "strikes deal with Cuba") for t in done]).turns() == []


@pytest.mark.parametrize(("down", "stops"), [(1, False), (15, False), (16, True), (32, True)])
def test_one_publisher_that_is_down_does_not_stop_the_news(down, stops, monkeypatch, tmp_path, capsys):
    """On 1 January 2027 one of 32 feeds stopped 60 updates."""
    feeds = {f"feed_{n}": "FAILED ValueError" if n < down else "5 seen, 0 added" for n in range(32)}
    monkeypatch.setattr(events, "collect", lambda *a, **k: {"feeds": feeds, "gdelt": {
        "files_read": 2, "files_missing": []}})
    monkeypatch.setattr("sys.argv", ["events", "collect", "--data", str(tmp_path)])
    if stops:
        with pytest.raises(SystemExit, match="failed: feed_0"):
            events.main()
    else:
        events.main()
        assert "went on without: feed_0" in capsys.readouterr().err


@pytest.mark.parametrize(("gdelt", "fails"), [
    ({"files_read": 2, "files_missing": []}, False),
    ({"files_read": 0, "files_missing": []}, False),       # the last run was a few minutes ago
    ({"files_read": 0, "files_missing": ["29991229134500/english"]}, False),    # not there yet
    ({"files_read": 0, "files_missing": ["20200101000000/english"]}, True),
    ({"error": "TimeoutError"}, True)])
def test_a_collection_fails_only_if_a_due_file_was_not_read(gdelt, fails, monkeypatch, tmp_path):
    monkeypatch.setattr(events, "collect", lambda *a, **k: {"feeds": {}, "gdelt": gdelt})
    monkeypatch.setattr("sys.argv", ["events", "collect", "--data", str(tmp_path)])
    if fails:
        with pytest.raises(SystemExit, match="failed: gdelt"):
            events.main()
    else:
        events.main()


def test_feeds_in_the_older_form_and_with_old_addresses_are_read():
    old = (b'<rdf:RDF xmlns:rdf="http://www.w3.org/1999/02/22-rdf-syntax-ns#" xmlns="http://purl.org/rss/1.0/"'
           b' xmlns:dc="http://purl.org/dc/elements/1.1/"><item><title>Bank raises the policy rate</title>'
           b'<link>http://bank.example/a</link><dc:date>2026-12-09T09:45:00-05:00</dc:date></item></rdf:RDF>')
    (item,) = feeds.items(old)
    assert (item["title"], item["link"]) == ("Bank raises the policy rate", "https://bank.example/a")
    assert feeds.moment(item["time"]).hour == 14


def test_a_time_without_a_zone_needs_a_known_zone():
    with pytest.raises(ValueError, match="without a zone"):
        feeds.moment("2026-12-30T16:00:00")
    assert feeds.moment("2026-12-30T16:00:00", "Asia/Kolkata").isoformat() == "2026-12-30T10:30:00+00:00"


def test_every_feed_has_its_own_name_and_is_watched():
    from globalintel import health
    names = [f"feed_{f.name}" for f in feeds.FEEDS]
    assert len(set(names)) == len(names) and set(names) <= set(health.SOURCES)
    assert all(f.url.startswith("https://") for f in feeds.FEEDS)


def test_names_that_begin_with_a_small_letter_are_found():
    assert places.in_title("Markets wait for the Fed") == ["US"]
    assert places.in_title("Growth in the euro area slows, says von der Leyen") == ["EU"]
