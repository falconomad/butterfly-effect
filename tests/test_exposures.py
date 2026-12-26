"""The China share must come from the filing's own numbers, or not at all."""

import csv
import gzip
from datetime import date

import pytest

from globalintel import exposures as x

NOTES = "<p>Summary of significant accounting policies</p>"
CASH = (
    "<table><tr><td>Net cash from operating activities</td><td>1</td></tr>"
    "<tr><td>Net cash used in investing activities</td><td>2</td></tr>"
    "<tr><td>Net cash used in financing activities</td><td>3</td></tr></table>"
)


def table(*rows):
    cells = "".join("<tr>" + "".join(f"<td>{c}</td>" for c in r) + "</tr>" for r in rows)
    return f"<table>{cells}</table>"


def read(body, total=1_000_000_000.0, year_end="2016-12-31"):
    page = f"<html><body>{NOTES}{CASH}{body}</body></html>".encode()
    return x.read_filing(page, year_end, {"Revenues": total} if total else {}, False)


SALES = table(
    ["(in millions)", "2016", "2015"],
    ["United States", "600", "500"],
    ["China", "150", "120"],
    ["Other", "250", "180"],
    ["Total", "1,000", "800"],
)


@pytest.mark.parametrize(
    ("label", "scope"),
    [
        ("China", "china"),
        ("People's Republic of China (1)", "china"),
        ("Mainland China (excluding Hong Kong)", "china"),
        ("China (including Hong Kong)", "china_incl_hk"),
        ("ChinaIncludingHongKongMember", "china_incl_hk"),
        ("Greater China", "greater_china"),
        ("China (including Taiwan)", "greater_china"),
        ("Asia Pacific (excluding China, Taiwan, and Japan)", "asia_pacific_only"),
        ("Asia, excluding China", "asia_pacific_only"),
        ("Europe, CIS and China", "asia_pacific_only"),
        ("Japan", None),
    ],
)
def test_scope_of_labels(label, scope):
    assert x.china_scope(label) == scope


def test_table_gives_the_fiscal_year_column():
    hit, _ = x.choose(read(SALES).hits)
    assert (hit.value, hit.total, hit.share) == (150e6, 1e9, 0.15)
    assert hit.scope == "china" and hit.adds_up


def test_a_table_that_is_not_company_revenue_gives_no_share():
    assets = SALES.replace("1,000", "990").replace("(in millions)", "Long-lived assets")
    assert not read(assets).hits


def test_regions_across_the_top():
    body = table(
        ["", "United States", "China", "Other", "Total"],
        ["Year ended December 31, 2016", "600", "150", "250", "1,000"],
        ["Year ended December 31, 2015", "500", "120", "180", "800"],
    )
    hit, _ = x.choose(read(body).hits)
    assert hit.share == 0.15 and hit.how == "table_columns"


def test_zero_or_dash_is_never_a_share():
    hits = read(SALES.replace("<td>150</td>", "<td>-</td>").replace("250", "400")).hits
    assert x.choose(hits)[0] is None


def test_percent_table_needs_the_right_year():
    body = "<p>Net sales by geography were as follows:</p>" + table(
        ["", "2016", "2015"], ["Americas", "60%", "58%"], ["Greater China", "8%", "9%"],
        ["Europe", "32%", "33%"])
    hit, _ = x.choose(read(body).hits)
    assert (hit.share, hit.value, hit.scope) == (0.08, None, "greater_china")
    assert not read(body, year_end="2018-12-31").hits


def test_sentences():
    good = ("<p>Sales to customers in China, including Hong Kong, accounted for approximately "
            "30%, 28% and 29% of our net sales in fiscal 2016, 2015 and 2014, respectively.</p>")
    hit, _ = x.choose(read(good).hits)
    assert (hit.share, hit.scope) == (0.30, "china_incl_hk")
    for bad in (
        "China accounted for approximately 30% of Asia Pacific's net sales in 2016.",
        "Net sales in China increased 12% in 2016.",
        "In the fourth quarter of 2016, China represented 30% of our total revenues.",
        "Yum China paid fee revenues of $240 million in 2016.",
        "China represented 30% of our total revenues in 2014.",
    ):
        assert not read(f"<p>{bad}</p>").hits, bad


