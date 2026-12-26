"""Checks of study/replicate.py on synthetic prices only. No real return is computed here."""

import csv
import importlib.util
import json
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

spec = importlib.util.spec_from_file_location(
    "replicate", Path(__file__).parents[1] / "study/replicate.py"
)
rep = importlib.util.module_from_spec(spec)
spec.loader.exec_module(rep)

SESSIONS = pd.bdate_range("2015-01-02", "2018-12-31")
EVENT_DAYS = [300, 340, 390, 450, 520, 600, 660, 720, 800, 870, 930, 1000]


def write_world(root, planted=0.0, noise=0.01, seed=1, names=40):
    """Prices with known betas; planted = percent per 10 points, over sessions 0 and 1."""
    rng = np.random.default_rng(seed)
    n = len(SESSIONS)
    spy = rng.normal(0.0003, 0.01, n)
    xlk = spy + rng.normal(0, 0.005, n)
    share = np.linspace(0.02, 0.6, names)
    r = rng.normal(0, noise, (n, names))
    r += np.outer(spy, rng.uniform(0.6, 1.4, names)) + np.outer(xlk - spy, rng.uniform(0, 1, names))
    for d in EVENT_DAYS:
        r[d : d + 2] += planted / 100 * share * 10 / 2
    cols = {f"S{i:02}": r[:, i] for i in range(names)} | {"SPY": spy, "XLK": xlk}
    price = 100 * (1 + pd.DataFrame(cols, index=SESSIONS)).cumprod()
    long = price.rename_axis("date").reset_index()
    long = long.melt("date", var_name="ticker", value_name="adj_close")
    (root / "prices").mkdir()
    (root / "exposures").mkdir()
    long.to_parquet(root / "prices/daily.parquet")
    tickers = [f"S{i:02}" for i in range(names)]
    pd.DataFrame(
        {"ticker": tickers, "start": pd.Timestamp("2015-01-01"), "end": pd.Timestamp("2025-01-01")}
    ).to_parquet(root / "prices/members.parquet")
    rows = [
        (t, pd.Timestamp(f"{y}-02-10 22:00", tz="UTC"), "measured", s)
        for y in range(2015, 2019)
        for t, s in zip(tickers, share, strict=True)
    ]
    x = pd.DataFrame(rows, columns=["ticker", "accepted_at", "class", "china_share"])
    x.to_parquet(root / "exposures/exposures.parquet")
    return x


