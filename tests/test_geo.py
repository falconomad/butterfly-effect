"""Geography: what lies near what, what an event touches, and which place a headline names."""

import pytest

from globalintel import geo
from globalintel.reader.frame import KINDS


def touched(code, kind="attack", size=1.0):
    return {(n.kind, n.what): n.strength for n in geo.near(code, kind, size)}


def first(text):
    found = geo.locate(text)
    return (found[0].name, found[0].country) if found else None


# ---------------------------------------------------------------- what an event touches


def test_a_strike_on_cuba_reaches_the_caribbean_and_the_ways_out_of_the_gulf():
    hit = touched("CU")
    for other in ("US", "JM", "HT", "BS", "MX"):
        assert geo.neighbours("CU")[other] == "sea"
        assert hit["country", other] > 0
    assert hit["region", "Caribbean"] > 0.3 > hit["region", "Latin America"] > 0
    assert hit["route", "Straits of Florida"] >= 0.5
    assert hit["sea", "Caribbean Sea"] > 0.1
    assert hit["sea", "Gulf of Mexico"] > 0.1
    assert ("route", "US Gulf ports") in hit
    assert hit["country", "JM"] > hit["country", "US"]  # only the south of the US is in reach
    assert ("Miami", "US") in [p[:2] for p in geo.ports_near("CU")]


@pytest.mark.parametrize("code, kind, what", [
    ("IR", "route", "Strait of Hormuz"), ("IR", "sea", "Persian Gulf"),
    ("QA", "route", "Strait of Hormuz"), ("KW", "route", "Strait of Hormuz"),
    ("YE", "route", "Bab el-Mandeb"), ("YE", "sea", "Red Sea"),
    ("UA", "sea", "Black Sea"), ("UA", "route", "Turkish Straits"),
    ("TW", "route", "Taiwan Strait"), ("CN", "route", "Taiwan Strait"),
    ("EG", "route", "Suez Canal"), ("PA", "route", "Panama Canal"),
    ("IR", "airspace", "IQ"), ("IR", "region", "Middle East"),
])
def test_known_places(code, kind, what):
    assert touched(code)[kind, what] >= 0.15


def test_a_flood_closes_no_sea_and_no_airspace():
    kinds = {kind for kind, _ in touched("PK", "flood")}
    assert "sea" not in kinds and "airspace" not in kinds and "route" not in kinds
    assert ("country", "IN") in touched("PK", "flood")
    assert touched("PK", "war")["airspace", "PK"] > 0.5


def test_strength_follows_size_and_stays_between_0_and_1():
    whole, half = touched("CU"), touched("CU", size=0.5)
    assert half["route", "Straits of Florida"] == pytest.approx(
        whole["route", "Straits of Florida"] / 2, abs=0.002)
    for code in geo.countries():
        for kind in ("war", "storm", "tariff"):
            assert all(0 < n.strength <= 1 and n.why for n in geo.near(code, kind))
    with pytest.raises(ValueError):
        geo.near("CU", size=3)


def test_a_tariff_stays_in_the_country_but_counts_in_its_regions():
    assert {kind for kind, _ in touched("BR", "tariff")} == {"region"}
    assert touched("BR", "tariff")["region", "Latin America"] > 0.2


def test_every_kind_of_the_reader_has_a_rule():
    assert set(KINDS) <= set(geo._reach())
    with pytest.raises(ValueError):
        geo.near("CU", "picnic")
    with pytest.raises(ValueError):
        geo.near("QQ")


# ---------------------------------------------------------------- tables


def test_regions():
    assert {"CU", "JM", "HT", "DO", "PR"} <= set(geo.region_members("Caribbean"))
    assert geo.region_members("Greater China") == ["CN", "HK", "MO", "TW"]
    assert set(geo.region_members("the Gulf states")) == {"SA", "AE", "QA", "KW", "BH", "OM"}
    assert geo.region_members("LATAM") == geo.region_members("Latin America")
    assert {"DE", "ZA", "SA"} <= set(geo.region_members("EMEA"))
    assert {"JP", "AU", "IN", "TW"} <= set(geo.region_members("Asia Pacific"))
    assert len(geo.region_members("European Union")) == 27
    for name, members in geo._regions().items():
        assert members and set(members) <= set(geo.countries()), name
    with pytest.raises(ValueError):
        geo.region_members("Atlantis")


def test_every_country_has_its_facts():
    rows = geo.countries()
    assert len(rows) > 240
    assert set(geo.places.NAMES) - {"EU"} <= set(rows)
    for code, row in rows.items():
        assert row["name"] and row["region"] and row["subregion"] and len(row["iso3"]) == 3
        for other in row["land_neighbours"].split():
            assert code in rows[other]["land_neighbours"].split()


