import json
from datetime import date

import httpx
import pytest

from globalintel.http import Client
from globalintel.sources import ofac, screening_list, white_house
from globalintel.store import Store


@pytest.fixture
def store(tmp_path):
    return Store(tmp_path / "t.db")


def client(pages):
    """A stand-in for the sources: pages maps a URL to its body; any other URL is a 404."""
    def handle(request):
        body = pages.get(str(request.url))
        return httpx.Response(404) if body is None else httpx.Response(200, content=body)
    return Client(spacing=0, transport=httpx.MockTransport(handle))


# Screening list

HEAD = "_id,source,name,start_date,federal_register_notice,source_list_url\n"
EL = "Entity List (EL) - Bureau of Industry and Security"
MBS = "Non-SDN Menu-Based Sanctions List (NS-MBS List) - Treasury Department"


def screening(store, *rows, **options):
    text = HEAD + "".join(f'{i},"{source}","{name}",2020-01-02,85 FR 1,https://x\n'
                          for i, source, name in rows)
    docs = screening_list.fetch(client({screening_list.URL: text.encode()}),
                                store.latest(screening_list.SOURCE), **options)
    return store.run("screening_list", docs, backfilled=False)


def history(store, key):
    return [(r["title"], json.loads(r["payload"]).get("removed", False)) for r in store.db.execute(
        "SELECT * FROM document WHERE source_key=? ORDER BY version", (key,))]


def test_a_daily_diff_records_changes_removals_and_returns_once(store):
    a, b = ("1", EL, "A"), ("2", EL, "B")
    assert screening(store, a, b) == (2, 2)
    assert screening(store, a, b) == (2, 0)
    assert screening(store, a, max_removed=0.5) == (2, 1)
    assert screening(store, a) == (1, 0)
    assert screening(store, ("1", EL, "A2"), b) == (2, 2)
    assert history(store, "EL:1") == [("A", False), ("A2", False)]
    assert history(store, "EL:2") == [("B", False), ("B", True), ("B", False)]
    assert {r["published_at"] for r in store.latest()} == {""}


def test_one_id_on_two_lists_is_two_entries(store):
    assert screening(store, ("1", EL, "A"), ("1", MBS, "A")) == (2, 2)


@pytest.mark.parametrize("body", [
    HEAD, HEAD + f'1,"{EL}","A",2020-', "<html>maintenance</html>",
    HEAD + f'1,"{EL}","A",2020-01-02,85 FR 1,https://x\n',
])
def test_a_broken_or_short_screening_file_removes_nothing(store, body):
    screening(store, *((str(i), EL, "A") for i in range(5)))
    with pytest.raises(RuntimeError):
        list(screening_list.fetch(client({screening_list.URL: body.encode()}), store.latest()))


# OFAC lists

SDN = ('36,"AEROCARIBBEAN AIRLINES",-0- ,"CUBA",-0- ,-0- ,-0- ,-0- ,-0- ,-0- ,-0- ,-0- \r\n'
       '40,"DOE, John","individual","SDGT] [IFSR",-0- ,-0- ,-0- ,-0- ,-0- ,-0- ,-0- ,"DOB 1951."'
       '\r\n\x1a\r\n')
SDN_URL = f"{ofac.SERVICE}/api/PublicationPreview/exports/SDN.CSV"


def test_sdn_rows_lose_the_empty_marks_and_programs_are_split():
    first, second = ofac.fetch_list(client({SDN_URL: SDN.encode()}), "ofac_sdn", [])
    assert first.payload == {
        "ent_num": "36", "name": "AEROCARIBBEAN AIRLINES", "programs": ["CUBA"]}
    assert second.payload["programs"] == ["SDGT", "IFSR"]
    assert (second.source_key, second.published_at) == ("40", "")


def test_a_cut_sdn_file_is_an_error():
    with pytest.raises(RuntimeError, match="unexpected line"):
        list(ofac.fetch_list(client({SDN_URL: SDN[:120].encode()}), "ofac_sdn", []))


# OFAC archive

def delta(day, *entities):
    return (f'<sanctionsData xmlns="{ofac.NS[1:-1]}"><publicationInfo><datePublished>{day}T00:00:00'
            "-04:00</datePublished></publicationInfo><entities>" + "".join(entities)
            + "</entities></sanctionsData>").encode()


