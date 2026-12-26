"""Conditional cases for live events, with numbers per stock. Method: docs/scenarios.md.

    python -m globalintel.scenarios        # writes DATA/site/scenarios.json and scenarios/*.json

A case says "if this happens, then these are the figures". It never says how likely it is.
"""

from __future__ import annotations

import argparse
import json
import re
from datetime import UTC, datetime
from pathlib import Path
from urllib.parse import urlsplit

from globalintel import impact as im
from globalintel.impact_page import dump, event_data, plain
from globalintel.impact_page import read_companies as page_companies

CASES = ("resolves", "continues", "escalates")
WORDS = {"resolves": "Resolves quickly", "continues": "Continues", "escalates": "Escalates"}
NEEDED = ("needs", "evidence_for", "invalidated_by", "horizon", "channels")
CHANCE = re.compile(r"\b(probab\w*|odds|chances? of|percent likely|% likely)\b", re.IGNORECASE)


def one_level(channel: dict, level: str) -> dict:
    """The channel with its low, central or high number as the only one."""
    out = dict(channel)
    for key in [k for k in channel if f"{k}_low" in channel or f"{k}_high" in channel]:
        out[key] = float(im.levels(channel, key)[im.LEVELS.index(level)])
        out.pop(f"{key}_low", None)
        out.pop(f"{key}_high", None)
    return out


def resolve(item: dict, shocks: Path, others: dict[str, dict]) -> list[dict]:
    """A channel, or a reference to those of an event file or of another case."""
    if "use" in item:
        found = json.loads((shocks / f"{item['use']}.json").read_text())["channels"]
        if "level" in item:
            found = [one_level(c, item["level"]) for c in found]
        return [c | item.get("set", {}) for c in found]
    if "case" in item:
        name, case = item["case"].split("/")
        held = next(c for c in others[name]["cases"] if c["id"] == case)
        return [c for part in held["channels"] for c in resolve(part, shocks, others)]
    return [item]


def check(scenario: dict) -> None:
    name = scenario["id"]
    if tuple(c["id"] for c in scenario["cases"]) != CASES:
        raise ValueError(f"{name}: the cases must be {', '.join(CASES)}")
    if not scenario["sources"] or not scenario["alternative_explanations"]:
        raise ValueError(f"{name}: sources and other explanations are needed")
    for case in scenario["cases"]:
        if not case["title"].startswith("If "):
            raise ValueError(f"{name}/{case['id']}: the title must start with 'If'")
        for key in NEEDED:
            if key not in case or (key != "channels" and not case[key]):
                raise ValueError(f"{name}/{case['id']}: {key} is missing")
    if found := CHANCE.search(json.dumps(scenario)):
        raise ValueError(f"{name}: no probabilities, found {found.group()!r}")


def read_scenarios(folder: Path, shocks: Path) -> list[dict]:
    held = {s["id"]: s for p in sorted(folder.glob("*.json")) if (s := json.loads(p.read_text()))}
    for scenario in held.values():
        check(scenario)
    ready = {}
    for name, scenario in held.items():
        ready[name] = [[c for part in case["channels"] for c in resolve(part, shocks, held)]
                       for case in scenario["cases"]]
    for name, scenario in held.items():
        for case, channels in zip(scenario["cases"], ready[name], strict=True):
            case["channels"] = channels
    return list(held.values())


def as_event(scenario: dict, case: dict) -> dict:
    """A case in the form of an event file, so that the engine and the page can use it."""
    return {"id": f"{scenario['id']}--{case['id']}", "title": case["title"], "status": "scenario",
            "summary": f"{scenario['title']}. {scenario['summary']}",
            "as_of": scenario["as_of"], "first_public": "", "sources": scenario["sources"],
            "assumptions": scenario["assumptions"] + case.get("assumptions", []),
            "channels": case["channels"]}


def record(item: dict, day: str) -> dict:
    host = (urlsplit(item["url"]).hostname or "").removeprefix("www.")
    official = host.endswith((".gov", ".europa.eu", "imf.org", "newyorkfed.org"))
    return {"url": item["url"], "publisher": host, "title": item["what it shows"],
            "published_at": None, "retrieved_at": f"{day}T00:00:00Z", "official": official,
            "language": "en"}


def top(frame, column: str, most: int = 10) -> list[list]:
    """The largest stocks of a case: ticker, low, central and high in $m."""
    names = [column.replace("central", x) for x in im.LEVELS]
    held = frame.assign(size=frame[column].abs()).query("size > 5e5")
    held = held.sort_values("size", ascending=False).head(most)
    return [[r["ticker"], *(plain(r[n] / 1e6) for n in names)] for r in held.to_dict("records")]


def build(t: im.Tables, firms: list, scenarios: list[dict], listed: dict, out: Path) -> list[dict]:
    folder, found = out / "scenarios", []
    folder.mkdir(parents=True, exist_ok=True)
    for scenario in scenarios:
        cases = []
        for case in scenario["cases"]:
            event = as_event(scenario, case)
            frame, _ = im.evaluate(t, event, firms)
            data = event_data(frame, event, listed, event["id"])
            if not case["channels"]:
                data["meaning"] = "The event does not happen, so there is nothing to count."
            (folder / f"{event['id']}.json").write_text(dump(data))
            cases.append({
                "id": case["id"], "kind": WORDS[case["id"]], "title": case["title"],
                "evidence_class": "scenario", "horizon": case["horizon"],
                "needs": case["needs"], "evidence_for": case["evidence_for"],
                "invalidated_by": case["invalidated_by"],
                "assumptions": case.get("assumptions", []),
                "channels": sorted({c["type"] for c in case["channels"]}),
                "file": f"scenarios/{event['id']}.json", "totals": data["totals"],
                "top_profit": top(frame, "profit_effect_central_usd"),
                "top_sales_at_risk": top(frame, "sales_at_risk_central_usd")})
        found.append({k: scenario[k] for k in (
            "id", "title", "summary", "impact_id", "as_of", "assumptions",
            "alternative_explanations")} | {
                "evidence_class": "scenario", "cases": cases,
                "sources": [record(s, scenario["as_of"]) for s in scenario["sources"]]})
    return found


def main() -> None:
    from globalintel.transmission import add_inputs, inputs

    parser = argparse.ArgumentParser()
    add_inputs(parser)
    parser.add_argument("--members", type=Path,
                        default=Path("/home/user/kgi-data/impact/members.csv"))
    args = parser.parse_args()
    t, firms = inputs(args)
    found = build(t, firms, read_scenarios(args.scenarios, args.shocks),
                  page_companies(args.members, args.accounts), args.out)
    (args.out / "scenarios.json").write_text(json.dumps(
        {"version": 1, "built_at": datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ"),
         "note": "Each case is conditional. We do not say how likely it is.",
         "unit": "millions of dollars", "scenarios": found},
        ensure_ascii=False, separators=(",", ":"), allow_nan=False))
    for s in found:
        for c in s["cases"]:
            print(s["id"], c["id"], c["totals"])


if __name__ == "__main__":
    main()