def test_borders_and_distances():
    assert geo.neighbours("UA")["PL"] == "land"
    assert "FR" not in geo.neighbours("MX")
    assert set(geo.country("DE")["land_neighbours"].split()) == {
        "AT", "BE", "CH", "CZ", "DK", "FR", "LU", "NL", "PL"}
    assert 130 < geo.distance("CU", "US") < 170
    assert geo.distance("US", "CU") == geo.distance("CU", "US")
    assert geo.distance("FR", "DE") == 0
    assert 1700 < geo.capital_distance("US", "CU") < 1900


def test_routes_carry_their_figures_and_sources():
    here = {r.name: r for r in geo.routes_near("SA")}
    assert here["Strait of Hormuz"].how == "exit"
    assert {f["goods"] for f in here["Strait of Hormuz"].flows} >= {"oil", "lng"}
    assert geo.routes_near("MN") == []
    known = {r["name"] for r in geo.table("routes") + geo.table("seas")}
    for row in geo.table("flows"):
        assert row["place"] in known
        assert row["url"].startswith("https://") or not (row["amount"] or row["share"])


def test_tables_are_small():
    assert sum(f.stat().st_size for f in geo.TABLES.iterdir()) < 3_000_000


# ---------------------------------------------------------------- places in headlines


@pytest.mark.parametrize("text, name, code", [
    ("Port strike in Vancouver enters second week", "Vancouver", "CA"),
    ("Vancouver, Washington, bridge closes", "Vancouver", "US"),
    ("Houthi drones hit Jazan refinery", "Jazan", "SA"),
    ("Kyiv under missile attack overnight", "Kyiv", "UA"),
    ("KYIV UNDER MISSILE ATTACK", "Kyiv", "UA"),
    ("Tankers wait at Kharg Island", "Kharg Island", "IR"),
    ("Fire at Ras Tanura", "Ras Tanura", "SA"),
    ("Explosion near Zaporizhzhia nuclear plant", "Zaporizhzhia", "UA"),
    ("Drones over Crimea", "Crimea", "UA"),
    ("U.S. strikes military sites near Havana", "United States", "US"),
    ("Paris, Texas hit by tornado", "Paris", "US"),
    ("Lebanon, Ohio plant to close", "Lebanon", "US"),
    ("Floods in Düsseldorf", "Dusseldorf", "DE"),
])
def test_first_place(text, name, code):
    assert first(text) == (name, code)


def test_seas_straits_and_regions_are_places_too():
    found = geo.locate("Tanker seized in the Strait of Hormuz as Middle East tension grows")
    assert [(p.name, p.kind) for p in found] == [
        ("Strait of Hormuz", "route"), ("Middle East", "region")]
    assert first("Ship hit in Red Sea") == ("Red Sea", "")
    assert first("Hurricane heads for Gulf of Mexico") == ("Gulf of Mexico", "")


@pytest.mark.parametrize("text, code", [
    ("Georgia voters head to the polls in Senate runoff", "US"),
    ("Hyundai plant in Georgia raided", "US"),
    ("Protesters clash with police in Georgia over EU talks", "GE"),
    ("Georgia and Armenia open border", "GE"),
    ("Jordan intercepts drones over Amman", "JO"),
    ("Floods hit southern Jordan", "JO"),
    ("Jordan closes airspace", "JO"),
    ("Turkey raises interest rates", "TR"),
    ("Earthquake shakes Turkey", "TR"),
])
def test_georgia_jordan_and_turkey_as_places(text, code):
    assert code in [p.country for p in geo.locate(text)]


@pytest.mark.parametrize("text", [
    "Michael Jordan sells his stake", "Jim Jordan loses speaker vote",
    "Jordan Spieth leads after round one", "Turkey prices rise before Thanksgiving",
    "Turkey farms hit by bird flu", "Georgia Hunter wins a prize",
    "Nice weather ahead", "Reading scores fall", "Mobile phone sales drop",
    "Boston Scientific beats estimates", "Sydney Sweeney stars in new film",
    "Trump attacks the Fed", "Of all the news", "Paris Hilton opens a shop",
])
def test_words_and_people_are_not_places(text):
    assert geo.locate(text) == []


def test_common_words_need_a_hint_and_are_marked_unsure():
    found = geo.locate("Truck attack in Nice kills dozens")
    assert [(p.country, p.sure) for p in found] == [("FR", False)]


def test_positions_point_into_the_text():
    text = "Drones hit Odesa’s port and Düsseldorf"
    assert [text[p.start:p.end] for p in geo.locate(text)] == ["Odesa", "Düsseldorf"]


def test_other_spellings_and_no_state_as_a_city():
    assert first("Fire in Bangalore") == ("Bangalore", "IN")
    assert geo.locate("Snow in Ohio")[0].kind == "province"
    assert geo.locate("Summit in Florida")[0].kind == "province"
