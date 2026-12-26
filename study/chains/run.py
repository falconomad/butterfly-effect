"""Learn links on 2021 to 2024, save them, then check them once on 2025 and 2026.

    python study/chains/run.py --data DIR     # writes strongest.csv, results.json and the links file
"""

import argparse
import csv
import json
from pathlib import Path

import numpy as np

from globalintel import chains as ch

HERE = Path(__file__).parent


def show(r: dict) -> dict:
    c = r.get("check") or {}
    return {"from": r["from"], "to": r["to"], "family": r["family"],
            "times_seen": r["times_seen"], "times_followed": r["times_followed"],
            "base_rate": round(r["base_rate"], 3), "lift": round(r["lift"] or 0, 2),
            "p": float(f"{r['p']:.3g}"), "q": round(r["q"], 4), "p_shift": r.get("p_shift"),
            "check_seen": c.get("times_seen"), "check_followed": c.get("times_followed"),
            "check_base_rate": round(c["base_rate"], 3) if c else None,
            "check_lift": round(c["lift"] or 0, 2) if c else None, "check_p": c.get("p"),
            "check_q": c.get("q"), "holds": r.get("holds", False), "lag_days": r["lag"]}


def write(path: Path, rows: list[dict]) -> None:
    with path.open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, list(rows[0]), lineterminator="\n")
        w.writeheader()
        w.writerows(rows)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--data", type=Path, default=Path("/home/user/kgi-data/live"))
    parser.add_argument("--no-check", action="store_true", help="stop before the later years")
    args = parser.parse_args()
    world = ch.load_world(args.data)
    shown = json.loads((args.data / "site" / "relations.json").read_text(encoding="utf-8"))
    last_day = shown["gdelt"]["last_day"]
    before, later = ch.periods(world.n)

    rows = ch.learn(world, before)
    held = ch.select(world, rows, before)
    families = {}
    for name in sorted({r["family"] for r in rows}):
        part = [r for r in rows if r["family"] == name]
        families[name] = {
            "tests": len(part), "smallest_q": round(min(r["q"] for r in part), 4),
            "p_under_0.05": sum(r["p"] <= 0.05 for r in part),
            "p_under_0.001": sum(r["p"] <= 0.001 for r in part),
            "q_ok": sum(r["q"] <= ch.Q_LEARN for r in part),
            "learned": sum(r["family"] == name for r in held)}
    # placebo: the same step on starts moved around the calendar
    placebo = []
    size = int(before.sum())
    for by in np.linspace(20, size - 20, 20).astype(int):
        causes = ch.shifted(world, before, int(by))
        fake = ch.learn(world, before, causes)
        kept = ch.select(world, fake, before, causes)
        placebo.append({"shift": int(by), "tests": len(fake), "learned": {
            f: sum(r["family"] == f for r in kept) for f in families},
            "p_under_0.001": {f: sum(r["family"] == f and r["p"] <= 0.001 for r in fake)
                              for f in families}})
    result = {"last_block": ch.block_day(world.n - 1).isoformat(),
              "causes_tested": len({r["from"] for r in rows}), "families": families,
              "placebo": placebo, "pattern": {"learning": ch.spillover(world, before)}}
    (HERE / "results.json").write_text(json.dumps(result, indent=1) + "\n")
    top = sorted(rows, key=lambda r: r["p"])[:60]
    write(HERE / "strongest.csv", [show(r) for r in held + [r for r in top if r not in held]])
    print(json.dumps({k: v for k, v in result.items() if k != "placebo"}, indent=1))
    print("placebo learned", [p["learned"] for p in placebo])
    if args.no_check:
        return

    ch.check(world, held, later)
    result["pattern"]["check"] = ch.spillover(world, later)
    result["links_checked"] = len(held)
    result["links_that_hold"] = sum(r.get("holds", False) for r in held)
    (HERE / "results.json").write_text(json.dumps(result, indent=1) + "\n")
    write(HERE / "strongest.csv", [show(r) for r in held + [r for r in top if r not in held]])
    kept = {"learned_on": "2021-01-01 to 2024-12-31",
            "checked_on": f"2025-01-01 to {last_day}",
            "tests": sum(f["tests"] for f in families.values()), "links_carried_over": len(held),
            "links": [show(r) for r in held if r.get("holds")],
            "not_confirmed": [show(r) for r in held if not r.get("holds")],
            "pattern": result["pattern"]}
    ch.LEARNED.write_text(json.dumps(kept, indent=1) + "\n")
    print(json.dumps(kept, indent=1))


if __name__ == "__main__":
    main()
