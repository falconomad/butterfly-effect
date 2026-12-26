"""Do the known turning points show, and does the measure beat counting articles?

    python study/relations/validate.py --data DIR      # writes results.json and hits.csv here
"""

import argparse
import csv
import json
from pathlib import Path

import numpy as np

from globalintel.geopolitics import FLAG, add_strain, database, monthly, pair_series

HERE = Path(__file__).parent


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--data", type=Path, default=Path("/home/user/kgi-data/live"))
    args = parser.parse_args()
    db = database(args.data)
    world, pairs = monthly(db)
    db.close()
    shown = json.loads((args.data / "site" / "relations.json").read_text())
    chosen = [p["id"] for p in shown["pairs"]]
    points = list(csv.DictReader((HERE / "turning_points.csv").open()))
    groups = dict(list(pairs.groupby("pair")))
    series = {p: add_strain(pair_series(groups[p], world))
              for p in sorted({*chosen, *(x["pair"] for x in points)})}

    def window(frame, i):
        """Signed scores of month i and the next one: strongest worse, strongest better, count."""
        part = frame.iloc[i:i + 2]
        return (part["strain"].max(), -part["strain"].min(), part["z_articles"].max(),
                part["z_attention"].max())

    # Every two-month window of every shown pair, as the background
    background = np.array([window(series[p], i) for p in chosen for i in range(len(series[p]) - 1)
                           if series[p]["strain"].iloc[i:i + 2].notna().all()])
    rows = []
    for x in points:
        s = series[x["pair"]]
        after = [i for i, m in enumerate(s.index) if m >= x["month"]]
        exact = x["month"] in s.index
        i = after[0]
        worse, better, count, attention = window(s, i)
        ours = worse if x["direction"] == "worse" else better
        column = 0 if x["direction"] == "worse" else 1
        own = np.array([window(s, k) for k in range(len(s) - 1) if s["strain"].iloc[k:k + 2]
                        .notna().all()])
        rows.append({**x, "score": round(float(ours), 1), "article_z": round(float(count), 1),
                     "attention_z": round(float(attention), 1), "hit": bool(ours >= FLAG), "article_hit": bool(count >= FLAG),
                     "rank_in_own_history": round(float((own[:, column] < ours).mean()), 2),
                     "article_rank": round(float((own[:, 2] < count).mean()), 2),
                     "month_has_data": exact,
                     "stories": int(s["stories"].iloc[i:i + 2].sum())})
    worse = [r for r in rows if r["direction"] == "worse"]
    either = np.maximum(background[:, 0], background[:, 1])

    def summary(part):
        return {"n": len(part), "hits": sum(r["hit"] for r in part),
                "article_hits": sum(r["article_hit"] for r in part),
                "median_rank": float(np.median([r["rank_in_own_history"] for r in part])),
                "article_median_rank": float(np.median([r["article_rank"] for r in part]))}

    # Second look, thought of after the first result: attention and any positive strain together
    both = np.where(background[:, 0] > 0, background[:, 3], -np.inf)
    budgets, second = {}, {}
    for budget in (0.02, 0.05, 0.10):
        cut = np.quantile(background[:, 0], 1 - budget)
        cut_articles = np.quantile(background[:, 2], 1 - budget)
        budgets[str(budget)] = {
            "threshold": round(float(cut), 2), "hits": int(sum(r["score"] >= cut for r in worse)),
            "article_threshold": round(float(cut_articles), 2),
            "article_hits": int(sum(r["article_z"] >= cut_articles for r in worse)), "n": len(worse)}
        cut_both = np.quantile(both, 1 - budget)
        second[str(budget)] = {"threshold": round(float(cut_both), 2), "n": len(worse), "hits": int(sum(
            r["attention_z"] >= cut_both and r["score"] > 0 for r in worse)),
            "hits_attention_alone": int(sum(r["attention_z"] >= np.quantile(
                background[:, 3], 1 - budget) for r in worse))}
    results = {
        "days": shown["gdelt"]["days_used"], "missing_days": len(shown["gdelt"]["missing_days"]),
        "all": summary(rows), "worse": summary(worse),
        "better": summary([r for r in rows if r["direction"] == "better"]),
        "background_windows": len(background),
        "background_flag_rate": {"worse": round(float((background[:, 0] >= FLAG).mean()), 3),
                                 "better": round(float((background[:, 1] >= FLAG).mean()), 3),
                                 "either": round(float((either >= FLAG).mean()), 3),
                                 "articles": round(float((background[:, 2] >= FLAG).mean()), 3)},
        "worse_hits_at_equal_flag_rate": budgets,
        "second_look_attention_with_positive_strain": second}
    (HERE / "results.json").write_text(json.dumps(results, indent=1) + "\n")
    with (HERE / "hits.csv").open("w", newline="") as f:
        out = csv.DictWriter(f, rows[0].keys(), lineterminator="\n")
        out.writeheader()
        out.writerows(rows)
    print(json.dumps(results, indent=1))
    for r in rows:
        print(f"{r['pair']} {r['month']} {r['direction']:6} {r['score']:6} hit={r['hit']!s:5} "
              f"rank={r['rank_in_own_history']:.2f} | articles {r['article_z']:5} "
              f"hit={r['article_hit']!s:5} rank={r['article_rank']:.2f} | {r['what']}")


if __name__ == "__main__":
    main()
