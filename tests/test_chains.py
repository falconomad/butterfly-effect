import json
import sqlite3
from datetime import timedelta
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from globalintel import chains as ch

N = 729  # blocks from January 2021 to December 2026


def noise_world(seed=1, pairs=14, planted=()):
    """Jumps at random. `planted` pairs (x, y): y jumps two blocks after nine in ten starts of x."""
    rng = np.random.default_rng(seed)
    table = pd.DataFrame({f"pair:A{chr(65 + i)}-Z{chr(65 + i)}": (rng.random(N) < 0.015) * 1.0
                          for i in range(pairs)})
    for x, y in planted:
        table[x] = 0.0
        table.loc[12 + np.cumsum(rng.integers(12, 40, 25)), x] = 1.0  # not at a fixed beat
        for t in np.flatnonzero(table[x]):
            if rng.random() < 0.9:
                table.loc[t + 2, y] = 1.0
    return ch.World(table, [])


def run(world):
    before, later = ch.periods(world.n)
    return ch.check(world, ch.select(world, ch.learn(world, before), before), later)


def test_a_planted_link_is_found_and_holds_in_the_check():
    x, y = "pair:AA-ZA", "pair:AB-ZB"
    held = run(noise_world(planted=[(x, y)]))
    assert [(r["from"], r["to"]) for r in held if r.get("holds")] == [(x, y)]
    link = held[0]
    assert link["lag"] == 6.0 and link["check"]["lift"] >= ch.MIN_LIFT


@pytest.mark.parametrize("seed", [2, 3, 4])
def test_chance_alone_gives_no_link(seed):
    assert not [r for r in run(noise_world(seed)) if r.get("holds")]


def test_a_shock_that_lifts_every_pair_is_not_a_link():
    rng = np.random.default_rng(5)
    table = pd.DataFrame({f"pair:A{chr(65 + i)}-Z{chr(65 + i)}": np.zeros(N) for i in range(14)})
    for t in range(12, N - 12, 28):  # one pair a little before all the others
        table.loc[t, "pair:AA-ZA"] = 1.0
        for c in table.columns[1:]:
            if rng.random() < 0.8:
                table.loc[t + 2 + rng.integers(0, 3), c] = 1.0
    assert run(ch.World(table, [])) == []


def test_scores_use_only_the_past_and_ignore_the_volume_of_news():
    rng = np.random.default_rng(0)
    world = np.full(200, 5000.0)
    count = rng.poisson(20, 200).astype(float)
    count[150] = 120
    z = ch.scores(count, world)
    changed = count.copy()
    changed[151:] = 999
    assert z[150] > 3 and np.array_equal(z[:151], ch.scores(changed, world)[:151], equal_nan=True)
    assert np.isnan(z[:ch.MIN_PAST]).all()
    count[160], world[160] = count[160] * 4, world[160] * 4  # four times the news of everything
    assert abs(ch.scores(count, world)[160]) < 3


def test_a_missing_block_is_unknown_and_not_quiet():
    count, world = np.full(120, 10.0), np.full(120, 5000.0)
    world[100] = np.nan
    assert np.isnan(ch.scores(count, world)[100])
    jump = np.zeros(40)
    jump[10:13] = np.nan
    assert not ch.quiet_before(jump)[14] and ch.quiet_before(jump)[30]
    assert np.isnan(ch.followed(jump)[0][9])


def test_starts_are_at_least_a_window_apart():
    rng = np.random.default_rng(3)
    jump = (rng.random(700) < 0.1).astype(float)
    assert np.diff(np.flatnonzero(ch.starts(jump))).min() > ch.AHEAD


def test_a_hit_must_come_after_the_block_itself():
    jump = np.zeros(40)
    jump[20] = 1
    hit, lag = ch.followed(jump)
    assert hit[20] == 0 and hit[19] == 1 and lag[19] == 1 and hit[11] == 1 and hit[10] == 0


def test_no_window_crosses_the_split():
    before, later = ch.periods(N)
    last = np.flatnonzero(before)[-1]
    assert ch.block_day(last) + timedelta(days=28) < ch.SPLIT <= ch.block_day(
        np.flatnonzero(later)[0])


def test_tail_and_q_values():
    assert ch.tail(np.full(3, 0.5), 2) == pytest.approx(0.5)
    assert ch.tail(np.array([0.1, 0.2]), 1) == pytest.approx(1 - 0.9 * 0.8)
    assert ch.q_values([0.01, 0.04, 0.03, 0.5]) == pytest.approx([0.04, 0.16 / 3, 0.16 / 3, 0.5])