NAMED = """<entity id="{}" action="{}"><generalInfo><entityType>Entity</entityType></generalInfo>
<sanctionsLists><sanctionsList datePublished="2020-01-02">SDN List</sanctionsList></sanctionsLists>
<sanctionsPrograms><sanctionsProgram>CUBA</sanctionsProgram></sanctionsPrograms>
<names><name><isPrimary>true</isPrimary><translations><translation>
<formattedFullName>ACME</formattedFullName></translation></translations></name></names></entity>"""
CHANGED = """<entity id="7"><sanctionsPrograms>
<sanctionsProgram action="add">IFSR</sanctionsProgram>
<sanctionsProgram action="remove">CUBA</sanctionsProgram>
<sanctionsProgram action="add">SDGT</sanctionsProgram>
<sanctionsProgram action="remove">SDGT</sanctionsProgram></sanctionsPrograms>
<features><feature><type>Website</type><value action="update" oldValue="a">b</value></feature>
</features></entity>"""
INDEX = f"{ofac.SERVICE}/changes/history/2023"
ARCHIVE = {
    INDEX: b'[{"publicationID":3,"datePublished":"2023-10-12T10:00:00"},'
           b'{"publicationID":1,"datePublished":"2023-09-29T17:03:04"}]',
    f"{ofac.SERVICE}/changes/1": delta("2022-09-22", NAMED.format(7, "add")),
    f"{ofac.SERVICE}/changes/3": delta(
        "2023-10-12", CHANGED, NAMED.format(8, "add"), NAMED.format(9, "remove")),
}


def test_the_archive_gives_dated_changes_by_program_and_marks_the_first_state():
    docs = list(ofac.fetch_changes(client(ARCHIVE), today=date(2023, 12, 31)))
    got = {d.source_key: (d.published_at, d.payload["action"], d.payload["programs_added"],
                          d.payload["programs_removed"]) for d in docs}
    assert got == {
        "1:7": ("2022-09-22", "baseline", [], []),
        "3:7": ("2023-10-12", "change", ["IFSR"], ["CUBA"]),
        "3:8": ("2023-10-12", "add", ["CUBA"], []),
        "3:9": ("2023-10-12", "remove", [], ["CUBA"]),
    }
    assert docs[0].title == "baseline: ACME"
    assert docs[1].payload["updates"] == [{"field": "value", "old": "a", "new": "b"}]


def test_a_daily_run_reads_only_new_archive_files():
    docs = ofac.fetch_changes(client(ARCHIVE), date(2023, 10, 1), date(2023, 12, 31))
    assert {d.payload["publication_id"] for d in docs} == {3}


def test_an_archive_without_its_first_file_is_an_error():
    with pytest.raises(RuntimeError, match="first file"):
        list(ofac.fetch_changes(client({INDEX: b"[]"}), today=date(2023, 12, 31)))


# OFAC text files

YEARLY = """Specially Designated Nationals and Blocked Persons since January 1,
2016:

01/07/16:

The following [SDGT] entries have been added to OFAC's SDN List:\x20

CHARARA, Ali (a.k.a. SHARARA, "Ali"), Beirut, Lebanon; Email a-
b@x.com; DOB 25 Sep 1968 (individual) [SDGT] (Linked To: HIZBALLAH (S.A.).).
SHARARA, Ali (a.k.a. CHARARA, Ali), Beirut,
Lebanon; Email a-b@x.com; DOB 25 Sep 1968 (individual) [SDGT] (Linked To: HIZBALLAH (S.A.).).
SPECTRUM TRADING CO., LTD., Verdun-to-Hamra Road, Beirut, Lebanon [SDGT].

The following [SDNT] [SDGT] entries have been changed:\x20

ACME INC., Colombia; Additional Sanctions Information -
Subject [SDNT]. -
to- ACME INC. (a.k.a. ACME TWO), Colombia [SDNT] [SDGT].

resulting in the following new [SDNT] [SDGT]
entries:

ACME TWO (a.k.a. ACME INC.), Colombia [SDNT] [SDGT].

02/01/16:

The following [CUBA] entries have been removed from OFAC's SDN
List:\x20

ALFONSO, Carlos, Panama (individual) [CUBA].
\x1a"""


def test_the_yearly_text_gives_one_change_for_each_entity_not_for_each_name():
    text = YEARLY.replace('SHARARA, "Ali"', "SHARARA, Ali").replace("\n", "\r\n")
    docs = list(ofac.text_changes(text, "https://x"))
    assert [(d.published_at, d.payload["action"], d.payload["names"], d.payload["programs_added"],
             d.payload["programs_removed"]) for d in docs] == [
        ("2016-01-07", "add", ["CHARARA, Ali", "SHARARA, Ali"], ["SDGT"], []),
        ("2016-01-07", "add", ["SPECTRUM TRADING CO., LTD."], ["SDGT"], []),
        ("2016-01-07", "change", ["ACME INC."], ["SDGT"], []),
        ("2016-02-01", "remove", ["ALFONSO, Carlos"], [], ["CUBA"]),
    ]
    assert "Email a-b@x.com" in docs[0].payload["text"]
    assert "Information - Subject" in docs[2].payload["text"]
    assert docs[2].payload["text_after"].startswith("ACME INC. (a.k.a. ACME TWO)")
    assert len({d.source_key for d in docs}) == 4