TAGGED = """<html xmlns:ix="i" xmlns:xbrli="x" xmlns:xbrldi="d"><body>
<xbrli:context id="t"><xbrli:period><xbrli:startDate>2020-01-01</xbrli:startDate>
<xbrli:endDate>2020-12-31</xbrli:endDate></xbrli:period></xbrli:context>
<xbrli:context id="c"><xbrli:entity><xbrli:segment><xbrldi:explicitMember
 dimension="srt:StatementGeographicalAxis">country:CN</xbrldi:explicitMember></xbrli:segment>
</xbrli:entity><xbrli:period><xbrli:startDate>2020-01-01</xbrli:startDate>
<xbrli:endDate>2020-12-31</xbrli:endDate></xbrli:period></xbrli:context>
<p>Sales in the region include
<ix:nonFraction name="us-gaap:Revenues" contextRef="c" scale="6">250</ix:nonFraction> of
<ix:nonFraction name="us-gaap:Revenues" contextRef="t" scale="6">1,000</ix:nonFraction>.</p>
</body></html>"""


def test_tagged_fact():
    hit, _ = x.choose(x.read_filing(TAGGED.encode(), "2020-12-31", {}, False).hits)
    assert (hit.how, hit.value, hit.share) == ("tagged", 250e6, 0.25)


def judged(tmp_path, body):
    filing = {"cik": "1", "accession": "0000000001-17-000001", "form": "10-K", "document": "a.htm",
              "accepted_at": "2017-02-01T21:00:00.000Z", "fiscal_year_end": "2016-12-31"}
    path = tmp_path / "doc.gz"
    if body is not None:
        path.write_bytes(gzip.compress(f"<html><body>{body}</body></html>".encode()))
    return x.judge(filing, {"Revenues": 1e9}, False, path)


def test_not_checked_and_not_disclosed_stay_apart_and_empty(tmp_path):
    missing = judged(tmp_path, None)
    exhibit = judged(tmp_path, "<p>See Exhibit 13.</p>")
    silent = judged(tmp_path, NOTES + CASH)
    assert [r["class"] for r in (missing, exhibit, silent)] == [
        "not_checked", "not_checked", "not_disclosed"]
    assert [r["scope"] for r in (missing, exhibit, silent)] == [None, None, "not_disclosed"]
    assert all(r["china_share"] is None and r["china_revenue"] is None
               for r in (missing, exhibit, silent))


def test_membership_follows_the_company_not_the_ticker():
    log = [{"date": "2016-01-01", "added": "DOW,FB", "removed": ""},
           {"date": "2017-09-01", "added": "", "removed": "DOW"},
           {"date": "2019-04-02", "added": "DOW", "removed": ""},
           {"date": "2022-06-09", "added": "META", "removed": "FB"}]
    names = [{"ticker": "DOW", "until": "2017-08-31", "company": "DOW#2017", "kind": "reuse"},
             {"ticker": "FB", "until": "2022-06-08", "company": "META", "kind": "rename"}]
    assert x.spells(log, names) == [
        ("DOW", "DOW", date(2019, 4, 2), None),
        ("DOW#2017", "DOW", date(2016, 1, 1), date(2017, 9, 1)),
        ("META", "FB", date(2016, 1, 1), date(2022, 6, 9)),
        ("META", "META", date(2022, 6, 9), None),
    ]


def test_replaced_filers_have_a_date():
    for company, ciks in x.CIKS.items():
        for old in ciks[:-1]:
            assert old in x.REPLACED, company


def test_csv_round_trip(tmp_path):
    x.write_csv(tmp_path / "a.csv", [{"a": 1, "b": "x,y", "c": 3}], ["a", "b"])
    assert x.read_csv(tmp_path / "a.csv") == [{"a": "1", "b": "x,y"}]
    assert csv.field_size_limit() > 10_000
