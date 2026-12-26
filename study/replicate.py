"""Second implementation of study/PLAN.md, written from the plan alone. See the plan for the why.

uv run python study/replicate.py --data /home/user/kgi-data --events study/events.csv --out FILE

It shares no code with the first implementation. Readings chosen where the plan leaves room are
marked "Reading:".
"""

import argparse
import csv
import json
from datetime import date, datetime, time
from pathlib import Path
from zoneinfo import ZoneInfo

import numpy as np
import pyarrow as pa
import pyarrow.compute as pc
import pyarrow.parquet as pq

NY = ZoneInfo("America/New_York")
UTC = ZoneInfo("UTC")
CLOSE = time(16)  # Reading: 16:00 on every session, half days included.
LAST = np.datetime64("2024-12-31")
MODELS = {"market": ["SPY"], "market_tech": ["SPY", "XLK"]}
WINDOWS = {"reaction": (0, 1), "after": (2, 20)}
SETS = {
    "tighten_broad": ("tighten", {"broad"}),
    "tighten_all": ("tighten", {"broad", "narrow"}),
    "ease_broad": ("ease", {"broad"}),
}
EST_FIRST, EST_LAST, EST_MIN = 250, 21, 120
MIN_COMPANIES, MAX_AGE_DAYS = 30, 460
JOIN, QUIET = 3, 5
# These took over a symbol that another member still had when they first filed under it.
TAKEN_OVER = {1699150: "IR", 1578845: "AGN", 896159: "CB"}


# --- inputs ------------------------------------------------------------------------------------


def company_keys(rows, members):
    """Price ticker for each filer (cik).

    The exposure file carries the symbol of the time (FB), prices the key (META). A filer belongs to
    the member that had its symbol when it first filed, else the next one to have it, else the last.
    So the old DuPont's filings never count for the new DuPont, which shares the symbol DD.
    """
    keys = {}
    for cik, symbol, accepted in sorted(rows, key=lambda r: r[2]):
        if cik in keys:
            continue
        day = np.datetime64(accepted, "D")
        spells = [m for m in members if m[3] == symbol] or [m for m in members if m[0] == symbol]
        if cik in TAKEN_OVER:
            keys[cik] = TAKEN_OVER[cik]
        elif spells:
            open_ = [m for m in spells if m[2] > day]
            pick = min(open_, key=lambda m: m[1]) if open_ else max(spells, key=lambda m: m[2])
            keys[cik] = pick[0]
    return keys


def load(data):
    data = Path(data)
    m = pq.read_table(data / "prices/members.parquet").to_pydict()
    listed = m.get("listed_as", m["ticker"])
    members = [
        (t, np.datetime64(a, "D"), np.datetime64(b, "D"), s)
        for t, a, b, s in zip(m["ticker"], m["start"], m["end"], listed, strict=True)
    ]

    x = pq.read_table(data / "exposures/exposures.parquet").to_pydict()
    ciks = x.get("cik", x["ticker"])
    accepted = [np.datetime64(a.astimezone(UTC).replace(tzinfo=None)) for a in x["accepted_at"]]
    keys = company_keys(list(zip(ciks, x["ticker"], accepted, strict=True)), members)
    filings = {}
    for cik, when, kind, share in zip(ciks, accepted, x["class"], x["china_share"], strict=True):
        if cik in keys:
            value = float(share) if kind == "measured" else np.nan
            filings.setdefault(keys[cik], []).append((when, value))
    filings = {k: sorted(v) for k, v in filings.items() if np.isfinite([s for _, s in v]).any()}

    p = pq.read_table(data / "prices/daily.parquet", columns=["date", "ticker", "adj_close"])
    names = sorted(filings)
    factors = ["SPY", "XLK"]
    p = p.filter(pc.is_in(p["ticker"], pa.array(names + factors)))
    days = p["date"].to_numpy().astype("datetime64[D]")
    ticker = p["ticker"].to_numpy(zero_copy_only=False).astype(str)
    price = p["adj_close"].to_numpy()
    keep = days <= LAST
    days, ticker, price = days[keep], ticker[keep], price[keep]
    sessions = np.unique(days[ticker == "SPY"])
    order = np.array(sorted(names + factors))
    row, col = np.searchsorted(sessions, days), np.searchsorted(order, ticker)
    ok = row < len(sessions)
    ok[ok] = sessions[row[ok]] == days[ok]
    grid = np.full((len(sessions), len(order)), np.nan)
    grid[row[ok], col[ok]] = price[ok]
    returns = np.full_like(grid, np.nan)
    # Reading: simple returns; a return needs a price on both neighbouring sessions.
    returns[1:] = grid[1:] / grid[:-1] - 1
    at = {n: i for i, n in enumerate(order)}
    return {
        "sessions": sessions,
        "names": names,
        "stocks": returns[:, [at[n] for n in names]],
        "factors": {f: returns[:, at[f]] for f in factors},
        "shares": share_grid(sessions, names, members, filings),
    }


