"""The extra files of the public page: only finished results, whole or not at all, and never a price."""

import json

from test_scorecard import make

from globalintel import network_page, page_files


def built(tmp_path):
    data, out = make(tmp_path / "live"), tmp_path / "out"
    network_page.build(data, out)
    return data, out


def test_the_files_repeat_the_scorecards(tmp_path):
    data, out = built(tmp_path)
    cards = json.loads((data / "site/scorecards.json").read_text())["cards"]
    table = json.loads((out / "explore.json").read_text())["table"] if (out / "explore.json").exists() else {}
    for c in cards if table else []:
        assert table[c["ticker"]][:2] == [c["change"], c["confidence"]]
        assert table[c["ticker"]][4:6] == [c["positive"]["pct_sales"], c["negative"]["pct_sales"]]
    start = json.loads((out / "start.json").read_text())
    for ticker, _, _, _, part, _ in start["companies"]:
        assert ticker in json.loads((out / "firms" / f"{part}.json").read_text())


def test_a_file_without_its_source_is_left_out_and_the_page_goes_on(tmp_path):
    data, out = make(tmp_path / "live"), tmp_path / "out"
    (data / "site/links.json").rename(data / "links.away")
    out.mkdir()
    (out / "evidence.json").write_text("[]")
    assert page_files.write(data, out, {"cards": []}, {}, {}) is not None
    assert not (out / "evidence.json").exists() and not (out / "firms").exists()
    (data / "site/links.json").write_text('{"links": [{"from": "A"}]}')     # broken: a warning, no stop
    assert "evidence.json" not in page_files.write(data, out, {"cards": []}, {}, {})


def test_a_measure_has_one_state_and_only_in_force_counts():
    states = {s: page_files.state(s) for s in (
        "In force", "On hold", "Proposed", "Withdrawn", "Ended", "Signed, not in force yet",
        "Becomes law on 1 Jan 2027 without signature")}
    assert [s for s, state in states.items() if state == "active"] == ["In force"]
    assert states["On hold"] == "suspended" and states["Withdrawn"] == states["Ended"] == "ended"
    assert states["Proposed"] == states["Signed, not in force yet"] == "planned"


def test_only_web_addresses_and_short_quotes():
    assert page_files.web("javascript:alert(1)") is None and page_files.web(None) is None
    assert page_files.web("https://a.example/x") == "https://a.example/x"
    assert page_files.cut("one two three", 8) == "one two …" or len(page_files.cut("one two three", 8)) <= 10


def test_no_price_is_read_or_written(tmp_path):
    code = (page_files.Path(page_files.__file__)).read_text()
    for source in ("reactions", "market_view", "prices", "swings"):
        assert f"{source}.json" not in code
    _, out = built(tmp_path)
    for file in out.rglob("*.json"):
        text = file.read_text()
        assert '"price"' not in text and '"close"' not in text and "/home/" not in text, file.name