def test_a_price_jump_after_the_block_counts_and_one_before_does_not():
    days = pd.date_range("2019-01-01", "2026-12-20")
    rng = np.random.default_rng(1)
    price = pd.Series(100 * np.exp(np.cumsum(rng.normal(0, 0.002, len(days)))), index=days)
    block = 500
    end = pd.Timestamp(ch.block_day(block)) + pd.Timedelta(days=2)
    late, early = price.copy(), price.copy()
    late[late.index > end + pd.Timedelta(days=5)] *= 1.6
    early[early.index > end - pd.Timedelta(days=5)] *= 1.6
    hit, ask = ch.daily_moves(late, N, 1)["up"]
    assert hit[block] == 1
    hit, ask = ch.daily_moves(early, N, 1)["up"]
    assert not ask[block]


def test_rules_have_an_opened_source_and_no_numbers():
    rows = ch.rule_rows()
    assert len(rows) >= 10
    for r in rows:
        assert r["kind"] == "rule" and r["evidence_class"] == "hypothesis"
        assert r["times_seen"] is None and r["q_value"] is None and r["note"]
        source = r["sources"][0]
        assert source["url"].startswith("https://") and source["title"] and source["opened_on"]
    reached = {r["to"]["id"] for r in rows}
    assert all(r["trigger"] or r["from"]["id"] in reached for r in rows)


def event(title, status="developing"):
    return {"event_id": title[:8], "title": title, "status": status, "countries": ["IR"],
            "first_public": "2026-12-20T00:00:00+00:00"}


def begins(*events, chains=None):
    chains = chains or {"chains": ch.rule_rows(), "recent_starts": []}
    return ch.active(chains, {"events": list(events)}, {"pairs": []})


@pytest.mark.parametrize(("title", "node"), [
    ("Tanker hit by an unknown projectile off Saudi Arabia", "event:ship_attack"),
    ("Iran closes the Strait of Hormuz to all ships", "event:strait_closed"),
    ("US sets a 100% tariff on anthracite coal imports", "event:new_tariff"),
    ("China bans exports of gallium to the US", "event:mineral_export_ban"),
    ("India bans rice exports", "event:food_export_ban"),
    ("South Korea fights an oil spill after two tankers collide", None),
    ("EU and UK agree to avoid tariffs on electric cars", None),
    ("Iran reports four tankers damaged by mines near the Strait of Hormuz", "event:ship_attack"),
    ("Russia extends its freeze on grain export duties", None),
])
def test_headlines_start_the_right_rule(title, node):
    found = {a["chain"]["from"]["id"] for a in begins(event(title)) if a["step"] == 1}
    assert found == ({node} if node else set())


def test_steps_follow_and_old_events_do_not_start_anything():
    out = begins(event("Tankers attacked off Oman"))
    steps = {(a["step"], a["chain"]["to"]["id"]) for a in out}
    assert steps == {(1, "effect:shipping_cost"), (2, "effect:import_prices")}
    assert all(a["because"][0]["title"] == "Tankers attacked off Oman" for a in out)
    assert begins(event("Tankers attacked off Oman", "dormant")) == []


def test_a_learned_link_starts_from_a_recent_jump_only():
    link = {"from": "pair:IL-IR", "to": "series:brent:up", "family": "B daily", "times_seen": 10,
            "times_followed": 8, "base_rate": 0.1, "lift": 8.0, "check_lift": 5.0, "q": 0.01,
            "lag_days": 28.0}
    row = ch.learned_row(link)
    assert row["kind"] == "learned" and "Not a forecast" in row["note"] and len(row["sources"]) == 2
    chains = {"chains": [row], "recent_starts": []}
    assert begins(chains=chains) == []
    chains["recent_starts"] = [{"id": "pair:IL-IR", "name": "x", "from_day": "2026-12-20"}]
    assert begins(chains=chains)[0]["because"][0]["since"] == "2026-12-20"


def test_build_writes_the_file(tmp_path):
    (tmp_path / "relations").mkdir()
    (tmp_path / "site").mkdir()
    (tmp_path / "site" / "relations.json").write_text(json.dumps({"pairs": [{"id": "IL-IR"}]}))
    db = sqlite3.connect(tmp_path / "relations" / "gdelt_pairs.db")
    db.execute("CREATE TABLE day (day, status, stories)")
    db.execute("CREATE TABLE pair_day (day, a, b, conflict)")
    for i in range(80):
        day = ch.block_day(i).isoformat()
        db.execute("INSERT INTO day VALUES (?, 'ok', 5000)", (day,))
        db.execute("INSERT INTO pair_day VALUES (?, 'IRN', 'ISR', ?)", (day, 10))
    db.commit()
    db.close()
    ch.build(tmp_path)
    out = json.loads((tmp_path / "site" / "chains.json").read_text())
    assert out["recent_starts"] == [] and "Not a forecast" in out["note"]
    assert out["learned_links"] == sum(c["kind"] == "learned" for c in out["chains"])


def test_saved_links_all_held_in_the_check():
    saved = json.loads(Path(ch.LEARNED).read_text())
    assert all(x["holds"] and x["check_lift"] >= ch.MIN_LIFT for x in saved["links"])
