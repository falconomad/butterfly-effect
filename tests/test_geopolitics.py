import csv
import io
import json
import zipfile
from datetime import date
from hashlib import md5
from itertools import pairwise
from pathlib import Path

import httpx
import numpy as np
import pandas as pd

from globalintel import geopolitics as geo
from globalintel.http import Client
from globalintel.store import Document, Store

REPO = Path(__file__).parents[1]


def event(a="RUS", b="UKR", quad=4, url="u1", day="20260110", articles=2, tone=-3.0):
    row = [""] * 58
    row[1], row[7], row[17], row[29] = day, a, b, str(quad)
    row[33], row[34], row[57] = str(articles), str(tone), url
    return "\t".join(row) + "\n"


def test_a_story_counts_once_whatever_its_number_of_events():
    lines = [event(quad=4), event(quad=4), event(quad=1), event(b="USA", quad=1, url="u2"),
             event(a="UKR", b="RUS", quad=1, url="u3")]
    total, rows = geo.aggregate(lines, date(2026, 1, 10))
    pair = next(r for r in rows if r[1:3] == ("RUS", "UKR"))
    assert pair[3] == 4 and pair[8] == 2  # four events, two stories, either order of countries
    assert abs(pair[9] - (-1 / 3 + 1)) < 1e-3
    assert pair[10] == 1
    assert total["stories"] == 3


def test_old_domestic_and_broken_rows_are_left_out():
    lines = [event(day="20250110"), event(b="RUS"), event(b=""), "x\ty\n", event(day="20260111")]
    total, rows = geo.aggregate(lines, date(2026, 1, 10))
    assert total["events"] == 0 and rows == []


def test_days_are_sampled_first_and_complete_later():
    days = geo.wanted_days(date(2024, 1, 5))
    assert days[0] == date(2024, 1, 5) and days[-1] == geo.SAMPLE_FROM
    assert {(a - b).days for a, b in pairwise(days[4:])} == {3}
    assert days[:5] == [date(2024, 1, d) for d in (5, 4, 3, 2, 1)]


def archive(text):
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w") as z:
        z.writestr("x.CSV", text)
    return out.getvalue()


def test_collect_checks_the_checksum_resumes_and_reports_missing_days(tmp_path, monkeypatch):
    monkeypatch.setattr(geo, "SAMPLE_FROM", date(2026, 1, 8))
    good, bad = archive(event(day="20260110")), archive(event(day="20260109"))
    asked = []

    def answer(request):
        name = request.url.path.split("/")[-1]
        asked.append(name)
        if name == "md5sums":
            return httpx.Response(200, text=f"{md5(good).hexdigest()}  20260110.export.CSV.zip\n"
                                            f"{'0' * 32}  20260109.export.CSV.zip\n")
        return httpx.Response(200, content=good if "0110" in name else bad)

    client = Client(spacing=0, transport=httpx.MockTransport(answer))
    done = geo.collect(tmp_path, date(2026, 1, 10), client)
    assert done["added"] == 1 and done["missing"] == ["2026-01-08"]
    assert "checksum" in done["failed"][0]
    asked.clear()
    assert geo.collect(tmp_path, date(2026, 1, 10), client)["added"] == 0
    assert "20260110.export.CSV.zip" not in asked


def frame(balance, load, n=400):
    months = [f"{y}-{m:02}" for y in range(2021, 2027) for m in range(1, 13)][:len(balance)]
    s = pd.DataFrame({"stories": n, "balance": balance, "load": load, "days": 30}, index=months)
    s["relative"], s["conflict"], s["articles"] = s["balance"] - 0.4, s["load"], 100.0
    s["share"] = 50.0
    return s.astype(float)


def test_status_and_flags_follow_the_written_rule():
    rng = np.random.default_rng(1)
    calm = 0.5 + rng.normal(0, 0.02, 40)
    load = 20 * np.exp(rng.normal(0, 0.1, 40))
    assert geo.status(frame(calm, load))["status"] == "stable"
    war, heavy = calm.copy(), load.copy()
    war[-3:], heavy[-3:] = -0.3, 200
    s = geo.add_strain(frame(war, heavy))
    assert geo.status(s)["status"] == "worsening" and geo.level(s) == "tense"
    assert s["strain"].iloc[-3] > geo.FLAG and abs(s["strain"].iloc[-4]) < geo.FLAG
    peace, light = calm.copy(), load.copy()
    peace[-3:], light[-3:] = 0.9, 4
    assert geo.status(frame(peace, light))["status"] == "improving"
    # more fighting but also more talks: the parts disagree, so no direction is claimed
    peace[-3:], light[-3:] = 0.65, 200
    assert geo.status(frame(peace, light))["status"] == "stable"


def test_strain_uses_only_earlier_months():
    rng = np.random.default_rng(2)
    b, w = 0.5 + rng.normal(0, 0.05, 40), 20 * np.exp(rng.normal(0, 0.2, 40))
    full, cut = geo.add_strain(frame(b, w)), geo.add_strain(frame(b[:30], w[:30]))
    np.testing.assert_allclose(full["strain"].iloc[:30], cut["strain"])


def test_too_few_stories_or_months_give_no_status():
    assert geo.status(frame([0.5] * 40, [20] * 40, n=5))["status"] is None
    assert geo.status(frame([0.5] * 10, [20] * 10))["status"] is None


def test_change_point_is_found_and_flat_noise_gives_none():
    rng = np.random.default_rng(3)
    b, w = 0.5 + rng.normal(0, 0.03, 48), 20 * np.exp(rng.normal(0, 0.1, 48))
    assert geo.change_points(frame(b, w)) == []
    b[30:] -= 0.5
    w[30:] *= 5
    found = geo.change_points(frame(b, w))
    assert [(c["month"], c["direction"]) for c in found] == [("2023-07", "worse")]


