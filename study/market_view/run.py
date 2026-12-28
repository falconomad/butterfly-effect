"""The tests of PLAN.md. Prints and writes results.json; holds no prices.

uv run python study/market_view/run.py
"""

import json
from pathlib import Path

import numpy as np
import pandas as pd

from globalintel import market_view as mv
from globalintel.market_view import shrink, slopes

KGI = Path("/home/user/kgi-data")
FUNDS = ["SPY", "XLB", "XLC", "XLE", "XLF", "XLI", "XLK", "XLP", "XLRE", "XLU", "XLV", "XLY"]
GROUPS = {"defence": ["LMT", "NOC", "GD", "RTX", "LHX", "HII"],
          "travel": ["CCL", "RCL", "NCLH", "DAL", "UAL", "LUV", "BKNG", "EXPE", "MAR", "HLT"]}
FIT, AHEAD = 250, 125
SPLIT = pd.Timestamp("2025-01-01")


def wide(path, first=None):
    t = pd.read_parquet(path, columns=["date", "ticker", "adj_close"])
    p = t.pivot(index="date", columns="ticker", values="adj_close").sort_index()
    p = p[p["SPY"].notna()]
    r = p.pct_change(fill_method=None)
    return r[r.index >= first] if first is not None else r


def factors(r):
    s = pd.read_parquet(KGI / "live/series.parquet")
    s = s.sort_values("received_at").drop_duplicates(["series_id", "date"], keep="last")
    s = s.assign(date=pd.to_datetime(s["date"])).pivot(index="date", columns="series_id",
                                                       values="value")
    wti = s["wti"].dropna().reindex(r.index)
    oil = wti.where(wti > 0).pct_change(fill_method=None)
    fix = pd.DataFrame({"eur": 1 / s["eurusd"], **{c: s["usd" + c] for c in
                       ("jpy", "gbp", "cad", "chf", "mxn")}}).dropna()
    dollar = (fix.shift(-1) / fix - 1).mean(axis=1)
    return {"market": r["SPY"], "oil": oil.where(oil.abs() < 0.25),
            "dollar": dollar.reindex(r.index),
            "long rates": s["ust_10y"].dropna().reindex(r.index).diff(),
            "fear": r[["XLP", "XLU", "XLV"]].mean(axis=1) - r[["XLK", "XLY"]].mean(axis=1)}


def ranks(a, b):
    ok = a.notna() & b.notna()
    return a[ok].rank().corr(b[ok].rank()) if ok.sum() > 50 else np.nan


def blocks(r, start):
    for i in range(start, len(r) - AHEAD + 1, AHEAD):
        fit, new = r.iloc[i - FIT:i], r.iloc[i:i + AHEAD]
        keep = [c for c in r.columns if c not in FUNDS and fit[c].notna().sum() >= 200
                and new[c].notna().sum() >= 100]
        yield fit, new, keep


def test(r, f, start, sector):
    out = {}
    names = list(f) + list(GROUPS)
    for name in names:
        stable, useful, beyond = [], [], []
        for fit, new, keep in blocks(r, start):
            m0, m1 = f["market"].loc[fit.index], f["market"].loc[new.index]
            bm, am, _ = slopes(fit[keep], m0)
            if name == "market":
                est, (later, _, _) = bm, slopes(new[keep], m1)
                move, left = m1, new[keep]
            else:
                y0 = fit[keep] - am - np.outer(m0, bm)
                y1 = new[keep] - am - np.outer(m1, bm)
                if name in GROUPS:
                    g = [t for t in GROUPS[name] if t in keep]
                    def own(y, g=g):
                        total = y[g].mean(axis=1)
                        return pd.DataFrame({c: y[[t for t in g if t != c]].mean(axis=1)
                                             if c in g else total for c in y})
                    x0, x1 = own(y0), own(y1)
                    move = y1[g].mean(axis=1)
                else:
                    raw0, raw1 = f[name].loc[fit.index], f[name].loc[new.index]
                    b, a, _ = slopes(raw0.to_frame("x"), m0)
                    x0 = raw0 - a["x"] - b["x"] * m0
                    x1 = raw1 - a["x"] - b["x"] * m1
                    move = x1
                est, _, _ = slopes(y0, x0)
                # cleaned again with the later slope, or a changed slope looks like a factor
                b1, a1, _ = slopes(new[keep], m1)
                later, _, _ = slopes(new[keep] - a1 - np.outer(m1, b1), x1)
                left = y1
            stable.append(ranks(est, later))
            size = move.abs().dropna()
            big = size[size >= size.quantile(0.8)].index
            sec = pd.Series({c: sector.get(c) for c in keep}).dropna()
            day, day2 = [], []
            for t in big:
                use = left.loc[t]
                if name in GROUPS:
                    use = use.drop([c for c in GROUPS[name] if c in use])
                sgn = np.sign(move[t])
                day.append(ranks(est.reindex(use.index) * sgn, use))
                u = use.reindex(sec.index)
                day2.append(ranks((est.reindex(sec.index) - est.reindex(sec.index).groupby(sec)
                                   .transform("mean")) * sgn, u - u.groupby(sec).transform("mean")))
            useful.append(np.nanmean(day))
            beyond.append(np.nanmean(day2))
        s, u, k = map(np.array, (stable, useful, beyond))
        n = len(u)
        out[name] = {"periods": n, "stable": s.mean(), "stable_share": (s >= 0.2).mean(),
                     "useful": u.mean(), "useful_share": (u > 0).mean(),
                     "useful_t": u.mean() / (u.std(ddof=1) / n**0.5) if n > 1 else None,
                     "beyond_sector": k.mean()}
    return out


