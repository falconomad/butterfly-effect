"""Which events tend to follow which: links learned from history, and a few plain rules.

    python -m globalintel.chains build --data DIR     # writes DIR/site/chains.json

Learned links are counts of the past. They are not a forecast and do not show cause.
The method was fixed first in study/chains/PLAN.md.
"""

from __future__ import annotations

import argparse
import csv
import json
import re
import sqlite3
from datetime import date, timedelta
from pathlib import Path

import numpy as np
import pandas as pd

from .geopolitics import CODE, NAME
from .store import utcnow

START = date(2021, 1, 1)
BLOCK = 3  # days
AHEAD = 9  # blocks looked ahead, and quiet blocks needed before a start
PAST, MIN_PAST = 60, 40  # blocks behind a score
JUMP, MIN_STORIES = 2.0, 3
SPLIT = date(2025, 1, 1)  # learning before, check after
MIN_STARTS, MIN_CHECK = 8, 5
MIN_LIFT = 1.5
Q_LEARN, Q_CHECK, P_SHIFT = 0.05, 0.10, 0.01
FUELS = ["brent", "wti", "henry_hub", "diesel", "gasoline", "jet_fuel"]
MONTHLY = ["aluminium", "copper", "nickel", "tin", "zinc", "iron_ore", "gold", "silver", "platinum",
           "coal", "gas_europe", "lng_japan", "wheat", "maize", "rice", "soybeans", "palm_oil",
           "sugar", "coffee", "cocoa", "cotton", "beef", "rubber", "urea", "dap", "phosphate",
           "potash"]
NOTE = ("Counts of the past: how often one kind of news was followed by another. Not a forecast,"
        " and no proof that the first caused the second.")
DATA = Path(__file__).parents[2] / "data"
RULES, LEARNED = DATA / "chain_rules.csv", DATA / "chains_learned.json"
MECHANISMS = DATA / "mechanisms.csv"
GDELT_SOURCE = {"url": "https://data.gdeltproject.org/events/index.html",
                "publisher": "The GDELT Project", "title": "GDELT 1.0 event files"}
SERIES_SOURCE = {
    "fuel": {"url": "https://www.eia.gov/petroleum/", "publisher": "EIA", "title": "Fuel prices"},
    "ships": {"url": "https://portwatch.imf.org/", "publisher": "IMF PortWatch",
              "title": "Daily ship transits"},
    "monthly": {"url": "https://www.worldbank.org/en/research/commodity-markets",
                "publisher": "World Bank", "title": "Commodity prices (Pink Sheet)"}}


# ---------------------------------------------------------------- blocks and jumps

def day_block(day: str) -> int:
    return (date.fromisoformat(day) - START).days // BLOCK


def block_day(block: int) -> date:
    return START + timedelta(days=int(block) * BLOCK)


def read_loads(path: Path, tracked: list[str]) -> tuple[pd.DataFrame, np.ndarray]:
    """Conflict stories per block for the tracked pairs and all countries, and world stories."""
    db = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
    days = pd.read_sql("SELECT day, stories FROM day WHERE status='ok'", db)
    rows = pd.read_sql("SELECT day, a, b, conflict FROM pair_day WHERE conflict > 0", db)
    db.close()
    days["block"] = days["day"].map(day_block)
    world = days.groupby("block")["stories"].sum()
    world = world.reindex(range(world.index.max() + 1)).to_numpy(float)
    rows["block"] = rows["day"].map({d: day_block(d) for d in rows["day"].unique()})
    rows["a"], rows["b"] = rows["a"].map(CODE), rows["b"].map(CODE)
    both = rows.dropna(subset=["a", "b"])
    pair = both.assign(node=["-".join(sorted(x)) for x in zip(both["a"], both["b"], strict=True)])
    pair = pair[pair["node"].isin(set(tracked))].assign(node=lambda x: "pair:" + x["node"])
    country = pd.concat([rows[["block", side, "conflict"]].rename(columns={side: "node"})
                         for side in ("a", "b")]).dropna()
    country["node"] = "country:" + country["node"]
    table = pd.concat([pair, country]).pivot_table(
        index="block", columns="node", values="conflict", aggfunc="sum")
    return table.reindex(range(len(world))).fillna(0.0), world


