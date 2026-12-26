import json
import re
import sqlite3
from datetime import UTC, date, datetime

import pytest

from globalintel import page, timeline
from globalintel.store import Document, Store

NOW = datetime(2026, 11, 20, 12, 0, tzinfo=UTC)
TRADE_REP = "trade-representative-office-of-united-states"
BIS = "industry-and-security-bureau"


@pytest.fixture
def store(tmp_path):
    return Store(tmp_path / "t.db")


def register(store, number, title, day="2026-11-01", kind="Notice", agency=TRADE_REP, **fields):
    row = {
        "document_number": number, "title": title, "type": kind, "abstract": None, "action": None,
        "publication_date": day, "effective_on": None, "signing_date": None, "docket_ids": [],
        "agencies": [{"slug": agency}] if kind != "Presidential Document" else [],
        "html_url": f"https://www.federalregister.gov/d/{number}", **fields,
    }
    store.add(Document("federal_register", number, row["html_url"], title, day, row),
              backfilled=True, received_at="2026-11-19T10:00:00+00:00")


def order(store, number, title, signed, **fields):
    register(store, number, title, kind="Presidential Document", signing_date=signed, **fields)


def post(store, key, title, at, text=""):
    row = {"title": title, "text": text}
    store.add(Document("white_house", f"https://www.whitehouse.gov/?p={key}",
                       f"https://www.whitehouse.gov/{key}", title, at, row), backfilled=True,
              received_at="2026-11-19T10:00:00+00:00")


def change(store, key, day, action, added=(), removed=()):
    row = {"action": action, "programs_added": list(added), "programs_removed": list(removed)}
    store.add(Document("ofac_change", key, "https://sanctionslistservice.ofac.treas.gov/changes/1",
                       f"{action}: NAME {key}", day, row), backfilled=True)


def events(store):
    return {event.id: event for event in timeline.build(store, NOW.date())}


def test_same_docket_is_one_event_and_other_dockets_are_not(store):
    title = "Initiation of Section 301 Investigation: {}'s Acts, Policies, and Practices on Fish"
    register(store, "1", title.format("Norway"), docket_ids=["Docket No. USTR-2026-0001"])
    register(store, "2", "Section 301 Hearing", docket_ids=["Docket Nos. USTR-2026-0001"])
    register(store, "3", title.format("Chile"), docket_ids=["Docket No. USTR-2026-0002"])
    found = events(store)
    assert sorted(len(e.steps) for e in found.values()) == [1, 2]
    assert found["1"].reasons == ["same docket USTR-2026-0001"]


def test_entity_list_rules_with_the_same_title_stay_apart(store):
    for number in ("1", "2"):
        register(store, number, "Additions to the Entity List of Certain Persons", kind="Rule",
                 agency=BIS, action="Final rule.", docket_ids=[f"Docket No. 26110{number}-0001"])
    assert len(events(store)) == 2


def test_bis_docket_with_placeholder_is_kept_whole():
    assert timeline.dockets({"docket_ids": ["Docket No. 180718671-8671-01"]}) == ["180718671"]
    assert timeline.dockets({"docket_ids": ["151208999-5999-01"]}) == ["151208999-5999-01"]
    assert timeline.dockets({"docket_ids": ["Docket No. 240911-0236", "WT/DS1"]}) == ["240911-0236"]


@pytest.mark.parametrize(("fields", "stage"), [
    ({"kind": "Proposed Rule", "action": "Proposed rule."}, timeline.PROPOSED),
    ({"kind": "Rule", "action": "Final rule.", "effective_on": "2026-11-05"}, timeline.IN_FORCE),
    ({"kind": "Rule", "action": "Final rule.", "effective_on": "2027-01-05"}, timeline.SIGNED),
    ({"kind": "Rule", "action": "Final rule; stay."}, timeline.PAUSED),
    ({"kind": "Rule", "action": "Notification of inquiry."}, timeline.NOT_STATED),
])
def test_stage_comes_from_a_field(store, fields, stage):
    register(store, "1", "Controls on Certain Widgets", agency=BIS, **fields)
    assert events(store)["1"].latest.stage == stage