def close_utc(day):
    local = datetime.combine(day.astype(object), CLOSE, NY)
    return np.datetime64(local.astimezone(UTC).replace(tzinfo=None))


def share_grid(sessions, names, members, filings):
    """China share known at each session's close; NaN for non-members and companies without one."""
    closes = np.array([close_utc(s) for s in sessions])
    out = np.full((len(sessions), len(names)), np.nan)
    for j, name in enumerate(names):
        when = np.array([w for w, _ in filings[name]])
        value = np.array([v for _, v in filings[name]])
        newest = np.searchsorted(when, closes, side="left") - 1  # accepted strictly before
        has = newest >= 0
        # Reading: age runs from acceptance to the close.
        has &= closes - when[newest] <= np.timedelta64(MAX_AGE_DAYS, "D")
        member = np.zeros(len(sessions), bool)
        for ticker, start, end, _ in members:
            if ticker == name:
                member |= (start <= sessions) & (sessions < end)
        use = has & member
        out[use, j] = value[newest[use]]
    return out


# --- slopes ------------------------------------------------------------------------------------


def abnormal(y, fs, est):
    """Actual minus predicted returns, by the normal equations with an intercept (Cramer's rule).

    y: sessions x companies, fs: list of one or two factor columns, est: number of leading rows
    that form the estimation window. Returns the rest; NaN where fewer than EST_MIN returns exist.
    """
    ok = np.isfinite(y[:est])
    for f in fs:
        ok &= np.isfinite(f[:est, None])
    n = ok.sum(0)
    count = np.where(n >= EST_MIN, n, np.nan)

    def centre(v):
        v = np.where(ok, v, 0.0)
        mean = v.sum(0) / count
        return np.where(ok, v - mean, 0.0), mean

    yc, ym = centre(y[:est])
    parts = [centre(np.broadcast_to(f[:est, None], ok.shape)) for f in fs]
    a, am = parts[0]
    saa, say = (a * a).sum(0), (a * yc).sum(0)
    if len(fs) == 1:
        return y[est:] - ym - (say / saa) * (fs[0][est:, None] - am)
    b, bm = parts[1]
    sbb, sab, sby = (b * b).sum(0), (a * b).sum(0), (b * yc).sum(0)
    det = saa * sbb - sab**2
    ba, bb = (say * sbb - sby * sab) / det, (sby * saa - say * sab) / det
    return y[est:] - ym - ba * (fs[0][est:, None] - am) - bb * (fs[1][est:, None] - bm)


def slopes(panel, days=None):
    """{(model, window): slope for each session taken as day 0}; NaN where it cannot be measured.

    Percent per 10 points of share. `days` limits the work to some session numbers.
    """
    total = len(panel["sessions"])
    out = {(m, w): np.full(total, np.nan) for m in MODELS for w in WINDOWS}
    for d in range(1, total) if days is None else days:
        share = panel["shares"][d - 1]
        who = np.flatnonzero(np.isfinite(share))
        first, end = max(d - EST_FIRST, 0), d - EST_LAST + 1
        if len(who) < MIN_COMPANIES or end - first < EST_MIN:
            continue
        rows = np.r_[first:end, d : min(d + 21, total)]
        y = panel["stocks"][np.ix_(rows, who)]
        for model, factors in MODELS.items():
            ar = abnormal(y, [panel["factors"][f][rows] for f in factors], end - first)
            for window, (a, b) in WINDOWS.items():
                if d + b >= total:
                    continue
                # Reading: a company needs every return of the window.
                total_ar = ar[a : b + 1].sum(0)
                good = np.isfinite(total_ar)
                if good.sum() < MIN_COMPANIES:
                    continue
                x = share[who][good] * 10
                x = x - x.mean()
                out[model, window][d] = 100 * (x @ total_ar[good]) / (x @ x)
    return out