def test_trade_weights_and_the_eu_without_inner_trade():
    flows = pd.DataFrame([("DE", "FR", 100.0), ("DE", "US", 50.0), ("US", "FR", 30.0),
                          ("US", "CN", 70.0)], columns=["from", "to", "usd_m"])
    trade = geo.Trade(flows)
    eu = trade.pair("EU", "US")
    assert eu["a_to_b_usd_m"] == 50 and eu["b_to_a_usd_m"] == 30 and eu["a_exports_share"] == 1
    assert trade.pair("DE", "US")["a_exports_share"] == round(50 / 150, 4)
    assert trade.pair("CN", "FR")["a_exports_share"] is None


def test_reference_file_is_consistent():
    ref = json.loads((REPO / "data" / "relations_reference.json").read_text())
    known = set(geo.NAME)
    ids = {b["id"] for b in ref["blocs"]}
    for bloc in ref["blocs"]:
        assert set(bloc["members"]) <= known and bloc["sources"]
        assert not set(bloc["members"]) & {f["country"] for f in bloc["former"]}
    assert set(ref["leaders"]["people"]) == known - {"EU"}
    actors = {a["id"] for a in ref["actors"]}
    for note in ref["notes"]:
        a, b = note["pair"].split("-")
        assert a < b and {a, b} <= known
    for actor in ref["actors"]:
        for link in actor["links"]:
            kind, name = link["to"].split(":")
            assert name in {"country": known, "bloc": ids, "actor": actors}.get(kind, {name})
    for item in [*ref["blocs"], *ref["notes"], *ref["actors"]]:
        assert item["sources"] and all(s["url"].startswith("https://") for s in item["sources"])
    text = json.dumps(ref, ensure_ascii=False)
    assert "\u2014" not in text


def test_minerals_share_of_world(tmp_path):
    head = ["commodity", "critical_mineral", "table", "country", "measure", "detail", "unit",
            "year", "value", "value_text", "notes"]
    path = tmp_path / "m.csv"
    with path.open("w", newline="") as f:
        out = csv.writer(f)
        out.writerow(head)
        for country, detail, value in (("Chile", "Mine production", 5), ("Peru", "Mine production",
                                       0.1), ("World total", "Mine production: rounded", 20)):
            out.writerow(["Copper", "true", "t", country, "Production", detail, "kt", 2025, value,
                          "", ""])
    got = geo.minerals(path)
    assert got["CL"][0]["share"] == 0.25 and "PE" not in got


def test_confidence_needs_a_large_move_and_a_recent_change_point():
    months = [f"2026-{m:02}" for m in range(1, 13)]
    bad = {"status": "worsening", "strain_3m": 2.5}
    late = [{"month": "2026-10", "direction": "worse"}]
    assert geo.confidence(bad, late, months) == "medium"
    assert geo.confidence(bad, [], months) == "low"
    assert geo.confidence({**bad, "strain_3m": 1.4}, late, months) == "low"
    assert geo.confidence({"status": "stable", "strain_3m": 0.1}, late, months) is None


def small_world(folder):
    """The input files of a build, in small."""
    (folder / "io").mkdir()
    (folder / "impact").mkdir()
    (folder / "io" / "country_codes_V202601.csv").write_text(
        "country_code,country_name,country_iso2,country_iso3\n842,USA,US,USA\n643,Russia,RU,RUS\n"
        "804,Ukraine,UA,UKR\n516,Namibia,NA,NAM\n")
    (folder / "io" / "BACI_HS22_Y2024_V202601.csv").write_text(
        "t,i,j,k,v,q\n2024,643,804,010101,5000,1\n2024,842,643,010101,1000,1\n"
        "2024,516,842,010101,2000,1\n")
    pd.DataFrame({"hs6": ["010101"], "country": ["RU"], "commodity": ["X"], "imports": [3.0],
                  "exports": [1.0]}).to_parquet(folder / "impact" / "trade.parquet")
    (folder / "impact" / "names.json").write_text('{"X": "Widget manufacturing"}')
    store = Store(folder / "events.db")
    csl = {"source": "Specially Designated Nationals (SDN) - Treasury Department",
           "addresses": "1 Road, Moscow, RU; 2 Road, Dubai, AE", "nationalities": "RU"}
    change = {"action": "add", "addresses": [{"country": "Russia"}], "features": []}
    store.add(Document("screening_list", "1", "u", "t", "", csl), backfilled=True)
    for key, day, action in (("1", "2026-11-01", "add"), ("2", "2026-12-01", "remove"),
                             ("3", "2025-01-01", "add")):
        store.add(Document("ofac_change", key, "u", "t", day, {**change, "action": action}),
                  backfilled=True)


def test_sanctions_and_trade_readers(tmp_path):
    small_world(tmp_path)
    got = geo.sanctions(tmp_path / "events.db")["countries"]
    assert got["RU"] == {"ofac_names": 1, "entity_list_names": 0, "ofac_added_12m": 1,
                         "ofac_removed_12m": 1, "ofac_net_12m": 0}
    assert got["AE"]["ofac_names"] == 1
    flows = geo.baci(tmp_path, tmp_path / "cache.csv")
    again = geo.baci(tmp_path, tmp_path / "cache.csv")  # Namibia's code NA must survive the cache
    assert set(flows["from"]) == set(again["from"]) == {"RU", "US", "NA"}
    russia = geo.us_trade(tmp_path / "impact")["RU"]
    assert russia["imports"]["top"][0]["good"] == "Widget"
