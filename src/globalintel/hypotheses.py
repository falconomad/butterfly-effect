"""Questions about our numbers, tested by a plan that is fixed first. Method: docs/validation.md.

    python -m globalintel.hypotheses accounts --cutoff 2018-06-30 --out accounts.csv
    python -m globalintel.hypotheses panel      # margins of every company and year
    python -m globalintel.hypotheses register   # fixes the plans in the ledger, before any run
    python -m globalintel.hypotheses run        # runs every registered plan
    python -m globalintel.hypotheses page       # writes DATA/site/hypotheses.json

Each file in hypotheses/ is one question. A file with a `test` can be run. Its plan is hashed into
the ledger, and a plan that is not there, or was changed since, is refused. Results are kept apart
in hypotheses/results/, one list of runs per question, and no run is removed.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import math
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

import numpy as np
import pandas as pd

from globalintel import accounts

ROOT = Path(__file__).resolve().parents[2]
BASE = Path("/home/user/kgi-data")
STATUSES = ("proposed", "tested-supported", "tested-rejected", "inconclusive")
RETURNS_LOCKED_FROM = "2025-01-01"  # study/PLAN.md keeps later stock returns for one final look
ALPHA, DRAWS = 0.05, 5000

# ------------------------------------------------------------------ the few formulas we need


def _betacf(a: float, b: float, x: float) -> float:
    """Continued fraction of the incomplete beta function (Lentz's method)."""
    tiny = 1e-300
    c, d = 1.0, 1 / max(1 - (a + b) * x / (a + 1), tiny)
    h = d
    for m in range(1, 500):
        for step in (m * (b - m) * x / ((a + 2 * m - 1) * (a + 2 * m)),
                     -(a + m) * (a + b + m) * x / ((a + 2 * m) * (a + 2 * m + 1))):
            d = 1 + step * d
            d = 1 / (d if abs(d) > tiny else tiny)
            c = 1 + step / c
            c = c if abs(c) > tiny else tiny
            h *= d * c
        if abs(d * c - 1) < 1e-14:
            break
    return h


def beta_inc(a: float, b: float, x: float) -> float:
    """Regularised incomplete beta function."""
    if x <= 0 or x >= 1:
        return float(x >= 1)
    front = math.exp(math.lgamma(a + b) - math.lgamma(a) - math.lgamma(b)
                     + a * math.log(x) + b * math.log1p(-x))
    if x < (a + 1) / (a + b + 2):
        return front * _betacf(a, b, x) / a
    return 1 - front * _betacf(b, a, 1 - x) / b


def t_cdf(t: float, df: float) -> float:
    tail = beta_inc(df / 2, 0.5, df / (df + t * t)) / 2
    return tail if t < 0 else 1 - tail


def t_quantile(p: float, df: float) -> float:
    low, high = -1e3, 1e3
    for _ in range(100):
        middle = (low + high) / 2
        low, high = (middle, high) if t_cdf(middle, df) < p else (low, middle)
    return (low + high) / 2


def holm(p: dict[str, float]) -> dict[str, float]:
    """Holm's correction for several tests."""
    out, worst = {}, 0.0
    for n, key in enumerate(sorted(p, key=p.get)):
        worst = max(worst, min(1.0, (len(p) - n) * p[key]))
        out[key] = worst
    return out


def slope(y: np.ndarray, x: np.ndarray, controls: np.ndarray, groups: np.ndarray) -> dict:
    """Slope of y on x given controls (which hold the constant), with errors clustered by group."""
    q, _ = np.linalg.qr(controls)
    rank = np.linalg.matrix_rank(controls)
    if rank < controls.shape[1]:
        u, _, _ = np.linalg.svd(controls, full_matrices=False)
        q = u[:, :rank]
    xr, yr = x - q @ (q.T @ x), y - q @ (q.T @ y)
    sxx = float(xr @ xr)
    if sxx < 1e-12:
        raise ValueError("no variation left in the exposure after the controls")
    b = float(xr @ yr) / sxx
    e = yr - b * xr
    codes = np.unique(groups, return_inverse=True)[1]
    g, n, k = codes.max() + 1, len(y), rank + 1
    scores = np.bincount(codes, xr * e)
    fix = g / (g - 1) * (n - 1) / (n - k)
    se = math.sqrt(fix * float(scores @ scores)) / sxx
    return {"effect": b, "se": se, "df": int(g - 1), "n": n, "groups": int(g),
            "se_robust": math.sqrt(n / (n - k) * float((xr * e) @ (xr * e))) / sxx}


def shuffled(y, x, controls, blocks, draws: int = DRAWS, seed: int = 1) -> float:
    """Share of random exchanges of the exposure inside blocks with a slope at or below ours."""
    rng = np.random.default_rng(seed)
    u, s, _ = np.linalg.svd(controls, full_matrices=False)
    q = u[:, s > 1e-10 * s[0]]
    yr = y - q @ (q.T @ y)

    def fit(v):
        r = v - q @ (q.T @ v)
        return float(r @ yr) / float(r @ r)

    ours, places, below = fit(x), [np.flatnonzero(blocks == b) for b in np.unique(blocks)], 0
    for _ in range(draws):
        v = x.copy()
        for place in places:
            v[place] = x[rng.permutation(place)]
        below += fit(v) <= ours
    return (below + 1) / (draws + 1)


# ------------------------------------------------------------------ data


def fiscal_year(end: str) -> int:
    """Years that end from April to March after belong to the earlier calendar year."""
    return (date.fromisoformat(end) - timedelta(days=91)).year


def margins(member: dict, facts: dict) -> list[dict]:
    """Gross and operating margin per fiscal year, from the latest filing that gives the year."""
    out = []
    for end, tags in accounts.annual(facts).items():
        year = {t: v for t, (v, unit) in tags.items() if unit == "USD"}
        revenue = accounts.pick_revenue(year) if any(t in year for t in accounts.REVENUE) else None
        if not revenue or revenue[1] <= 0:
            continue
        if "GrossProfit" in year:
            cost = ("GrossProfit", revenue[1] - year["GrossProfit"])
        else:
            cost = accounts.pick_cost(year, revenue[1])
        if cost and accounts.why_no_cost(member, cost[0]):
            cost = None
        operating = accounts.pick_operating(year, revenue[1])
        out.append({
            "ticker": member["Symbol"], "fiscal_year": fiscal_year(end), "end": end,
            "revenue": revenue[1], "cost_tag": cost[0] if cost else "",
            "gross_margin": 100 * (1 - cost[1] / revenue[1]) if cost else np.nan,
            "operating_margin": 100 * operating[1] / revenue[1] if operating else np.nan,
        })
    return out


def from_cache(members: Path, cache: Path, work) -> list:
    out = []
    with members.open() as f:
        for member in csv.DictReader(f):
            cik = int(member["CIK"])
            cik = accounts.PREDECESSOR.get(cik, cik)
            paths = [cache / f"{kind}_{cik}.json" for kind in ("profile", "facts")]
            if all(p.exists() for p in paths):
                out.append(work(member, *(json.loads(p.read_bytes()) for p in paths)))
    return out


def exposure(path: Path, column: str = "profit_effect_central_pct_revenue", sign: float = -1
             ) -> pd.DataFrame:
    """Exposure per ticker from an impact CSV, or a what-if file (CSV, or JSON list of rows)."""
    if path.suffix == ".json":
        body = json.loads(path.read_text())
        if isinstance(body, dict):
            body = next(body[k] for k in ("companies", "stocks", "rows") if k in body)
        frame = pd.DataFrame(body)
    else:
        frame = pd.read_csv(path, keep_default_na=False, na_values=[""])
    return pd.DataFrame({"ticker": frame["ticker"], "exposure": sign * frame[column].astype(float)})


def change(panel: pd.DataFrame, variable: str, first: int, last: int, not_before: str = ""
           ) -> pd.DataFrame:
    """Change of a variable between two fiscal years, only where it is measured the same way."""
    panel = panel.sort_values("end").drop_duplicates(["ticker", "fiscal_year"], keep="last")
    a, b = (panel[panel["fiscal_year"] == y].set_index("ticker") for y in (first, last))
    both = a.add_suffix("_a").join(b.add_suffix("_b"), how="inner")
    if not_before:
        both = both[both["end_b"] >= not_before]
    if variable == "gross_margin":
        both = both[both["cost_tag_a"] == both["cost_tag_b"]]
    return pd.DataFrame({"outcome": both[f"{variable}_b"] - both[f"{variable}_a"],
                         "level": both[f"{variable}_a"],
                         "log_revenue": np.log(both["revenue_a"])}).dropna().reset_index()


# ------------------------------------------------------------------ the tests


def design(frame: pd.DataFrame, controls: list[str], fixed: str) -> np.ndarray:
    parts = [pd.get_dummies(frame[fixed], dtype=float)] if fixed else [
        pd.DataFrame({"one": 1.0}, index=frame.index)]
    parts += [(frame[c] - frame[c].mean()) / (frame[c].std() or 1) for c in controls]
    return np.column_stack([p.to_numpy() for p in parts])


def estimate(frame: pd.DataFrame, test: dict, draws: int = 0) -> dict:
    """frame needs: exposure, outcome, the controls, the fixed effect and the cluster column."""
    low, high = frame["outcome"].quantile([test.get("trim", 0.025), 1 - test.get("trim", 0.025)])
    y = frame["outcome"].clip(low, high).to_numpy(float)
    x = frame["exposure"].to_numpy(float)
    z = design(frame, test.get("controls", []), test.get("fixed_effects", ""))
    r = slope(y, x, z, frame[test["cluster"]].astype(str).to_numpy())
    wide = t_quantile(1 - ALPHA, r["df"])
    r |= {"p": t_cdf(r["effect"] / r["se"], r["df"]),
          "interval_90": [r["effect"] - wide * r["se"], r["effect"] + wide * r["se"]],
          "smallest_visible": -(wide + t_quantile(0.8, r["df"])) * r["se"]}
    if draws:
        blocks = frame[test["fixed_effects"]].astype(str).to_numpy()
        r["p_shuffled"] = shuffled(y, x, z, blocks, draws)
    return r


def company_frame(test: dict, panel: pd.DataFrame, members: pd.DataFrame, years: list[int],
                  not_before: str = "") -> pd.DataFrame:
    o = test["outcome"]
    if o["variable"] not in ("gross_margin", "operating_margin"):
        raise ValueError(f"unknown outcome {o['variable']!r}")
    out = change(panel, o["variable"], *years, not_before)
    e = test["exposure"]
    seen = exposure(BASE / e["file"], e.get("column", "profit_effect_central_pct_revenue"),
                    e.get("sign", -1))
    out = out.merge(seen, on="ticker").merge(members, on="ticker").dropna()
    return out[~out["sector"].isin(test.get("exclude_sectors", []))].reset_index(drop=True)


def cross_section(test: dict, draws: int = DRAWS) -> dict:
    """Does the outcome fall where our cost figure is high, inside the same sector?"""
    panel = pd.read_csv(BASE / "backtest/margins.csv", keep_default_na=False, na_values=[""])
    members = pd.read_csv(BASE / "impact/members.csv", keep_default_na=False).rename(columns={
        "Symbol": "ticker", "GICS Sector": "sector", "GICS Sub-Industry": "sub_industry"})
    members = members[["ticker", "sector", "sub_industry"]]
    o = test["outcome"]
    frame = company_frame(test, panel, members, [o["from"], o["to"]], o.get("not_before", ""))
    r = estimate(frame, test, draws)
    third = frame.groupby("sector")["exposure"].rank(pct=True)
    r["mean_change_highest_third"] = float(frame.loc[third > 2 / 3, "outcome"].mean())
    r["mean_change_lowest_third"] = float(frame.loc[third <= 1 / 3, "outcome"].mean())
    r["exposure_mean"] = float(frame["exposure"].mean())
    r["exposure_sd"] = float(frame["exposure"].std())
    r["placebo"] = [{"period": p} | {k: v for k, v in estimate(
        company_frame(test, panel, members, p), test).items() if k in ("effect", "se", "p", "n")}
        for p in test["placebo"]]
    r["sample"] = f"{r['n']} companies in {r['groups']} sub-industries"
    return r


def trade_frame(country: int, first: Path, last: Path, rates: pd.Series, minimum: float
                ) -> pd.DataFrame:
    """Per product: log change of US imports from a country less that from everywhere else."""
    sides = []
    for path in (first, last):
        raw = pd.read_csv(path, dtype={"k": str})
        raw = raw[raw["j"] == 842].assign(k=lambda d: d["k"].str.zfill(6))
        own = raw[raw["i"] == country].groupby("k")["v"].sum()
        # China is never part of "everywhere else": its own fall would leak into the comparison.
        rest = raw[~raw["i"].isin([country, 156])].groupby("k")["v"].sum()
        sides.append(pd.DataFrame({"own": own, "rest": rest}))
    a, b = sides
    both = a.add_suffix("_a").join(b.add_suffix("_b"), how="inner").dropna()
    both = both[(both > minimum).all(axis=1)]
    out = pd.DataFrame({"outcome": np.log(both["own_b"] / both["own_a"])
                        - np.log(both["rest_b"] / both["rest_a"]),
                        "log_size": np.log(both["own_a"])})
    out["exposure"] = rates.reindex(out.index).fillna(0.0)
    out["heading"], out["chapter"] = out.index.str[:4], out.index.str[:2]
    return out.reset_index()


def duty_rates(shock: Path, products: pd.Index, country: str = "CN") -> pd.Series:
    """Added duty on a country's goods per six-digit product, from a shock file."""
    from globalintel import impact

    grid = pd.DataFrame({"hs6": products, "country": country, "commodity": ""})
    total = np.zeros(len(grid))
    for c in json.loads(shock.read_text())["channels"]:
        if c["type"] == "import_duty" and "bea" not in c:
            total += c["rate"] * impact.covers(grid, c)
    return pd.Series(total, index=products)


def trade_volumes(test: dict, draws: int = DRAWS) -> dict:
    first, last = (BASE / p for p in test["outcome"]["files"])
    codes = pd.read_csv(first, dtype={"k": str})["k"].str.zfill(6).unique()
    rates = duty_rates(ROOT / test["exposure"]["shock"], pd.Index(sorted(codes)))
    frame = trade_frame(156, first, last, rates, test["minimum_usd_thousand"])
    r = estimate(frame, test, draws)
    r["mean_rate"] = float(frame["exposure"].mean())
    r["placebo"] = [{"country": name} | {k: v for k, v in estimate(
        trade_frame(code, first, last, rates, test["minimum_usd_thousand"]), test).items()
        if k in ("effect", "se", "p", "n")} for name, code in test["placebo_countries"].items()]
    r["sample"] = f"{r['n']} products in {r['groups']} headings"
    return r


def reported_costs(test: dict, draws: int = 0) -> dict:
    """Our cost against the cost that the company stated."""
    said = pd.read_csv(ROOT / "data/reported_costs.csv")
    rows = []
    for pick in test["pairs"]:
        found = said[(said["ticker"] == pick["ticker"]) & (said["said_on"] == pick["said_on"])
                     & said["period"].eq(pick["period"])]
        if len(found) != 1:
            raise ValueError(f"{pick}: {len(found)} rows in reported_costs.csv")
        row = found.iloc[0]
        ours = pd.read_csv(BASE / pick["file"]).set_index("ticker").loc[pick["ticker"]]
        values = [-ours[f"profit_effect_{n}_usd"] / 1e6 for n in ("low", "central", "high")]
        given = np.nanmean([row["amount_low"], row["amount_high"]]) / 1e6
        rows.append({"ticker": pick["ticker"], "reported_usd_m": given, "ours_low": values[0],
                     "ours_central": values[1], "ours_high": values[2],
                     "ratio": values[1] / given, "inside": bool(values[0] <= given <= values[2]),
                     "url": row["url"]})
    ratio = pd.Series([r["ratio"] for r in rows])
    return {"n": len(rows), "sample": f"{len(rows)} companies", "pairs": rows,
            "effect": float(ratio.median()), "within_2x": int(ratio.between(0.5, 2).sum()),
            "inside_range": int(sum(r["inside"] for r in rows))}


RUNNERS = {"cross_section": cross_section, "trade_volumes": trade_volumes,
           "reported_costs": reported_costs}


def verdict(test: dict, r: dict, adjusted: float | None) -> str:
    """The rule in every plan: written once, here, before the first run."""
    if test["kind"] == "reported_costs":
        share = r["within_2x"] / r["n"]
        if share < 1 / 3:
            return "tested-rejected"
        good = r["n"] >= test["minimum_companies"] and share >= 0.6
        return "tested-supported" if good else "inconclusive"
    beats = all(r["effect"] < p["effect"] for p in r["placebo"])
    if adjusted < ALPHA and r["p_shuffled"] < ALPHA and beats:
        return "tested-supported"
    if r["interval_90"][0] > test["reject_if_above"]:
        return "tested-rejected"
    return "inconclusive"


# ------------------------------------------------------------------ registry


def digest(plan: dict) -> str:
    return hashlib.sha256(json.dumps(plan, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


def read(folder: Path) -> list[dict]:
    out = [json.loads(p.read_text()) for p in sorted(folder.glob("*.json"))]
    for h in out:
        missing = {"id", "question", "claim", "about", "companies", "variables", "examples",
                   "controls", "would_reject", "sources"} - set(h)
        if missing:
            raise ValueError(f"{h.get('id')}: missing {sorted(missing)}")
        if h.get("known_status", "proposed") not in STATUSES:
            raise ValueError(f"{h['id']}: unknown status")
        guard(h)
    return out


def guard(h: dict) -> None:
    """Stock returns from 2025 on stay unread (study/PLAN.md)."""
    outcome = h.get("test", {}).get("outcome", {})
    if "return" in str(outcome.get("variable", "")) and (
            str(outcome.get("to", "9999")) >= RETURNS_LOCKED_FROM[:4]):
        raise ValueError(f"{h['id']}: stock returns from 2025 are kept for the China study")


def inputs(h: dict) -> dict[str, str]:
    """Hashes of the data files that a plan reads."""
    test, names = h["test"], set()
    if "file" in test.get("exposure", {}):
        names |= {test["exposure"]["file"], "backtest/margins.csv"}
    names |= set(test.get("outcome", {}).get("files", [])) | {p["file"] for p in test.get("pairs", [])}
    paths = {n: BASE / n for n in sorted(names)}
    if "shock" in test.get("exposure", {}):
        paths[test["exposure"]["shock"]] = ROOT / test["exposure"]["shock"]
    return {n: hashlib.sha256(p.read_bytes()).hexdigest() for n, p in paths.items() if p.exists()}


def run_all(folder: Path, registered: set[str], draws: int = DRAWS) -> dict[str, dict]:
    """Runs every plan that is in the ledger and adds the run to its result file."""
    plans = [h for h in read(folder) if "test" in h]
    for h in plans:
        if digest(h) not in registered:
            raise SystemExit(f"{h['id']}: this plan is not in the ledger. Use `register` first.")
    found = {h["id"]: RUNNERS[h["test"]["kind"]](h["test"], draws) for h in plans}
    adjusted = holm({k: r["p"] for k, r in found.items() if "p" in r})
    (folder / "results").mkdir(exist_ok=True)
    for h in plans:
        r = found[h["id"]]
        r |= {"p_corrected": adjusted.get(h["id"]), "tests_in_family": len(adjusted),
              "status": verdict(h["test"], r, adjusted.get(h["id"])), "plan_sha256": digest(h), "inputs": inputs(h),
              "run_at": now()}
        path = folder / "results" / f"{h['id']}.json"
        runs = json.loads(path.read_text()) if path.exists() else []
        path.write_text(json.dumps([*runs, r], indent=1, allow_nan=False) + "\n")
    return found


def now() -> str:
    return datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def page(folder: Path) -> dict:
    items = []
    for h in read(folder):
        path = folder / "results" / f"{h['id']}.json"
        runs = json.loads(path.read_text()) if path.exists() else []
        last = runs[-1] if runs else h.get("known_result")
        reading = ROOT / "study/hypotheses/readings.json"
        words = json.loads(reading.read_text()).get(h["id"], {}) if reading.exists() else {}
        items.append({k: v for k, v in h.items() if k not in ("known_status", "known_result")} | {
            "status": runs[-1]["status"] if runs else h.get("known_status", "proposed"),
            "result": last, "runs": len(runs), "evidence_class": "hypothesis",
            "verdict": words.get("verdict") or h.get("verdict", "Not tested yet."),
            "caveats": h.get("caveats", []) + words.get("caveats", [])})
    count = {s: sum(i["status"] == s for i in items) for s in STATUSES}
    return {"generated_at": now(), "count": count, "hypotheses": items,
            "rule": "Each test was fixed in writing before it was run. Rejected ones stay here."}


def main() -> None:
    from globalintel.ledger import DATA, Ledger

    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("command", choices=["accounts", "panel", "register", "run", "page"])
    parser.add_argument("--folder", type=Path, default=ROOT / "hypotheses")
    parser.add_argument("--data", type=Path, default=DATA)
    parser.add_argument("--members", type=Path, default=BASE / "impact/members.csv")
    parser.add_argument("--cache", type=Path, default=Path("/tmp/acc"),
                        help="SEC downloads made by globalintel.accounts")
    parser.add_argument("--cutoff", default="2018-06-30", help="use filings up to this day only")
    parser.add_argument("--out", type=Path)
    args = parser.parse_args()
    ledger = Ledger(args.data / "ledger.jsonl")
    if args.command == "accounts":
        rows = from_cache(args.members, args.cache,
                          lambda m, p, f: accounts.account(m, p, f, args.cutoff))
        pd.DataFrame(rows, columns=accounts.COLUMNS).to_csv(args.out, index=False)
        print(len(rows), "companies as known on", args.cutoff)
    elif args.command == "panel":
        found = from_cache(args.members, args.cache, lambda m, p, f: margins(m, f))
        rows = [row for company in found for row in company]
        out = args.out or BASE / "backtest/margins.csv"
        pd.DataFrame(rows).to_csv(out, index=False)
        print(len(rows), "company years")
    elif args.command == "register":
        have = ledger.plans()
        for h in read(args.folder):
            if "test" in h and digest(h) not in have:
                ledger.append("plan", {"id": h["id"], "sha256": digest(h), "plan": h,
                                       "inputs": inputs(h)})
                print("registered", h["id"])
    elif args.command == "run":
        for name, r in run_all(args.folder, ledger.plans()).items():
            print(name, json.dumps({k: v for k, v in r.items() if k != "pairs"}))
    if args.command in ("run", "page"):
        site = args.data / "site"
        site.mkdir(parents=True, exist_ok=True)
        (site / "hypotheses.json").write_text(
            json.dumps(page(args.folder), indent=1, ensure_ascii=False, allow_nan=False))


if __name__ == "__main__":
    main()
