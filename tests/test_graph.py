import csv
import json

import pytest

from globalintel import graph, graph_facts, graph_links


def link(a, b, kind, **more):
    return {"from": a, "to": b, "kind": kind, "link": "confirmed_direct", "confidence": "high",
            "as_of": "2025-12-31", "share": None, "quote": "x",
            "sources": [{"official": True, "url": "https://example.org"}]} | more


LINKS = [link("NVDA", "TSMC", "contract_manufacturer"), link("DELL", "NVDA", "supplier"),
         link("KLAC", "TSMC", "customer", share=0.2), link("ORCL", "DELL", "supplier"),
         link("LMT", "US government", "customer", share=0.73, quote="Department of Defense"),
         link("HUM", "US government", "customer", share=0.84, quote="Medicare"),
         link("HWM", "LMT", "customer"), link("GM", "commodity:copper", "uses_commodity"),
         link("FCX", "commodity:copper", "makes_commodity")]


def test_walk_two_steps_and_evidence_class():
    rows = {r["company"]: r for r in graph.Graph(LINKS).walk(graph.stated("TSMC"))}
    assert (rows["NVDA"]["steps"], rows["NVDA"]["link"]) == (1, "confirmed_direct")
    assert (rows["DELL"]["link"], rows["DELL"]["evidence_class"]) == ("inferred", "inference")
    assert "ORCL" not in rows  # three steps away
    assert "KLAC" not in rows  # it sells to TSMC, so its orders are at risk, not its supply
    orders = graph.Graph(LINKS).walk(graph.stated("TSMC"), "sells", steps=1)
    assert [(r["company"], r["share"]) for r in orders] == [("KLAC", 0.2)]


def test_questions():
    g = graph.Graph(LINKS)
    defence = graph.resolve(g, "US defence spending")
    assert [r["company"] for r in defence["sells_to_government"]] == ["LMT", "HWM"]
    assert [r["company"] for r in defence["other_government_sales"]] == ["HUM"]
    copper = graph.resolve(g, "copper")
    assert [r["company"] for r in copper["uses_it"]] == ["GM"] and copper["makes_it"] == ["FCX"]
    assert "NVDA" in graph.resolve(g, "supplier outage NVDA")["question"]
    assert graph.resolve(g, "Taiwan semiconductors")["supply_at_risk"][0]["company"] == "NVDA"
    with pytest.raises(SystemExit):
        graph.resolve(g, "zzz")


def test_history_is_only_added_to(tmp_path):
    path = tmp_path / "h.jsonl"
    first = graph.add_history(path, LINKS[:2], "t1")
    before = path.read_text()
    assert graph.add_history(path, LINKS[:2], "t2") == first and path.read_text() == before
    changed = [LINKS[0] | {"confidence": "low"}]
    assert graph.add_history(path, changed, "t3")[graph.key(LINKS[0])] == "t1"
    assert path.read_text().startswith(before)
    rows = [json.loads(line) for line in path.read_text().splitlines()]
    assert [r["change"] for r in rows] == ["new", "new", "changed", "gone"]
    graph.add_history(path, LINKS[:2], "t4")
    assert [json.loads(x)["change"] for x in path.read_text().splitlines()][4:] == ["changed", "back"]


def test_window_and_share_keep_exact_words():
    text = "word " * 200 + "TSMC makes our chips " + "word " * 200
    cut = graph_links.window(text, text.index("TSMC"))
    assert "TSMC makes our chips" in cut and cut in text and len(cut) <= graph_links.LONGEST
    assert graph_links.told_share("Walmart accounted for 11%, 12% of our net sales") == "0.11"
    assert graph_links.told_share("X accounted for 21% of our Triple-net segment revenues") == ""
    assert graph_links.told_share("each more than 10% of net sales") == ""


def test_a_quote_must_be_in_the_filing(tmp_path):
    import gzip
    (tmp_path / "a.txt.gz").write_bytes(gzip.compress(b"We buy copper.\nTable | 3"))
    texts = graph_links.Texts(tmp_path, {"T": {"acc": "a"}})
    assert texts.holds("T", "We buy copper. … Table | 3")
    assert not texts.holds("T", "We buy silver.")


def test_verdict_formats():
    row = {"text": "plants in China and Mexico run by Flex", "labels": '["CN", "MX"]'}
    out = graph_links.plant_links(row, "i? MX")
    assert [(x["to"], x["link"], x["confidence"]) for x in out] == [
        ("country:MX", "confirmed_indirect", "medium")]
    row = {"text": "sold to McLane and Google", "labels": '[["GOOGL", 19]]'}
    out = graph_links.partner_links(row, "customer? McLane GOOGL=Google ACME")
    assert [(x["to"], x["at"] >= 0) for x in out] == [
        ("BRK.B", True), ("GOOGL", True), ("ACME", False)]


def test_floating_rate_sentence():
    good = "At year end we had $320 million of variable rate debt outstanding."
    assert graph_facts.floating(["Other text.", good]) == good
    assert graph_facts.floating(["In 2023 we repaid $50 million of floating rate notes."]) == ""


def test_stored_links_are_complete():
    with (graph.EVIDENCE / "links.csv").open(encoding="utf-8", newline="") as file:
        rows = list(csv.DictReader(file))
    assert len(rows) > 2000
    assert len({(r["from"], r["to"], r["kind"]) for r in rows}) == len(rows)
    for r in rows:
        assert r["quote"] and r["source_url"].startswith("https://") and r["as_of"]
        assert r["link"] in graph.MEANING and r["confidence"] in graph.RANK
        assert "www.sec.gov" not in r["source_url"]
        assert not r["share"] or 0 < float(r["share"]) <= 1


def test_build_without_private_files(tmp_path):
    impact = tmp_path / "impact"
    impact.mkdir()
    (impact / "members.csv").write_text(
        "Symbol,Security,GICS Sector,GICS Sub-Industry,Headquarters Location,CIK\n"
        "NVDA,Nvidia,Information Technology,Semiconductors,Santa Clara,1045810\n")
    counts = graph.build(tmp_path / "live")
    site = json.loads((tmp_path / "live/site/companies.json").read_text())
    assert counts["companies"] == 1 and site["companies"][0]["ticker"] == "NVDA"
    links = json.loads((tmp_path / "live/site/links.json").read_text())["links"]
    assert all(x["sources"] and x["first_seen"] for x in links)
    assert counts["bytes"]["links.json"] < 2_000_000