def scores(count: np.ndarray, world: np.ndarray) -> np.ndarray:
    """Robust score of each block against the blocks before it. Only the past is used."""
    out = np.full(len(count), np.nan)
    seen = world > 0
    value = np.full(len(count), np.nan)
    value[seen] = np.log((count[seen] + 0.5) / world[seen])
    for t in range(MIN_PAST, len(count)):
        past = value[max(0, t - PAST):t]
        past = past[~np.isnan(past)]
        if not seen[t] or len(past) < MIN_PAST:
            continue
        middle = np.median(past)
        spread = 1.4826 * np.median(np.abs(past - middle))
        expected = np.exp(middle) * world[t]
        out[t] = (value[t] - middle) / max(spread, 0.3, 1 / np.sqrt(expected + 1))
    return out


def jumps(counts: pd.DataFrame, world: np.ndarray) -> pd.DataFrame:
    """1 where the conflict share clearly jumped, 0 where not, empty where it cannot be told."""
    z = pd.DataFrame({c: scores(counts[c].to_numpy(), world) for c in counts})
    pairs = [c for c in z if c.startswith("pair:")]
    common = z[pairs].median(axis=1)
    z = z.sub(common, axis=0)
    jump = ((z >= JUMP) & (counts.reset_index(drop=True) >= MIN_STORIES)).astype(float)
    return jump.where(z.notna())


def quiet_before(jump: np.ndarray) -> np.ndarray:
    """No jump in the nine blocks before. Fewer than 7 readable blocks count as unknown."""
    out = np.zeros(len(jump), bool)
    for t in range(AHEAD, len(jump)):
        past = jump[t - AHEAD:t]
        out[t] = np.isfinite(past).sum() >= 7 and not np.nansum(past)
    return out


def starts(jump: np.ndarray) -> np.ndarray:
    return quiet_before(jump) & (jump == 1)


