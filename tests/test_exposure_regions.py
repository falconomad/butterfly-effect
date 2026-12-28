"""Shares of regions from filings, and the rules that lead from an event to an industry."""

import csv
from pathlib import Path

import pytest

from globalintel import industry_paths as ip
from globalintel import region_sales, regions
from globalintel.reader.frame import KINDS

DATA = Path(__file__).resolve().parents[1] / "data"


def read(name):
    with (DATA / name).open(encoding="utf-8", newline="") as file:
        return list(csv.DictReader(file))


@pytest.mark.parametrize(("label", "name"), [
    ("Europe, Middle East & Africa", "EMEA"),
    ("Total EMEA segment", "EMEA"),
    ("Latin America (1)", "Latin America"),
    ("Rest of World", "Rest of world"),
    ("International", "Outside the US"),
    ("Europe (excluding UK)", "Europe without UK"),
    ("Caribbean", "Caribbean"),
    ("Goodwill", ""),
    ("Cost of sales", ""),
])
def test_a_label_becomes_a_region(label, name):
    assert regions.name_of(label) == name


def test_the_caribbean_lies_in_latin_america():
    assert regions.of_country("CU") == regions.parts("Caribbean")
    assert regions.parts("Caribbean") < regions.parts("Latin America")
    assert not regions.parts("Caribbean") & regions.parts("Outside the US without Latin America")


def test_a_table_is_read_only_when_its_rows_add_up():
    head = "(in millions) | 2025 | 2024"
    good = ["Net sales by region", head, "United States | $600 | $500", "Europe | 300 | 300",
            "Latin America | 100 | 100", "Total net sales | $1,000 | $900"]
    filing = {"accession": "x", "fiscal_year_end": "2025-12-31"}
    found = {r["region"]: r["share"] for r in region_sales.facts("T", good, [1000e6], filing)}
    assert float(found["Europe"]) == 0.3
    assert float(found["Latin America"]) == 0.1
    bad = [line.replace("300 | 300", "350 | 300") for line in good]
    assert not region_sales.facts("T", bad, [1000e6], filing)


@pytest.mark.parametrize(("name", "columns"), [
    ("region_sales.csv", region_sales.COLUMNS), ("government_sales.csv", region_sales.GOVERNMENT_COLUMNS)])
def test_every_share_is_plausible_and_has_a_quote(name, columns):
    rows = read(name)
    assert rows and list(rows[0]) == list(columns)
    for r in rows:
        assert 0 < float(r["share"]) <= 1, r
        assert r["quote"].strip() and r["accession"] and 2023 <= int(r["year"]) <= 2026, r


def test_shares_of_a_region():
    cruise = ip.region_share("CCL", "Caribbean")
    assert (cruise.high, cruise.fit, cruise.what) == (0.35, "exact", "capacity")
    # One island is less than the Caribbean, so the row is only an upper limit.
    cuba = ip.region_share("CCL", "CU")
    assert (cuba.low, cuba.high, cuba.fit, cuba.tight) == (0, 0.35, "wider", True)
    for ticker in ("RCL", "NCLH"):  # their row holds the US too
        assert not ip.region_share(ticker, "CU").tight
    assert 0.05 < ip.region_share("DAL", "Caribbean").high < 0.1
    assert ip.region_share("HLT", "CU").region == "Americas without US"
    assert ip.region_share("AAPL", "DE").region == "Europe"
    assert ip.region_share("NVDA", "CN").fit == "exact"
    assert ip.region_share("LVS", "CN").low > 0.5  # Macao
    assert ip.region_share("CCL", "Mars") is None
    assert ip.region_share("NOBODY", "Europe") is None


def test_a_row_without_a_country_does_not_answer_for_it():
    for ticker, rows in ip._book().items():
        if any(r.name == "Europe without UK" for r in rows):
            share = ip.region_share(ticker, "GB")
            assert share is None or share.region != "Europe without UK"


def test_every_share_that_comes_out_is_between_its_limits():
    for ticker in ip._book():
        for region in ("CU", "CN", "DE", "US", "Europe", "Latin America", "Asia Pacific", "Middle East"):
            share = ip.region_share(ticker, region)
            assert share is None or 0 <= share.low <= share.high <= 1, (ticker, region, share)


def test_every_rule_has_a_source_and_known_names():
    rules = ip.rules()
    assert list(rules[0]) == ip.COLUMNS
    assert len({r["id"] for r in rules}) == len(rules)
    industries = ip._industries()
    for r in rules:
        assert r["quote"] and r["source_url"].startswith("https://") and r["finding"], r["id"]
        assert set(r["kinds"].split()) <= set(KINDS), r["id"]
        assert set(r["condition"].split()) <= set(ip.CONDITIONS), r["id"]
        assert r["sign"] in "+-" and r["needs_region_share"] in ("yes", "no"), r["id"]
        assert r["size_basis"] in ip.SIZES and r["speed"] in ip.SPEEDS, r["id"]
        assert r["evidence"] in ip.EVIDENCE, r["id"]
        assert (r["needs_region_share"] == "yes") == (r["size_basis"] == "region_share"), r["id"]
        known = {t for name in r["industry"].split("; ") for t in industries[name]}
        assert set(ip.members(r)) <= known, r["id"]


def signs(*args, **kwargs):
    return {(t.ticker, t.sign) for t in ip.paths(*args, **kwargs)}


def test_the_strike_on_cuba_reaches_cruise_lines_airlines_and_arms_makers():
    found = signs("attack", place=("CU",), actor=("US",), target=("CU",))
    assert {("CCL", -1), ("RCL", -1), ("NCLH", -1), ("DAL", -1), ("UAL", -1), ("LMT", 1)} <= found
    assert ("LUV", -1) not in found  # gives no split by region
    assert any(t.ticker == "LUV" and t.share is None
               for t in ip.paths("attack", place=("CU",), actor=("US",), unknown=True))


def test_conditions_keep_rules_shut():
    assert not {"CCL", "LMT"} & {t for t, _ in signs("attack", place=("ML",), actor=("ML",))}
    assert signs("disaster", place=("US",), words="Earthquake shakes Alaska") == set()
    assert ("PGR", -1) in signs("disaster", place=("US",), words="Hurricane hits Florida")
    assert ("PGR", -1) not in signs("disaster", place=("JP",), words="Typhoon hits Japan")
    assert signs("outbreak", place=("US",), words="Bird flu in poultry flocks") == {("TSN", -1), ("HRL", -1)}
    assert ("MRNA", 1) in signs("outbreak", place=("CN",), words="New virus spreads")
    assert ("XOM", 1) in signs("route_closed", route="hormuz")
    assert ("NVDA", -1) in signs("export_control", actor=("US",), target=("CN",), goods=("semiconductors",))
    assert ("DHI", -1) in signs("central_bank", actor=("US",), words="Fed raises rates")
    assert ("DHI", -1) not in signs("central_bank", actor=("US",), words="Fed cuts rates")
    assert signs("diplomacy", place=("CU",)) == set()
    with pytest.raises(ValueError, match="unknown kind"):
        ip.paths("weather")