@pytest.mark.parametrize(("title", "abstract", "stage"), [
    ("Notice of Action in the Section 301 Investigation of X", "", timeline.SIGNED),
    ("Notice of Modification of Section 301 Action: X", "", timeline.CHANGED),
    ("Notice of Modification of Section 301 Action: X", "USTR is suspending for one year it.",
     timeline.PAUSED),
    ("Request for Comments on Suspending Section 301 Action", "", timeline.PROPOSED),
    ("Termination of Section 301 Investigation of X", "", timeline.ENDED),
    ("Initiation of Section 301 Investigation of X", "", timeline.NOT_STATED),
])
def test_stage_comes_from_fixed_wording(store, title, abstract, stage):
    register(store, "1", title, abstract=abstract)
    assert events(store)["1"].latest.stage == stage


def test_white_house_post_and_print_are_one_step_with_the_earlier_time(store):
    order(store, "1", "Adjusting Imports of Copper Into the United States", "2026-10-28")
    post(store, "7", "ADJUSTING IMPORTS OF COPPER INTO THE UNITED STATES",
         "2026-10-29T01:00:00+00:00")
    post(store, "8", "Adjusting Imports of Copper into the United States",
         "2026-03-01T01:00:00+00:00")
    steps = events(store)["232-metals"].steps
    assert [step.id for step in steps] == ["wh-8", "1"]
    assert steps[1].public_at == "2026-10-29T01:00:00+00:00"
    assert [label for label, _ in steps[1].links] == ["White House", "Federal Register"]


def test_an_ending_order_is_shown_with_each_order_it_ends(store):
    order(store, "1", "Imposing Tariffs on Countries Importing Oil", "2026-01-05",
          day="2026-01-08", executive_order_number="14245")
    order(store, "2", "Imposing Tariffs on Countries Importing Tea", "2026-01-05",
          day="2026-01-08", executive_order_number="14246")
    post(store, "9", "Ending Certain Tariff Actions", "2026-02-20T20:00:00+00:00",
         "In Executive Order 14246 I acted.\nThe duties in Executive Order 14245, as amended, "
         "shall no longer be in effect.")
    found = events(store)
    assert found["1"].trail == [timeline.SIGNED, timeline.ENDED]
    assert found["2"].trail == [timeline.SIGNED]


def test_exclusions_are_procedural_and_folded(store):
    subject = "China's Acts, Policies, and Practices Related to Technology Transfer, " \
              "Intellectual Property, and Innovation"
    register(store, "1", f"Notice of Modification of Section 301 Action: {subject}")
    register(store, "2", f"Notice of Product Exclusions: {subject}", day="2026-11-02")
    event = events(store)["301-china-tech"]
    assert [step.procedural for step in event.steps] == [None, "tariff exclusions"]
    assert "Procedural: tariff exclusions (1)" in page.render(store, NOW)


def test_sanctions_are_grouped_by_day_and_program_without_baseline_or_label_changes(store):
    change(store, "a", "2026-11-03", "add", added=["SDGT"])
    change(store, "b", "2026-11-03", "remove", removed=["SDGT"])
    change(store, "c", "2026-11-03", "add", added=["CYBER2"])
    change(store, "d", "2026-11-03", "change")
    change(store, "e", "2022-09-22", "baseline", added=["SDGT"])
    found = events(store)
    assert {e.title for e in found.values()} == {
        "OFAC sanctions list, program SDGT: 1 added, 1 removed",
        "OFAC sanctions list, program CYBER2: 1 added"}


def test_times_are_in_both_zones_and_a_bare_date_gets_no_time():
    assert page.when("2026-11-04T23:30:00+00:00") == \
        "5 Nov 2026, 00:30 Berlin / 4 Nov 2026, 18:30 New York"
    assert page.when("2026-07-01T12:45:00+00:00") == "1 Jul 2026, 14:45 Berlin / 08:45 New York"
    assert page.when("2026-11-04") == "4 Nov 2026 (no time stated)"


def test_received_time_is_that_of_the_first_version(store):
    register(store, "1", "Section 301 Action on X")
    row = store.latest()[0]
    store.add(Document("federal_register", "1", row["url"], row["title"], row["published_at"],
                       {**json.loads(row["payload"]), "dates": "new"}),
              backfilled=False, received_at="2026-11-20T10:00:00+00:00")
    step = events(store)["1"].latest
    assert (step.received_at, step.backfilled, step.versions) == (
        "2026-11-19T10:00:00+00:00", True, 2)


