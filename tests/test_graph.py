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


STATUS = {"current", "not named again", "older report"}


def read(name):
    with (graph.EVIDENCE / name).open(encoding="utf-8", newline="") as file:
        return list(csv.DictReader(file))


def test_an_ended_link_counts_less():
    late = [link("AAA", "TSMC", "supplier", status="not named again"), link("BBB", "TSMC", "supplier")]
    rows = {r["company"]: r["confidence"] for r in graph.Graph(late).walk(graph.stated("TSMC"))}
    assert rows == {"BBB": "high", "AAA": "medium"}
    assert graph.trust(link("A", "B", "supplier", status="older report", confidence="low")) == "low"
    assert graph.late(late[0]) == ", not named again" and graph.late(late[1]) == ""


def test_newer_report_supersedes_or_ends_a_link():
    def held(a, b, **more):
        return {"from": a, "to": b, "kind": "supplier", "link": "confirmed_direct", "share": "",
                "confidence": "high", "as_of": "2023-12-31", "quote": "old", "source_url": "u",
                "publisher": "p", "accession": "1", "published_at": ""} | more

    before = [held("A", "X"), held("A", "Y"), held("B", "Z")]
    now = [held("A", "X", as_of="2025-12-31", quote="new", accession="2")]
    reports = {"A": {"accession": "2", "fiscal_year_end": "2025-12-31"}}
    rows, replaced = graph_links.compare(before, now, reports, {})
    found = {(r["from"], r["to"]): r for r in rows}
    assert (found["A", "X"]["status"], found["A", "X"]["quote"]) == ("current", "new")
    assert found["A", "Y"]["status"] == "not named again" and found["A", "Y"]["quote"] == "old"
    assert any(r["quote"] == "old" and r["to"] == "X" for r in replaced)


def test_stored_sales_and_fuel_files():
    us = read("us_sales.csv")
    assert len({r["ticker"] for r in us}) == len(us) == 503
    for r in us:
        for k in ("us_share", "us_low", "us_high", "us_share_before"):
            assert not r[k] or 0 <= float(r[k]) <= 1, r
        assert not r["us_low"] or float(r["us_low"]) <= float(r["us_high"])
        assert r["basis"] != "filing" or r["quote"], r
    share = {r["ticker"]: float(r["us_share"]) for r in us if r["us_share"]}
    abroad = {}
    for r in read("country_sales.csv"):
        assert 0 < float(r["share"]) <= 1 and r["quote"] and len(r["country"]) == 2
        abroad[r["ticker"]] = abroad.get(r["ticker"], 0) + float(r["share"])
    assert all(v + share.get(k, 0) < 1.05 for k, v in abroad.items())
    fuel = {r["ticker"]: r for r in read("fuel_costs.csv")}
    assert ",".join(sorted(fuel)) == "CCL,CSX,DAL,FDX,JBHT,LUV,NCLH,NSC,ODFL,RCL,UAL,UNP,UPS"
    assert fuel["ODFL"]["fuel_cost_usd"] == ""  # its report has no separate fuel line
    for r in fuel.values():
        assert not r["fuel_cost_usd"] or 0.03 < float(r["fuel_cost_usd"]) / float(r["revenue_usd"]) < 0.25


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
        assert r["status"] in STATUS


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
    assert max(counts["bytes"].values()) < 2_500_000
    assert counts["by_status"]["current"] > 2000 and {x["status"] for x in links} <= STATUS