def followed(jump: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """For each block: is there a jump in the nine after it, and how many blocks later."""
    hit, lag = np.full(len(jump), np.nan), np.full(len(jump), np.nan)
    for t in range(len(jump) - AHEAD):
        ahead = jump[t + 1:t + 1 + AHEAD]
        if np.isfinite(ahead).sum() < 7:
            continue
        where = np.flatnonzero(ahead == 1)
        hit[t] = len(where) > 0
        if len(where):
            lag[t] = where[0] + 1
    return hit, lag


def periods(n: int) -> tuple[np.ndarray, np.ndarray]:
    """Blocks to learn from and blocks for the check. No window crosses the split."""
    first = np.array([(block_day(t) - SPLIT).days for t in range(n)])
    return first + 28 < 0, first >= 0


# ---------------------------------------------------------------- outcomes of prices and ships

def daily_moves(values: pd.Series, n: int, smooth: int) -> dict[str, tuple]:
    """Clear rise and clear fall in the 28 days after each block, and where they can be asked."""
    full = values.reindex(pd.date_range(values.index.min(), values.index.max()))
    level = np.log(full.rolling(smooth, min_periods=4).mean().clip(lower=0.5) if smooth > 1
                   else full.where(full > 0).ffill(limit=6))
    change = level - level.shift(28)  # dated at its end
    past = change.shift(1).rolling(730, min_periods=365)
    high, low = past.quantile(0.9), past.quantile(0.1)
    ends = pd.DatetimeIndex([pd.Timestamp(block_day(t)) + pd.Timedelta(days=2) for t in range(n)])
    later = ends + pd.Timedelta(days=28)

    def at(s, when):
        return s.reindex(when).to_numpy(float)

    now, then, top, bottom = at(change, ends), at(change, later), at(high, ends), at(low, ends)
    known = np.isfinite(now) & np.isfinite(then) & np.isfinite(top)
    return {"up": (np.where(known, then > top, np.nan), known & (now <= top)),
            "down": (np.where(known, then < bottom, np.nan), known & (now >= bottom))}


def monthly_moves(values: pd.Series, n: int) -> dict[str, tuple]:
    """The month after the block's month against that month."""
    change = np.log(values).diff()
    past = change.shift(1).rolling(60, min_periods=36)
    months = pd.DatetimeIndex([pd.Timestamp(block_day(t)).replace(day=1) for t in range(n)])
    high = past.quantile(0.9).reindex(months).to_numpy()
    low = past.quantile(0.1).reindex(months).to_numpy()
    now = change.reindex(months).to_numpy()
    then = change.shift(-1).reindex(months).to_numpy()
    known = np.isfinite(now) & np.isfinite(then) & np.isfinite(high)
    return {"up": (np.where(known, then > high, np.nan), known & (now <= high)),
            "down": (np.where(known, then < low, np.nan), known & (now >= low))}


# ---------------------------------------------------------------- statistics

def tail(p: np.ndarray, hits: int) -> float:
    """Chance of at least `hits` successes when trial i succeeds with chance p[i]."""
    chance = np.zeros(len(p) + 1)
    chance[0] = 1.0
    for x in p:
        chance[1:] = chance[1:] * (1 - x) + chance[:-1] * x
        chance[0] *= 1 - x
    return float(min(1.0, chance[hits:].sum()))


def q_values(p: list[float]) -> np.ndarray:
    """Benjamini-Hochberg."""
    p = np.asarray(p, float)
    order = np.argsort(p)
    ranked = p[order] * len(p) / np.arange(1, len(p) + 1)
    out = np.empty(len(p))
    out[order] = np.minimum(1.0, np.minimum.accumulate(ranked[::-1])[::-1])
    return out


def shift_p(start: np.ndarray, hit: np.ndarray, ask: np.ndarray, part: np.ndarray) -> float:
    """Share of calendar shifts of the starts with a hit rate at least as high as the real one."""
    where = np.flatnonzero(part)
    s, y, a = start[where], np.nan_to_num(hit[where]), ask[where]
    n = len(s)
    base = y[a].mean()

    def excess(k):
        at = (np.flatnonzero(s) + k) % n
        at = at[a[at]]
        return y[at].sum() - len(at) * base

    real = excess(0)
    return (1 + sum(excess(k) >= real - 1e-9 for k in range(1, n))) / n


class Outcome:
    """One thing that may follow: a jump in a pair, or a clear move in a series."""

    def __init__(self, node, family, hit, ask, lag=None):
        self.node, self.family = node, family
        self.hit, self.ask = hit, ask & np.isfinite(hit)
        self.lag = lag


def base_rates(o: Outcome, part: np.ndarray, busy: np.ndarray, skip: int | None = None,
               after: np.ndarray | None = None) -> np.ndarray:
    """Expected share of hits per block, raised when the whole world is busy."""
    use = o.ask & part
    if not use.any():
        return np.full(len(part), np.nan)
    plain = o.hit[use].mean()
    if o.family == "A":  # share of the other pairs that jump in the same window
        return np.clip(plain * after / np.nanmean(after[use]), 0.0, 0.99)
    rate = np.full(len(part), plain)
    for group in (busy, ~busy):
        if (use & group).sum() >= 20:
            rate[group] = max(plain, o.hit[use & group].mean())
    return rate


class World:
    """Jumps, starts and outcomes on one calendar."""

    def __init__(self, jump: pd.DataFrame, outcomes: list[Outcome]) -> None:
        self.jump = jump
        self.n = len(jump)
        self.causes = {c: starts(jump[c].to_numpy()) for c in jump}
        pairs = [c for c in jump if c.startswith("pair:")]
        self.pairs = pairs
        hits = {}
        for c in pairs:
            hit, lag = followed(jump[c].to_numpy())
            ask = quiet_before(jump[c].to_numpy()) & (jump[c].to_numpy() == 0) & np.isfinite(hit)
            hits[c] = Outcome(c, "A", hit, ask, lag)
        self.outcomes = [*hits.values(), *outcomes]
        # how many pairs that were quiet jump in the window after each block
        self.asked = np.array([hits[c].ask for c in pairs]).astype(float)
        self.jumped = np.array([np.where(hits[c].ask, hits[c].hit, 0.0) for c in pairs])
        self.row = {c: i for i, c in enumerate(pairs)}
        self.breadth = jump[pairs].mean(axis=1).to_numpy()

    def after(self, *skip: str) -> np.ndarray:
        rows = [self.row[s] for s in skip if s in self.row]
        asked = self.asked.sum(axis=0) - self.asked[rows].sum(axis=0)
        jumped = self.jumped.sum(axis=0) - self.jumped[rows].sum(axis=0)
        return np.where(asked >= 10, jumped / np.maximum(asked, 1), np.nan)

    def test(self, cause: str, start: np.ndarray, o: Outcome, part: np.ndarray, least: int):
        """Counts of one link in one period, or None with too few starts."""
        at = start & o.ask & part
        if at.sum() < least:
            return None
        seen = self.breadth[part]
        busy = np.nan_to_num(self.breadth) >= np.nanquantile(seen, 0.75)
        after = self.after(cause, o.node) if o.family == "A" else None
        rate = base_rates(o, part, busy, after=after)
        at &= np.isfinite(rate)
        n, hits = int(at.sum()), int(o.hit[at].sum())
        if n < least:
            return None
        base = float(rate[at].mean())
        return {"from": cause, "to": o.node, "family": o.family, "times_seen": n,
                "times_followed": hits, "base_rate": base,
                "lift": hits / n / base if base > 0 else None, "p": tail(rate[at], hits),
                "lag": float(np.median(o.lag[at & (o.hit == 1)])) * BLOCK
                if o.lag is not None and hits else 28.0}


def same(cause: str, o: Outcome) -> bool:
    return cause == o.node or (o.family == "A" and not cause.startswith("pair:"))


def learn(world: World, part: np.ndarray, causes: dict | None = None) -> list[dict]:
    """All tests of the learning period with their q-values."""
    rows = []
    for cause, start in (causes or world.causes).items():
        if (start & part).sum() < MIN_STARTS:
            continue
        for o in world.outcomes:
            if not same(cause, o):
                row = world.test(cause, start, o, part, MIN_STARTS)
                if row:
                    rows.append(row)
    for family in {r["family"] for r in rows}:
        group = [r for r in rows if r["family"] == family]
        for r, q in zip(group, q_values([r["p"] for r in group]), strict=True):
            r["q"] = float(q)
    return rows


def select(world: World, rows: list[dict], part: np.ndarray, causes: dict | None = None):
    """Links that pass every hurdle of the learning period."""
    held, outcomes = [], {o.node: o for o in world.outcomes}
    for r in rows:
        if r["q"] <= Q_LEARN and (r["lift"] or 0) >= MIN_LIFT:
            o = outcomes[r["to"]]
            r["p_shift"] = shift_p((causes or world.causes)[r["from"]], o.hit, o.ask, part)
            if r["p_shift"] <= P_SHIFT:
                held.append(r)
    return held


def check(world: World, held: list[dict], part: np.ndarray) -> list[dict]:
    """The same counts in the later years, for the learned links only."""
    outcomes = {o.node: o for o in world.outcomes}
    for r in held:
        r["check"] = world.test(r["from"], world.causes[r["from"]], outcomes[r["to"]], part, 1)
    tested = [r for r in held if r["check"] and r["check"]["times_seen"] >= MIN_CHECK]
    for r, q in zip(tested, q_values([r["check"]["p"] for r in tested]) if tested else [],
                    strict=True):
        r["check"]["q"] = float(q)
        r["holds"] = bool(q <= Q_CHECK and (r["check"]["lift"] or 0) >= MIN_LIFT)
    return held


def shifted(world: World, part: np.ndarray, by: int) -> dict[str, np.ndarray]:
    """All starts moved around the calendar of the learning period together."""
    where = np.flatnonzero(part)
    out = {}
    for c, s in world.causes.items():
        moved = np.zeros(len(s), bool)
        moved[where] = np.roll(s[where], by)
        out[c] = moved
    return out


def spillover(world: World, part: np.ndarray) -> dict:
    """After a start in any pair: jumps in pairs that share a country, and in those that do not."""
    outcomes = {o.node: o for o in world.outcomes if o.family == "A"}
    result = {}
    cells: dict[str, dict] = {"shares a country": {}, "shares none": {}}
    for x in world.pairs:
        start = world.causes[x] & part
        for y in world.pairs:
            if x == y:
                continue
            o = outcomes[y]
            rate = base_rates(o, part, None, after=world.after(x, y))
            group = cells["shares a country" if set(x[5:].split("-")) & set(y[5:].split("-"))
                          else "shares none"]
            for t in np.flatnonzero(start & o.ask & np.isfinite(rate)):
                cell = group.setdefault(f"{block_day(t):%Y-%m}", [0, 0.0, 0.0])
                cell[0] += 1
                cell[1] += o.hit[t]
                cell[2] += rate[t]
    for name, months in cells.items():
        table = np.array(list(months.values()))
        excess = table[:, 1] - table[:, 2]
        t = excess.mean() / (excess.std(ddof=1) / np.sqrt(len(excess)))
        n, hits, expected = table.sum(axis=0)
        result[name] = {"cases": int(n), "followed": int(hits), "expected": round(expected, 1),
                        "lift": round(hits / expected, 3), "months": len(table),
                        "t": round(float(t), 2)}
    return result


# ---------------------------------------------------------------- reading the data

def tracked_pairs(data: Path) -> list[str]:
    shown = json.loads((data / "site" / "relations.json").read_text(encoding="utf-8"))
    return [p["id"] for p in shown["pairs"]]


def series_outcomes(path: Path, n: int) -> list[Outcome]:
    table = pd.read_parquet(path).sort_values("received_at", kind="stable")
    table = table.drop_duplicates(["series_id", "date"], keep="last")
    out = []
    for name, rows in table.groupby("series_id"):
        values = rows.set_index(pd.to_datetime(rows["date"]))["value"].sort_index()
        if name in FUELS:
            moves, family = daily_moves(values, n, 1), "B daily"
        elif name.startswith(("ships_", "tankers_")):
            moves, family = daily_moves(values, n, 7), "B daily"
        elif name in MONTHLY:
            moves, family = monthly_moves(values, n), "B monthly"
        else:
            continue
        out += [Outcome(f"series:{name}:{way}", family, hit, ask)
                for way, (hit, ask) in moves.items()]
    return out


def load_world(data: Path, with_series: bool = True) -> World:
    counts, world = read_loads(data / "relations" / "gdelt_pairs.db", tracked_pairs(data))
    jump = jumps(counts, world)
    extra = series_outcomes(data / "series.parquet", len(jump)) if with_series else []
    return World(jump, extra)


# ---------------------------------------------------------------- the file

def node_name(node: str) -> str:
    kind, rest = node.split(":", 1)
    if kind == "pair":
        a, b = rest.split("-")
        return f"More conflict news: {NAME[a]} and {NAME[b]}"
    if kind == "country":
        return f"More conflict news: {NAME[rest]}"
    name, way = rest.rsplit(":", 1)
    return f"{name.replace('_', ' ')} {way}"


def learned_row(link: dict) -> dict:
    sources = [GDELT_SOURCE]
    if link["family"] != "A":
        name = link["to"].split(":")[1]
        sources.append(SERIES_SOURCE["fuel" if name in FUELS else
                                     "monthly" if link["family"] == "B monthly" else "ships"])
    return {"from": {"id": link["from"], "name": node_name(link["from"])},
            "to": {"id": link["to"], "name": node_name(link["to"])}, "kind": "learned",
            "lag_days": link["lag_days"], "times_seen": link["times_seen"],
            "times_followed": link["times_followed"], "base_rate": link["base_rate"],
            "lift": link["lift"], "lift_in_check": link["check_lift"], "q_value": link["q"],
            "evidence_class": "statistical", "note": NOTE, "sources": sources}


def rule_rows(path: Path = RULES, mechanisms: Path = MECHANISMS) -> list[dict]:
    """Rules by hand. A rule that names a mechanism takes its finding and source from there."""
    with mechanisms.open(encoding="utf-8") as f:
        known = {r["mechanism"]: r for r in csv.DictReader(f)}
    out = []
    with path.open(encoding="utf-8") as f:
        for r in csv.DictReader(f):
            origin = known[r["mechanism"]] if r["mechanism"] else r
            out.append({
                "from": {"id": r["from_id"], "name": r["from_name"]},
                "to": {"id": r["to_id"], "name": r["to_name"]}, "kind": "rule",
                "lag_days": None, "times_seen": None, "times_followed": None, "base_rate": None,
                "lift": None, "lift_in_check": None, "q_value": None,
                "evidence_class": "hypothesis", "note": r["note"] or origin["finding"],
                "trigger": {"pattern": r["pattern"], "exclude": r["exclude"]} if r["pattern"]
                else None,
                "sources": [{"url": origin["source_url"], "title": origin["source_title"],
                             "publisher": origin["publisher"],
                             "official": origin["source_type"] == "official",
                             "opened_on": origin["opened_on"]}]})
    return out


def recent_starts(world: World) -> list[dict]:
    """Pairs and countries whose conflict news began to jump in the last 28 days of data."""
    first = world.n - 1 - AHEAD
    out = []
    for node, start in world.causes.items():
        out += [{"id": node, "name": node_name(node), "from_day": block_day(t).isoformat()}
                for t in np.flatnonzero(start) if t >= first]
    return sorted(out, key=lambda x: (x["from_day"], x["id"]), reverse=True)


def build(data: Path, learned: Path = LEARNED) -> dict:
    """Write site/chains.json: saved links, rules, and the jumps that are current."""
    saved = json.loads(learned.read_text(encoding="utf-8"))
    world = load_world(data, with_series=False)
    result = {
        "generated_at": utcnow(), "version": 1, "note": NOTE,
        "limits": "No link between two things was kept unless it held in later years that were not"
                  " used to find it. An empty list means that none did.",
        "study": {k: saved[k] for k in ("learned_on", "checked_on", "tests",
                                        "links_carried_over", "pattern")},
        "learned_links": len(saved["links"]),
        "chains": [learned_row(x) for x in saved["links"]] + rule_rows(),
        "recent_starts": recent_starts(world)}
    site = data / "site"
    site.mkdir(parents=True, exist_ok=True)
    temporary = site / "chains.json.tmp"
    temporary.write_text(json.dumps(result, ensure_ascii=False, separators=(",", ":")),
                         encoding="utf-8")
    temporary.replace(site / "chains.json")
    return result


def active(chains: dict, events_json: dict, relations_json: dict) -> list[dict]:
    """Chains that start from something current, and the steps that may come after.

    A rule starts when the headline of a live event fits its trigger. A learned link starts when its
    pair or country began to jump in the last 28 days. `step` 1 is direct, 2 follows from a step 1.
    """
    live = [e for e in events_json.get("events", []) if e["status"] not in ("dormant", "reversed")]
    status = {f"pair:{p['id']}": p["status"] for p in relations_json.get("pairs", [])}
    started = {s["id"]: s for s in chains["recent_starts"]}
    because: dict[str, list[dict]] = {}
    for chain in chains["chains"]:
        node = chain["from"]["id"]
        if node in because:
            continue
        found = []
        if chain["kind"] == "learned" and node in started:
            found = [{"type": "jump", "id": node, "title": started[node]["name"],
                      "since": started[node]["from_day"], "relation_status": status.get(node)}]
        elif chain.get("trigger"):
            fits, no = chain["trigger"]["pattern"], chain["trigger"]["exclude"]
            found = [{"type": "event", "id": e["event_id"], "title": e["title"],
                      "status": e["status"], "since": e["first_public"],
                      "countries": e["countries"]} for e in live
                     if re.search(fits, e["title"], re.IGNORECASE)
                     and not (no and re.search(no, e["title"], re.IGNORECASE))]
        if found:
            because[node] = found
    out, step, done = [], 1, set()
    while because:
        following: dict[str, list[dict]] = {}
        for i, chain in enumerate(chains["chains"]):
            node = chain["from"]["id"]
            if node in because and i not in done:
                done.add(i)
                out.append({"step": step, "chain": chain, "because": because[node]})
                held = following.setdefault(chain["to"]["id"], [])
                held += [b for b in because[node] if b not in held]
        because, step = following, step + 1
    return out


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("step", choices=["build"])
    parser.add_argument("--data", type=Path, default=Path("/home/user/kgi-data/live"))
    args = parser.parse_args()
    result = build(args.data)
    rules = len(result["chains"]) - result["learned_links"]
    print(f"{result['learned_links']} learned links, {rules} rules,"
          f" {len(result['recent_starts'])} jumps in the last 28 days")


if __name__ == "__main__":
    main()