def estimators(r, f, sector):
    err = {k: [] for k in ("120", "250", "250 vasicek", "250 sector", "60 half-life")}
    same, opposite = [], []
    for fit, new, keep in blocks(r, FIT + 1):
        m0, m1 = f["market"].loc[fit.index], f["market"].loc[new.index]
        y, (goal, _, _) = fit[keep], slopes(new[keep], m1)
        b, _, e = slopes(y, m0)
        sec = pd.Series({c: sector.get(c, "?") for c in keep})
        w = pd.Series(0.5 ** (np.arange(len(fit))[::-1] / 60), fit.index)
        dm = m0 - (w * m0).sum() / w.sum()
        dy = y - (y.mul(w, axis=0)).sum() / w.sum()
        got = {"120": slopes(y.iloc[-120:], m0.iloc[-120:])[0], "250": b,
               "250 vasicek": shrink(b, e, b.mean()),
               "250 sector": shrink(b, e, b.groupby(sec).transform("mean")),
               "60 half-life": dy.mul(w * dm, axis=0).sum() / (w * dm**2).sum()}
        for k, v in got.items():
            err[k].append(((v - goal) ** 2).mean())
        v = got["250 vasicek"]
        third = (v.rank(pct=True) * 3).apply(np.ceil)
        later = (goal.rank(pct=True) * 3).apply(np.ceil)
        same.append((third == later).mean())
        opposite.append(((third - later).abs() == 2).mean())
    return {"error": {k: np.mean(v) for k, v in err.items()}, "periods": len(same),
            "same_third": np.mean(same), "opposite_third": np.mean(opposite)}


def size_words(r):
    """How often ordinary days get each size word, judged only with the days before them."""
    seen, market = [], []
    for i in range(FIT, len(r)):
        old, day = r.iloc[:i], r.iloc[i]
        usual = mv.usual_days(old, old.index[-1].tz_localize("America/New_York"))
        got = mv.moves(pd.Series(1.0, day.index), 1 + day)
        base = got[mv.MARKET][0]
        market.append(mv.size_word(base, usual[mv.MARKET], 1))
        seen.append([mv.judge(v, base, usual[g], 1) for g, (v, _) in got.items()
                     if g != mv.MARKET and g in usual])
    flat = pd.Series([w for d in seen for w in d])
    return {"days": len(seen), "groups": flat.value_counts(normalize=True).to_dict(),
            "market": pd.Series(market).value_counts(normalize=True).to_dict(),
            "clear_groups_a_day": sum(d.count("clear") for d in seen) / len(seen),
            "days_with_a_clear_group": np.mean(["clear" in d for d in seen])}


def clean(x):
    if isinstance(x, dict):
        return {k: clean(v) for k, v in x.items()}
    return round(float(x), 4) if isinstance(x, float | np.floating) else x


def main():
    m = pd.read_csv(KGI / "impact/members.csv", keep_default_na=False)
    sector = dict(zip(m["Symbol"], m["GICS Sector"], strict=True))
    old = wide(KGI / "prices/daily.parquet")
    r = old.where(old.abs() < 0.6)
    f = factors(r)
    out = {"test_years": test(r, f, FIT + 1, sector), "market_estimators": estimators(r, f, sector)}
    # last check: the year before each cut-off may reach back into the fixed store
    new = wide(KGI / "prices_live/daily.parquet")
    both = pd.concat([old, new[new.index > old.index[-1]]])
    both = both.where(both.abs() < 0.6)
    start = int(both.index.searchsorted(SPLIT))
    out["last_check"] = test(both, factors(both), start, sector)
    out["passed"] = [k for k, a in out["test_years"].items() if a["stable"] >= 0.4
                     and a["stable_share"] >= 0.8 and a["useful"] >= 0.1
                     and a["useful_share"] >= 0.8 and a["useful_t"] >= 3
                     and out["last_check"][k]["stable"] >= 0.4
                     and out["last_check"][k]["useful"] >= 0.1]
    out["size_words"] = size_words(new.where(new.abs() < 0.6))
    out = clean(out)
    Path(__file__).with_name("results.json").write_text(json.dumps(out, indent=1) + "\n")
    for part in ("test_years", "last_check"):
        print(part)
        print(pd.DataFrame(out[part]).T.round(2).to_string())
    print(out["market_estimators"], out["passed"], out["size_words"])


if __name__ == "__main__":
    main()
