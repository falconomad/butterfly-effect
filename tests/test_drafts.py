import json
import sqlite3
from datetime import date
from itertools import pairwise

import httpx
import numpy as np
import pandas as pd
import pytest

from globalintel import drafts
from globalintel import drafts_extract as extract
from globalintel.http import Client
from globalintel.impact import Company, Tables

TODAY = date(2026, 12, 26)
URL = "https://www.whitehouse.gov/presidential-actions/2026/12/coal/"
ORDER = """Adjusting Imports of Coal
1. The Secretary found that imports rose by 40 percent and that a tariff of 60 percent was advised.
NOW, THEREFORE, I, the President, including section 232, do hereby proclaim as follows:
(1) Effective with respect to goods entered for consumption on or after 12:01 a.m. eastern time on January 11, 2027, all imports of articles provided for in subheading 2701.11.00 shall be subject to an additional ad valorem rate of duty of 100 percent, except for articles from the United Kingdom.
(2) Articles provided for in subheading 2701.11.00 that are products of the United Kingdom shall be subject to an additional ad valorem rate of duty of 10 percent.
"""


def built(text):
    return extract.channels(extract.read(text, URL, []))


def order(words):
    return f"NOW, THEREFORE, I do hereby proclaim as follows:\n(1) {words}\n"


def test_rates_countries_codes_and_passages():
    made, evidence, checks = built(ORDER)
    assert [(c["rate"], c["countries"], c["hs"]) for c in made] == [
        (1.0, ["*"], ["270111"]), (0.1, ["GB"], ["270111"])]
    assert made[0]["exclude_countries"] == ["GB"]
    assert "100 percent" in evidence[0]["quote"] and evidence[0]["effective"] == "2027-01-11"
    assert checks == []


def test_figures_in_the_reasoning_are_not_rates():
    rates = {r.rate for r in extract.read(ORDER, URL, []).rates}
    assert rates == {1.0, 0.1}


def test_countries_that_are_only_described_give_no_channel():
    made, _, checks = built(order(
        "A tariff of 25 percent shall be imposed on all goods imported from any country that "
        "imports Venezuelan oil, as determined by the Secretary."))
    assert made == []
    assert any("does not name" in c for c in checks)


def test_the_rate_that_is_replaced_is_not_the_new_rate():
    made, _, checks = built(order(
        "Automotive parts that would otherwise be subject to a 25 percent tariff shall instead be "
        "subject to a total tariff of 10 percent, provided that they are products of the United "
        "Kingdom."))
    assert made == []  # no codes, so no channel, and never "all goods"
    assert any("0.1" in c for c in checks) and not any("0.25" in c for c in checks)


def test_some_goods_of_a_country_are_not_all_goods():
    made, _, checks = built(order(
        "All articles that are products of Canada shall be subject to an additional 25 percent ad "
        "valorem rate of duty.\n(2) With respect to energy, such articles that are products of "
        "Canada shall be subject to an additional 10 percent ad valorem rate of duty."))
    assert [(c["rate"], c["hs"]) for c in made] == [(0.25, ["*"])]
    assert any("0.1" in c for c in checks)


def test_refined_oil_is_one_group():
    assert extract.hs_of(["2710.19.06", "2710.12.15", "2701.11.00"]) == ["270111", "2710"]


# ------------------------------------------------------------------ find


def store(path, posts=(), notices=()):
    link = sqlite3.connect(path)
    link.execute("CREATE TABLE document (source, source_key, version, url, title, published_at,"
                 " received_at, payload)")
    for key, title, day, text in posts:
        link.execute("INSERT INTO document VALUES ('white_house',?,1,?,?,?,?,?)",
                     (f"https://www.whitehouse.gov/?p={key}", URL, title, day, day,
                      json.dumps({"text": text})))
    for number, title, day, more in notices:
        record = {"document_number": number, "type": "Notice", "title": title, "abstract": "",
                  "action": "Notice", "agencies": [{"slug": "trade-representative-office-of-united-states"}], "effective_on": None, "dates": "",
                  "raw_text_url": "https://www.federalregister.gov/raw/1.txt", **more}
        link.execute("INSERT INTO document VALUES ('federal_register',?,1,?,?,?,?,?)",
                     (number, "https://www.federalregister.gov/d/1", title, day, day,
                      json.dumps(record)))
    link.commit()
    link.close()
    return path


def reader(folder, answer):
    calls = []

    def handler(request):
        calls.append(str(request.url))
        return answer(request)

    client = Client(spacing=0, transport=httpx.MockTransport(handler))
    return drafts.Reader(folder, client), calls


def page(_):
    return httpx.Response(200, text="<p>no annex</p>")


