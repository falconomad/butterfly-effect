"""How well each relation is shown, what is known per company, and the network of an earlier day."""

from globalintel import known

OWN = {"publisher": "Alpha Inc, annual report (10-K)", "official": True, "published_at": "2026-02-01"}


def link(a, b, kind="customer", how="confirmed_direct", **more):
    return {"from": a, "to": b, "kind": kind, "link": how, "status": "current", "as_of": "2025-12-31",
            "sources": [OWN]} | more


def only(links):
    return next(iter(known.classify(links).values()))


def test_a_blog_or_a_second_report_of_the_same_company_is_no_second_witness():
    assert only([link("A", "B")]) == 1
    assert only([link("A", "B", sources=[OWN, {"publisher": "Some blog", "official": False}])]) == 1
    assert only([link("A", "B", sources=[OWN, OWN | {"published_at": "2025-02-01"}])]) == 1
    assert only([link("A", "B", sources=[OWN, OWN | {"publisher": "Beta Corp"}])]) == 2


def test_both_sides_saying_it_is_corroboration():
    both = [link("A", "B"), link("B", "A", "supplier")]
    assert set(known.classify(both).values()) == {2}
    # Each selling to the other is two relations, not one relation told twice.
    assert set(known.classify([link("A", "B"), link("B", "A")]).values()) == {1}
    both[1]["status"] = "not named again"
    assert known.classify(both)["A", "B", "customer"] == 1


def test_an_industry_average_is_never_a_disclosed_link():
    assert only([link("A", "commodity:oil", "uses_commodity", "industry_level")]) == 4
    assert only([link("A", "B", how="inferred")]) == 5


def test_the_network_of_an_earlier_day():
    gone = link("A", "B", status="not named again", newest_report="2026-06-30")
    assert not known.on_day(gone, "2026-01-31") and known.on_day(gone, "2026-02-01")
    assert known.current(gone, "2026-03-01")
    assert not known.current(gone, "2026-07-01") and not known.current(gone)
    assert not known.on_day(link("A", "B", sources=[{}]), "2026-12-31")


def test_unknown_stays_unknown():
    links = [link("A", "B"), link("C", "A", "customer")]
    body = known.company({"ticker": "A"}, links, known.classify(links))
    rows = {r["name"]: r for r in body["exposures"]}
    assert (rows["customers"]["class"], rows["customers"]["count"]) == (1, 1)
    assert (rows["suppliers"]["class"], rows["suppliers"]["count"]) == (1, 1)  # C names A as buyer
    assert body["shown_by_documents"] == 2 and "debt" in body["unknown"]
    assert rows["sales by place"] == {"name": "sales by place", "class": 6, "count": 0,
                                      "share_known": None, "as_of": None}


def test_our_own_estimate_of_sales_is_a_hypothesis():
    firm = {"ticker": "A", "us_share": 0.98, "us_share_basis": "our estimate, mostly US business"}
    body = known.company(firm, [], {})
    assert body["exposures"][0]["class"] == 5 and body["estimated"] == 1
    body = known.company(firm | {"us_share_basis": "filing"}, [], {})
    assert body["exposures"][0]["class"] == 1 and body["shown_by_documents"] == 1