def test_untrusted_text_is_escaped_and_only_https_government_links_are_made(store):
    register(store, "1", "Section 301 <script>alert(1)</script> & \"X\"",
             action="<img src=x onerror=alert(1)>", html_url="javascript:alert(1)")
    html = page.render(store, NOW)
    assert "<script>alert" not in html and "<img" not in html and "javascript:" not in html
    assert "&lt;script&gt;alert(1)" in html
    for url in ("http://www.bis.gov/a", "https://www.bis.gov.evil.com/", "https://evil.com/.gov"):
        assert "href" not in page.link("x", url)
    assert 'href="https://www.bis.gov/a?b=1&amp;c=&quot;"' in page.link(
        "x", 'https://www.bis.gov/a?b=1&c="')


def test_page_loads_nothing_and_shows_evidence(store):
    register(store, "1", "Section 301 Action on X")
    html = page.render(store, NOW)
    assert not re.search(r"\bsrc=|<link|@import|url\(|fetch\(", html)
    assert page.EVIDENCE in html and "default-src 'none'" in html


def test_quiet_day_says_so_and_shows_missing_sources(store):
    register(store, "1", "Section 301 Action on X", day="2026-11-01")
    html = page.render(store, NOW)
    assert page.QUIET in html
    assert "10 of 10 sources are not in order" in html
    register(store, "2", "Section 301 Action on Y", day="2026-11-20")
    assert page.QUIET not in page.render(store, NOW)


def test_empty_store_still_makes_a_page(store):
    assert page.QUIET in page.render(store, NOW)


def test_health_shows_failure_without_addresses(store):
    def broken():
        raise ValueError("404 for https://host/file?X-Amz-Signature=secret <b>")
        yield

    with pytest.raises(ValueError, match="404"):
        store.run("fr_bis", broken(), backfilled=False)
    html, bad = page.health(store, NOW)
    assert "Last run failed" in html and "secret" not in html and "&lt;b&gt;" in html
    assert any("BIS" in line for line in bad)


def test_the_database_is_opened_read_only(store, tmp_path):
    register(store, "1", "Section 301 Action on X")
    size = page.write_page(tmp_path / "t.db", tmp_path / "out" / "index.html", NOW)
    assert (tmp_path / "out" / "index.html").stat().st_size == size
    reader = page.open_readonly(tmp_path / "t.db")
    with pytest.raises(sqlite3.OperationalError, match="readonly"):
        reader.db.execute("INSERT INTO job_run (job, started_at) VALUES ('x', 'y')")


def _light(colour):
    parts = [int(colour[i:i + 2], 16) / 255 for i in (1, 3, 5)]
    parts = [c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4 for c in parts]
    return sum(c * w for c, w in zip(parts, (0.2126, 0.7152, 0.0722), strict=True))


def test_colours_meet_wcag_aa():
    for theme in re.findall(r":root\{(.*?)\}", page.CSS, re.DOTALL):
        colours = dict(re.findall(r"--(\w+):(#\w{6})", theme))
        for name, least in (("ink", 4.5), ("soft", 4.5), ("link", 4.5), ("warn", 4.5),
                            ("line", 3)):
            for ground in ("bg", "card"):
                high, low = sorted((_light(colours[name]), _light(colours[ground])), reverse=True)
                assert (high + 0.05) / (low + 0.05) >= least, (name, ground)


def test_effective_date_is_read_only_from_fixed_words():
    def read(text):
        return timeline.effective_date({"effective_on": None, "dates": text})

    assert read("This rule is effective December 18, 2026.") == date(2026, 12, 18).isoformat()
    assert read("Comments are due by May 1, 2026.") is None


def test_safeguards_on_different_goods_stay_apart(store):
    title = "Request for Comments About Action Following a Determination of Import Injury: {}"
    register(store, "1", title.format("Quartz Surface Products"))
    register(store, "2", title.format("Fine Denier Polyester Staple Fiber"))
    assert set(events(store)) == {"201-quartz", "201-fiber"}