def test_find_writes_a_draft_and_keeps_a_persons_edit(tmp_path):
    db = store(tmp_path / "e.db", posts=[
        ("1", "ADJUSTING IMPORTS OF COAL INTO THE UNITED STATES", "2026-12-21", ORDER),
        ("2", "National Honey Month, 2026", "2026-12-21", "We honour bees.")])
    read, _ = reader(tmp_path / "text", page)
    result = drafts.find(db, tmp_path, "2026-12-01", read, TODAY)
    assert [d["document"] for d in result["documents"]] == ["wh-1"]
    path = tmp_path / "drafts" / f"{result['documents'][0]['draft']}.json"
    draft = json.loads(path.read_text())
    assert draft["draft"] is True and draft["authority"] == "Section 232"
    assert draft["title"] == "Adjusting Imports of Coal into the United States"
    assert draft["status"] == "signed, not in force yet" and draft["effective"] == "2027-01-11"
    draft["title"] = "Changed by a person"
    path.write_text(json.dumps(draft))
    assert drafts.find(db, tmp_path, "2026-12-01", read, TODAY)["kept"] == 1
    assert json.loads(path.read_text())["title"] == "Changed by a person"


@pytest.mark.parametrize("answer", [
    lambda _: httpx.Response(429), lambda _: httpx.Response(403),
    lambda r: httpx.Response(302, headers={"location": "https://check.example.org/"})
    if "federalregister" in r.url.host else httpx.Response(200, text="Are you a person?")])
def test_a_site_that_says_no_is_not_asked_again_and_no_number_is_made(tmp_path, answer):
    title = "Notice of Action in Section 301 Investigation: {}'s Acts, Policies, and Practices"
    db = store(tmp_path / "e.db", notices=[
        ("2026-1", title.format("Brazil"), "2026-12-01", {}),
        ("2026-2", title.format("Nicaragua"), "2026-12-02", {})])
    read, calls = reader(tmp_path / "text", answer)
    result = drafts.find(db, tmp_path, "2026-12-01", read, TODAY)
    assert len([c for c in calls if "federalregister" in c]) == 1
    names = [d["draft"] for d in result["documents"]]
    assert len(names) == 2 and all(names)
    for name in names:
        draft = json.loads((tmp_path / "drafts" / f"{name}.json").read_text())
        assert draft["channels"] == []
        assert "Only the title and the abstract were read." in draft["needs_check"]


def test_a_late_print_joins_the_older_post(tmp_path):
    title = "Adjusting Imports of Coal Into the United States"
    db = store(tmp_path / "e.db", posts=[("1", title, "2026-12-21", ORDER)], notices=[
        ("2026-9", title, "2026-12-24", {"type": "Presidential Document",
                                         "signing_date": "2026-12-21"})])
    assert [d["id"] for d in drafts.documents(db, "2026-12-01")] == ["wh-1"]
    assert drafts.documents(db, "2026-12-23") == []  # the post was handled before


def test_other_sites_are_refused(tmp_path):
    read, calls = reader(tmp_path, page)
    with pytest.raises(drafts.Blocked):
        read.get("https://www.sec.gov/x")
    assert calls == []


def test_federal_register_text_is_read(tmp_path):
    body = ("<pre>[[Page 1]]\n\n    The Trade Representative determines that all products of\n"
            "Nicaragua shall be subject to an additional ad valorem rate of duty of 15\n"
            "percent on or after January 1, 2027.\n</pre>")
    title = "Notice of Action: Nicaragua's Acts, Policies, and Practices"
    db = store(tmp_path / "e.db", notices=[("2026-1", title, "2026-12-01", {})])
    read, _ = reader(tmp_path / "text", lambda _: httpx.Response(200, text=body))
    name = drafts.find(db, tmp_path, "2026-12-01", read, TODAY)["documents"][0]["draft"]
    draft = json.loads((tmp_path / "drafts" / f"{name}.json").read_text())
    assert [(c["countries"], c["rate"]) for c in draft["channels"]] == [(["NI"], 0.15)]


# ------------------------------------------------------------------ the gate


def engine(imports=20.0, used=40.0):
    trade = pd.DataFrame(
        [("270111", "CN", "212100", imports, 0.0), ("270111", "GB", "212100", imports, 0.0)],
        columns=["hs6", "country", "commodity", "imports", "exports"])
    tables = Tables(
        c=["212100", "331000"], j=["212100", "331000"],
        use=np.array([[0.0, 200.0], [0.0, 0.0]]), imported=np.array([[0.0, used], [0.0, 0.0]]),
        make=np.array([[400.0, 0.0], [0.0, 1000.0]]), output=np.array([400.0, 1000.0]),
        consumer=np.zeros(2), consumer_imported=np.zeros(2),
        imports_total=np.array([2 * imports, 1.0]), exports_total=np.zeros(2), trade=trade)
    firm = Company("MILL", "Mill", segments=[("producer", "331000", 1.0)], revenue=1e9, cost=6e8,
                   income=1e8, us_share=1.0, country_sales={})
    return {"tables": tables, "companies": [firm]}