def run(root, rows):
    with open(root / "events.csv", "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["document", "direction", "breadth", "first_public"])
        w.writerows([i, *r] for i, r in enumerate(rows))
    args = ["--data", str(root), "--events", str(root / "events.csv"), "--out", str(root / "o")]
    rep.main(args)
    got = json.loads((root / "o").read_text())
    return {(r["set"], r["model"], r["window"]): r for r in got}


def planted_events():
    return [("tighten", "broad", str(SESSIONS[d].date())) for d in EVENT_DAYS]


def test_planted_effect_is_recovered(tmp_path):
    write_world(tmp_path, planted=-0.8, noise=0.004)
    got = run(tmp_path, planted_events())
    assert len(got) == 12
    for model in rep.MODELS:
        r = got["tighten_broad", model, "reaction"]
        assert r["episodes"] == 12
        assert r["mean_slope"] == pytest.approx(-0.8, abs=0.06)
        assert r["p_lower"] < 0.001
        assert list(r["per_episode"]) == [str(SESSIONS[d].date()) for d in EVENT_DAYS]
        assert got["tighten_broad", model, "after"]["mean_slope"] == pytest.approx(0, abs=0.2)
    assert got["ease_broad", "market", "reaction"]["mean_slope"] is None


def test_no_effect_gives_uniform_p_values(tmp_path):
    write_world(tmp_path)
    panel = rep.load(tmp_path)
    slope = rep.slopes(panel)
    rng = np.random.default_rng(5)
    ps = {w: [] for w in rep.WINDOWS}
    for i in range(300):
        days = np.sort(rng.choice(np.arange(280, 1020), 12, replace=False))
        events = [(int(d), "tighten", "broad") for d in days]
        for r in rep.study(panel["sessions"], slope, events, draws=400, seed=i):
            if r["set"] == "tighten_broad" and r["model"] == "market":
                ps[r["window"]].append(r["p_lower"])
    for p in ps.values():
        grid = np.linspace(0.05, 0.95, 19)
        gap = np.abs((np.array(p)[:, None] <= grid).mean(0) - grid).max()
        assert gap < 1.63 / np.sqrt(300) + 0.01  # Kolmogorov-Smirnov, 1% level


def test_slope_matches_plain_least_squares_with_missing_prices(tmp_path):
    write_world(tmp_path)
    panel = rep.load(tmp_path)
    y = panel["stocks"]
    d = 500
    y[d - 200 : d - 150, 3] = np.nan  # fewer days, still enough
    y[d - 250 : d - 130, 4] = np.nan  # 110 left: out
    y[d + 1, 5] = np.nan  # hole in the reaction window: out of that window
    y[d + 7, 6] = np.nan  # hole in the after window
    got = rep.slopes(panel, [d])
    for (model, window), (a, b) in ((k, rep.WINDOWS[k[1]]) for k in got):
        xs, cars = [], []
        for j in range(y.shape[1]):
            est, win = np.arange(d - 250, d - 20), np.arange(d + a, d + b + 1)
            f = np.column_stack(
                [np.ones(len(y))] + [panel["factors"][k] for k in rep.MODELS[model]]
            )
            est = est[np.isfinite(y[est, j])]
            if len(est) < 120 or np.isnan(y[win, j]).any():
                continue
            coef = np.linalg.lstsq(f[est], y[est, j], rcond=None)[0]
            xs.append(panel["shares"][d - 1, j] * 10)
            cars.append((y[win, j] - f[win] @ coef).sum() * 100)
        assert len(xs) == 38
        assert got[model, window][d] == pytest.approx(np.polyfit(xs, cars, 1)[0], abs=1e-9)


def test_newest_filing_decides_and_expires(tmp_path):
    x = write_world(tmp_path)
    late = pd.Timestamp("2017-06-14 20:00", tz="UTC")  # 16:00 in New York: not before that close
    new = pd.DataFrame(
        {
            "ticker": ["S01"],
            "accepted_at": [late],
            "class": ["not_disclosed"],
            "china_share": [np.nan],
        }
    )
    x = x[~((x.ticker == "S02") & (x.accepted_at.dt.year > 2015))]
    pd.concat([x, new]).to_parquet(tmp_path / "exposures/exposures.parquet")
    m = pd.read_parquet(tmp_path / "prices/members.parquet")
    m.loc[m.ticker == "S03", "end"] = pd.Timestamp("2017-03-01")
    m.to_parquet(tmp_path / "prices/members.parquet")
    p = rep.load(tmp_path)

    def known(name, day):
        row = np.searchsorted(p["sessions"], np.datetime64(day))
        return np.isfinite(p["shares"][row, p["names"].index(name)])

    assert known("S01", "2017-06-14") and not known("S01", "2017-06-15")
    assert known("S02", "2016-05-13") and not known("S02", "2016-05-16")  # 460 days: 15 May
    assert known("S03", "2017-02-28") and not known("S03", "2017-03-01")
    assert known("S01", "2018-03-01")


def test_symbols_follow_the_company():
    def day(s):
        return np.datetime64(s)

    end = day("2025-01-01")
    members = [
        ("META", day("2015-01-01"), day("2022-06-09"), "FB"),
        ("META", day("2022-06-09"), end, "META"),
        ("DD-201708", day("2015-01-01"), day("2017-09-01"), "DD"),
        ("DD", day("2017-09-01"), day("2019-06-03"), "DWDP"),
        ("DD", day("2019-06-03"), end, "DD"),
    ]
    rows = [
        (1, "FB", day("2016-01-28")),
        (2, "DD", day("2016-02-04")),
        (2, "DD", day("2020-02-14")),
        (3, "DWDP", day("2018-02-15")),
        (4, "NONE", day("2018-02-15")),
    ]
    assert rep.company_keys(rows, members) == {1: "META", 2: "DD-201708", 3: "DD"}


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("2017-06-14", "2017-06-14"),
        ("2017-06-17", "2017-06-19"),  # Saturday
        ("2017-06-14T16:00:00-04:00", "2017-06-14"),
        ("2017-06-14T16:01:00-04:00", "2017-06-15"),
        ("2017-06-14T20:30:00+00:00", "2017-06-15"),
        ("2017-01-13T21:00:00Z", "2017-01-13"),  # winter time
        ("2017-06-16T18:00:00-04:00", "2017-06-19"),
    ],
)
def test_day_zero(text, expected):
    days = SESSIONS.values.astype("datetime64[D]")
    assert str(days[rep.day_zero(text, days)]) == expected


def test_episodes_and_quiet_days():
    t, e, b, n = "tighten", "ease", "broad", "narrow"
    # 13 joins 10; 14 is 4 from the start, so it opens a new episode, which the easing at 16 spoils.
    events = [(10, t, b), (13, t, b), (14, t, b), (16, e, b), (30, t, b), (31, e, n), (40, e, b)]
    assert rep.episodes(events, t, {b}) == [10, 30]
    assert rep.episodes(events, t, {b, n}) == [10]
    assert rep.episodes(events, e, {b}) == [40]
    quiet = rep.quiet_days(events, 60)
    assert np.flatnonzero(quiet).tolist() == [*range(5), *range(22, 25), *range(46, 60)]


def test_random_sets_keep_the_number_per_year():
    years = np.repeat([2016, 2017], 50)
    values = np.where(years == 2016, 1.0, 5.0)
    chosen = [3, 60, 70, 80]
    args = (values, years, np.ones(100, bool), chosen, 200, np.random.default_rng(0))
    assert np.allclose(rep.random_means(*args), 4.0)