@pytest.mark.parametrize("old, new, message", [
    ("have been removed from", "were taken from", "not understood"),
    ("(individual) [CUBA].", "(individual)", "no end"),
    ("[SDNT]. -\nto- ACME", "[SDNT] ACME", "does not fit"),
])
def test_text_in_an_unknown_form_is_an_error(old, new, message):
    assert old in YEARLY
    with pytest.raises(RuntimeError, match=message):
        list(ofac.text_changes(YEARLY.replace(old, new), "https://x"))


def test_text_after_the_archive_starts_is_left_out():
    text = YEARLY.replace("/16:", "/22:").replace("02/01/22", "09/23/22")
    docs = ofac.fetch_text(client({ofac.TEXT_URL.format(date(2022, 1, 1)): text.encode()}),
                           start=date(2022, 1, 1))
    assert {d.published_at for d in docs} == {"2022-01-07"}


# White House

ITEM = """<item><title>Order {0}</title><link>https://w/{0}</link>
<pubDate>Tue, 21 Jan 2025 01:33:26 +0000</pubDate><category>Executive Orders</category>
<guid>https://w/?p={0}</guid><content:encoded><![CDATA[
<div class="alignfull wp-block-whitehouse-topper"><div><nav><ul><li>Menu<input id="s-{0}"></nav>
<h1>Head</h1></div></div><p>By the authority<br>vested &amp; given:</p><p>Section 1.</p>
<p>The post <a href="u">Order {0}</a> appeared first on <a href="u">The White House</a>.</p>
]]></content:encoded></item>"""


def feed(*numbers):
    return ('<rss xmlns:content="http://purl.org/rss/1.0/modules/content/"><channel>'
            + "".join(ITEM.format(n) for n in numbers) + "</channel></rss>").encode()


def test_all_feed_pages_are_read_and_a_post_that_moved_is_not_repeated():
    pages = {white_house.URL: feed(3, 2), white_house.URL + "?paged=2": feed(2, 1)}
    docs = list(white_house.fetch(client(pages)))
    assert [d.title for d in docs] == ["Order 3", "Order 2", "Order 1"]
    assert docs[0].published_at == "2025-01-21T01:33:26+00:00"
    assert docs[0].payload["categories"] == ["Executive Orders"]
    assert docs[0].payload["text"] == "By the authority\nvested & given:\nSection 1."
    assert len(list(white_house.fetch(client(pages), pages=1))) == 2


def test_a_missing_or_empty_feed_is_an_error():
    with pytest.raises(httpx.HTTPStatusError):
        list(white_house.fetch(client({})))
    with pytest.raises(RuntimeError, match="no items"):
        list(white_house.fetch(client({white_house.URL: feed()})))


@pytest.mark.parametrize("encoding", ["utf-8", "utf-16"])
def test_xml_with_a_doctype_is_refused(encoding):
    text = '<!DOCTYPE r [<!ENTITY x SYSTEM "file:///etc/passwd">]><r>&x;</r>'
    with pytest.raises(ValueError, match="DOCTYPE"):
        white_house.parse_xml(text.encode(encoding))


@pytest.mark.parametrize("entry, names", [
    ("KUM SONG 3 Democratic People's Republic of Korea flag; IMO 8 (vessel) [X].", ["KUM SONG 3"]),
    ("CALYPSO GAS (V2YC2) LPG Tanker Panama flag; IMO 8 (vessel) [X].", ["CALYPSO GAS"]),
    ('LINDA (f.k.a. "LADY D") Crude Oil Tanker; IMO 8 (vessel) [X].', ["LADY D", "LINDA"]),
    ("COLONY TRADING, S.A., Panama [X].", ["COLONY TRADING, S.A."]),
    ("SOPHYCHEM LIMITED, 21F, Hong Kong [X].", ["SOPHYCHEM LIMITED"]),
    ("DOE, JR., John, Rome, Italy (individual) [X].", ["DOE, JR., John"]),
    ("SUN PROPERTIES LLC, DE, United States [X].", ["SUN PROPERTIES LLC"]),
    ("ACME (a.k.a. ACME (UK) LTD.; f.k.a. B, C), Panama [X].", ["ACME", "ACME (UK) LTD.", "B, C"]),
])
def test_names_are_taken_apart_from_what_follows(entry, names):
    assert ofac.split_names(entry)[0] == names