# --- events and test ---------------------------------------------------------------------------


def day_zero(text, sessions):
    """Session number of the first close at which the news could trade."""
    text = text.strip()
    if len(text) == 10:
        day, late = date.fromisoformat(text), False
    else:
        when = datetime.fromisoformat(text)
        if when.tzinfo is None:
            raise ValueError(f"time without offset: {text}")
        when = when.astimezone(NY)
        # Reading: exactly 16:00:00 still counts for the same session.
        day, late = when.date(), when.time() > CLOSE
    return int(np.searchsorted(sessions, np.datetime64(day), side="right" if late else "left"))


def read_events(path, sessions):
    """[(session number, direction, breadth)] for tightening and easing events, in order."""
    out = []
    with open(path, newline="") as f:
        for r in csv.DictReader(f):
            if r["direction"] not in ("tighten", "ease", "neither"):
                raise ValueError(f"direction {r['direction']!r} in {r['document']}")
            if r["direction"] == "neither":
                continue
            if r["breadth"] not in ("broad", "narrow"):
                raise ValueError(f"breadth {r['breadth']!r} in {r['document']}")
            d = day_zero(r["first_public"], sessions)
            if d < len(sessions):
                out.append((d, r["direction"], r["breadth"]))
            else:
                print(f"left out, after the last session: {r['document']}")
    return sorted(out)


def episodes(events, direction, breadths):
    """Day 0 of each episode that has only this direction. Joining counts from the first event."""
    groups = []
    for d, way, breadth in events:
        if breadth not in breadths:
            continue
        if groups and d - groups[-1][0] <= JOIN:
            groups[-1][1].add(way)
        else:
            groups.append((d, {way}))
    return [d for d, ways in groups if ways == {direction}]


def quiet_days(events, total):
    far = np.ones(total, bool)
    for d, _, _ in events:  # Reading: broad and narrow, measured from each event's own day 0.
        far[max(d - QUIET, 0) : d + QUIET + 1] = False
    return far


def random_means(values, years, quiet, chosen, draws, rng):
    """Mean slope of `draws` sets of quiet days with the same number per year as `chosen`.

    Without replacement within a set. None if a year has too few quiet days.
    """
    total = np.zeros(draws)
    for year in np.unique(years[chosen]):
        k = int((years[chosen] == year).sum())
        pool = values[quiet & (years == year) & np.isfinite(values)]
        if len(pool) < k:
            return None
        pick = np.argpartition(rng.random((draws, len(pool))), k - 1, axis=1)[:, :k]
        total += pool[pick].sum(1)
    return total / len(chosen)


def study(sessions, slope, events, draws=10_000, seed=20261226):
    years = sessions.astype("datetime64[Y]").astype(int) + 1970
    quiet = quiet_days(events, len(sessions))
    rng = np.random.default_rng(seed)
    out = []
    for name, (direction, breadths) in SETS.items():
        starts = episodes(events, direction, breadths)
        for (model, window), values in slope.items():
            used = [d for d in starts if np.isfinite(values[d])]
            mean = p = None
            if used:
                mean = float(values[used].mean())
                drawn = random_means(values, years, quiet, used, draws, rng)
                p = None if drawn is None else float((drawn <= mean).mean())
            out.append(
                {
                    "set": name,
                    "model": model,
                    "window": window,
                    "episodes": len(used),
                    "mean_slope": mean,
                    "p_lower": p,
                    "per_episode": {str(sessions[d]): float(values[d]) for d in used},
                }
            )
    return out


def main(argv=None):
    a = argparse.ArgumentParser(description=__doc__)
    a.add_argument("--data", default="/home/user/kgi-data")
    a.add_argument("--events", required=True)
    a.add_argument("--out", required=True)
    a = a.parse_args(argv)
    panel = load(a.data)
    events = read_events(a.events, panel["sessions"])
    result = study(panel["sessions"], slopes(panel), events)
    Path(a.out).write_text(json.dumps(result, indent=1) + "\n")


if __name__ == "__main__":
    main()
