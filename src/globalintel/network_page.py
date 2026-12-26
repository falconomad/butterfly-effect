"""Builds the small dashboard: one page with a network of the events that reach a company.

    python -m globalintel.network_page --data DATA --out OUT

It only looks at DATA/site/scorecards.json, the same file that the API serves.
"""

from __future__ import annotations

import argparse
import json
import shutil
from collections import defaultdict
from pathlib import Path

from .health import DATA

HERE = Path(__file__).parent / "network"
PARTS = 24  # files with full cards, so that a phone loads one small file per company
MOST = 14   # companies shown per event


def tight(body: object) -> str:
    return json.dumps(body, ensure_ascii=False, separators=(",", ":"), allow_nan=False)


def small(driver: dict) -> dict:
    return {"id": driver["event_id"], "t": driver["title"], "k": driver["kind"],
            "up": driver["up"][1], "down": driver["down"][1], "path": driver["path"][1:],
            "why": driver["why"], "basis": driver["basis"], "sure": driver["confidence"],
            "part": driver["counted"]}


def build(data: Path, out: Path) -> dict:
    cards = json.loads((data / "site" / "scorecards.json").read_text(encoding="utf-8"))
    about = json.loads((data / "site" / "relations.json").read_text(encoding="utf-8")
                       ) if (data / "site" / "relations.json").exists() else {}
    if out.exists():
        shutil.rmtree(out / "cards", ignore_errors=True)
    (out / "cards").mkdir(parents=True, exist_ok=True)
    rows, parts, events = [], defaultdict(dict), {}
    for n, card in enumerate(sorted(cards["cards"], key=lambda c: c["ticker"])):
        rows.append([card["ticker"], card["name"], card["sector"], card["score"], n % PARTS])
        drivers = [small(d) for d in card["drivers"]]
        parts[n % PARTS][card["ticker"]] = {
            k: card[k] for k in ("score", "score_low", "score_high", "score_without_news",
                                 "change", "better_than_pct", "positive", "negative",
                                 "part_from_figures", "confidence", "drivers_total")} | {
            "drivers": drivers, "next": [{k: c[k] for k in ("title", "status", "score_if", "why")}
                                         for c in card["could_come_next"]]}
        for d in drivers:
            held = events.setdefault(d["id"], {"t": d["t"], "n": 0, "hit": []})
            held["n"] += 1
            held["hit"].append([card["ticker"], d["up"], d["down"], d["path"]])
    for event in events.values():
        event["hit"] = sorted(event["hit"], key=lambda h: (-max(h[1], h[2]), h[0]))[:MOST]
    for n, part in parts.items():
        (out / "cards" / f"{n}.json").write_text(tight(part), encoding="utf-8")
    (out / "start.json").write_text(tight({
        "at": cards["generated_at"], "compared_with": cards["compared_with"],
        "coverage": cards["coverage"], "companies": rows, "events": events,
        "countries": {c["iso2"]: c["name"] for c in about.get("countries", [])}}),
        encoding="utf-8")
    shutil.copy(HERE / "index.html", out / "index.html")
    return {"companies": len(rows), "events": len(events),
            "bytes": sum(p.stat().st_size for p in out.rglob("*") if p.is_file())}


def main() -> None:
    parser = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    parser.add_argument("--data", type=Path, default=DATA)
    parser.add_argument("--out", type=Path)
    args = parser.parse_args()
    print(json.dumps(build(args.data, args.out or args.data / "out" / "network")))


if __name__ == "__main__":
    main()