@pytest.fixture
def coal(tmp_path):
    db = store(tmp_path / "e.db", posts=[("1", "Adjusting Imports of Coal", "2026-12-21", ORDER)])
    read, _ = reader(tmp_path / "drafts" / "text", page)
    drafts.find(db, tmp_path, "2026-12-01", read, TODAY)
    path = next((tmp_path / "drafts").glob("2026*.json"))
    return path, json.loads(path.read_text())


def judged(tmp_path, event, others=(), **kw):
    texts = {"wh-1": json.loads((tmp_path / "drafts/text/wh-1.json").read_text())}
    return drafts.judge(event, texts, list(others), engine(**kw))


def test_a_clean_draft_passes(tmp_path, coal):
    result = judged(tmp_path, coal[1])
    assert result["reasons"] == [] and result["status"] == "passed"
    assert result["facts"]["duty_usd"] == pytest.approx(22e6)


@pytest.mark.parametrize("change, words", [
    (lambda e: e["channels"][0].update(rate=0.9), "does not contain 90%"),
    (lambda e: e["channels"][0].update(rate=2.5), "outside 0 to 200%"),
    (lambda e: e["channels"][0].update(countries=["QQ"]), "unknown countries QQ"),
    (lambda e: e["channels"][0].update(hs=["999999"]), "not in the 2024 trade data"),
    (lambda e: e["evidence"][0].update(quote="a duty of 100 percent, he said"), "was not found"),
    (lambda e: e.update(compared_with=None), "compared with"),
    (lambda e: e.update(first_public="2026-02-01"), "more than 60 days old"),
    (lambda e: e["needs_check"].append("Look at this."), "Look at this."),
    (lambda e: e.update(channels=[]), "nothing to calculate"),
])
def test_each_fault_stops_it(tmp_path, coal, change, words):
    event = coal[1]
    change(event)
    result = judged(tmp_path, event)
    assert result["status"] == "needs review"
    assert any(words in r for r in result["reasons"]), result["reasons"]


def test_duty_out_of_range_and_large_loss(tmp_path, coal):
    assert any("plausible range" in r for r in judged(
        tmp_path, coal[1], imports=0.1)["reasons"])
    result = judged(tmp_path, coal[1], used=150.0)
    assert any(r.startswith("MILL would lose") for r in result["reasons"])
    coal[1]["explained"] = {"MILL": "It burns only this coal."}
    assert not any(r.startswith("MILL") for r in judged(
        tmp_path, coal[1], used=150.0)["reasons"])


def test_duplicates(tmp_path, coal):
    event = coal[1]
    twin = {**event, "id": "by-hand", "sources": [{"url": URL, "what it shows": "The order."}]}
    assert any("already used" in r for r in judged(
        tmp_path, event, [twin])["reasons"])
    twin["sources"] = [{"url": "https://example.org/", "what it shows": "A copy."}]
    assert any("same law" in r for r in judged(
        tmp_path, event, [twin])["reasons"])
    twin["authority"] = "Section 301"
    assert judged(tmp_path, event, [twin])["status"] == "passed"


def test_check_accept_reject_and_the_log(tmp_path, coal):
    path, event = coal
    shocks = tmp_path / "shocks"
    shocks.mkdir()
    name, live = event["id"], tmp_path / "drafts" / "published" / path.name
    with pytest.raises(SystemExit):  # not checked yet
        drafts.review(tmp_path, name, "accept", "A. Reader", "Read it.")
    assert drafts.check(tmp_path, shocks, engine())[0]["status"] == "passed"
    shown = json.loads(live.read_text())
    assert shown["label"] == drafts.LABEL and "draft" not in shown and "review" not in shown
    drafts.review(tmp_path, name, "accept", "A. Reader", "Read it.")
    shown = json.loads(live.read_text())
    assert "label" not in shown and shown["review"]["by"] == "A. Reader"
    drafts.review(tmp_path, name, "reject", "B. Reader", "Wrong list.")
    assert not live.exists()
    drafts.check(tmp_path, shocks, engine())
    assert not live.exists()  # a decision stands
    lines = drafts.entries(tmp_path / "drafts")
    assert [x["action"] for x in lines][-2:] == ["accept", "reject"]
    for before, after in pairwise(lines):
        assert after["previous"] == drafts.sha(before)
    with pytest.raises(SystemExit):
        drafts.review(tmp_path, name, "accept", "", "")
    with pytest.raises(SystemExit):
        drafts.review(tmp_path, "../x", "accept", "A", "B")
