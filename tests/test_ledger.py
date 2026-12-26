import json

import pytest

from globalintel import ledger as L

COLUMNS = ["ticker", *(f"{kind}_{n}_{unit}" for kind in ("profit_effect", "sales_at_risk")
                       for n in L.LEVELS for unit in ("usd", "pct_revenue")), "evidence"]
FROZEN, LATER = "2026-12-26T12:00:00Z", "2099-01-01"


def world(tmp_path, cost=(50, 100, 200), status="in force"):
    results, shocks = tmp_path / "results", tmp_path / "shocks"
    results.mkdir(exist_ok=True)
    shocks.mkdir(exist_ok=True)
    (shocks / "duty.json").write_text(json.dumps({
        "id": "duty", "title": "A duty", "status": status, "first_public": "2026-01-01",
        "channels": [{"type": "import_duty"}]}))
    row = {c: 0 for c in COLUMNS} | {"ticker": "AAA", "evidence": "industry estimate"}
    for n, v in zip(L.LEVELS, cost, strict=True):
        row[f"profit_effect_{n}_usd"], row[f"profit_effect_{n}_pct_revenue"] = -v, -v / 100
    # NA must stay a ticker, and a company without any effect must not be stored.
    none = {c: 0 for c in COLUMNS} | {"ticker": "NA", "evidence": "no link found"}
    lines = [",".join(COLUMNS)] + [",".join(str(r[c]) for c in COLUMNS) for r in (row, none)]
    (results / "duty.csv").write_text("\n".join(lines))
    return results, shocks


def frozen(tmp_path, **kwargs):
    book = L.Ledger(tmp_path / "ledger.jsonl")
    results, shocks = world(tmp_path, **kwargs)
    program = {"commit": "abc", "changed": [], "impact_py_sha256": "0"}
    return book, lambda at=FROZEN: L.freeze(book, results, shocks, {}, program, at)


def outcome(**change):
    return {"ticker": "AAA", "events": ["duty"], "amount_low_usd": 150.0, "amount_high_usd": 150.0,
            "period": "FY2026", "public_at": "2026-12-27", "basis": "gross before mitigation",
            "url": "https://example.com/a", "publisher": "AAA"} | change


@pytest.fixture(autouse=True)
def clock(monkeypatch):
    monkeypatch.setattr(L, "now", lambda: "2027-06-01T00:00:00Z")


def test_freeze_stores_numbers_once_and_only_for_live_events(tmp_path):
    book, freeze = frozen(tmp_path)
    (entry,) = freeze()
    assert entry["body"]["stocks"] == {"AAA": {
        "cost_usd": [50, 100, 200], "cost_pct_revenue": [0.5, 1, 2],
        "evidence": "industry estimate"}}
    assert entry["body"]["stocks_checked"] == 2 and entry["body"]["engine"]["commit"] == "abc"
    assert freeze() == []
    world(tmp_path, cost=(50, 101, 200))
    assert len(freeze()) == 1  # new numbers are added, the old entry stays
    assert [e["body"]["stocks"]["AAA"]["cost_usd"][1] for e in book.verify()] == [100, 101]
    world(tmp_path, cost=(1, 2, 3), status="withdrawn")
    assert freeze() == []


@pytest.mark.parametrize("damage", ["edit", "drop", "swap"])
def test_any_change_to_an_old_line_is_found(tmp_path, damage):
    book, freeze = frozen(tmp_path)
    freeze()
    book.append("note", {"n": 1})
    book.append("note", {"n": 2})
    lines = book.path.read_text().splitlines()
    if damage == "edit":
        lines[0] = lines[0].replace('"cost_usd":[50', '"cost_usd":[51')
    elif damage == "drop":
        del lines[1]
    else:
        lines[1], lines[2] = lines[2], lines[1]
    book.path.write_text("\n".join(lines) + "\n")
    with pytest.raises(ValueError, match="changed, moved or removed"):
        book.verify()
    with pytest.raises(ValueError):
        book.append("note", {})
    assert len(book.path.read_text().splitlines()) == len(lines)


def test_misses_are_kept_and_nothing_is_scored_twice(tmp_path):
    book, freeze = frozen(tmp_path)
    freeze()
    L.add_outcome(book, outcome())
    L.add_outcome(book, outcome(amount_low_usd=900.0, amount_high_usd=900.0, url="https://b.com"))
    assert L.add_outcome(book, outcome()) is None
    before = book.path.read_text()
    hit, miss = L.score(book)
    assert hit["body"]["inside_range"] and hit["body"]["error_usd"] == -50
    assert miss["body"]["side"] == "above our range"
    assert L.score(book) == []
    assert book.path.read_text().startswith(before)
    page = L.site(book)
    assert page["calibration"]["checked"] == 2 and page["calibration"]["share_inside"] == 0.5
    assert page["by_event_type"]["import_duty"]["above_our_range"] == 1
    assert page["message"] is None


def test_an_outcome_known_before_the_freeze_is_not_a_forecast(tmp_path):
    book, freeze = frozen(tmp_path)
    freeze()
    L.add_outcome(book, outcome(public_at="2026-12-26"))
    (entry,) = L.score(book)
    assert entry["body"]["forecast"] is False
    assert L.site(book)["calibration"]["checked"] == 0
    assert L.site(book)["message"] == L.EMPTY


def test_score_uses_the_last_numbers_before_the_statement(tmp_path):
    book, freeze = frozen(tmp_path)
    freeze()
    world(tmp_path, cost=(500, 900, 1000))
    freeze("2027-03-01T00:00:00Z")
    L.add_outcome(book, outcome(public_at="2027-02-01"))
    assert L.score(book)[0]["body"]["said"] == [50, 100, 200]


@pytest.mark.parametrize("bad", [{"url": "http://x"}, {"public_at": LATER}, {"events": ["other"]},
                                 {"amount_low_usd": 200.0}, {"period": ""}])
def test_bad_outcomes_are_refused(tmp_path, bad):
    book, freeze = frozen(tmp_path)
    freeze()
    with pytest.raises(ValueError):
        L.add_outcome(book, outcome(**bad))


def test_empty_page_and_periods(tmp_path):
    page = L.site(L.Ledger(tmp_path / "none.jsonl"))
    assert page["message"] == "Nothing has come due yet." and page["statements"] == []
    assert L.periods("2026-12-26", "2027-01-20") == []
    assert L.periods("2026-12-26", "2027-05-15") == ["CY2026Q4", "CY2026", "CY2027Q1"]
    assert L.year_before("CY2026Q4") == "CY2025Q4" and L.year_before("CY2026") == "CY2025"


def test_margins_from_frames(tmp_path, monkeypatch):
    values = {("GrossProfit", "CY2026Q4"): 30, ("GrossProfit", "CY2025Q4"): 40,
              ("Revenues", "CY2026Q4"): 100, ("Revenues", "CY2025Q4"): 100}
    monkeypatch.setattr(L, "frame", lambda _, tag, p: {
        7: {"val": values[tag, p], "end": "2026-12-31", "accn": "x"}} if (tag, p) in values else {})
    (row,) = L.margin_changes(None, "CY2026Q4", {7: "AAA"})
    assert row["change_points"] == pytest.approx(-10)
    book, freeze = frozen(tmp_path)
    freeze()
    L.store_accounts(book, [row])
    assert book.verify()[-1]["body"]["cost_pct_revenue"] == [0.5, 1, 2]
    assert L.rank_link([book.verify()[-1]["body"]]) is None  # one company says nothing
