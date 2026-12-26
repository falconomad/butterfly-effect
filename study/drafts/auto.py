"""How safe is `drafts auto`? Three tests, results in auto.json.

    PYTHONPATH=src .venv/bin/python study/drafts/auto.py --drafts DATA/drafts [--old DIR] --home KGI

1. Every draft with numbers since January 2025, judged as if on the day, with no hand file to compare.
2. --old: 12 orders of 2018 and 2019 that the reading rules were never written or tried on. DIR holds
   drafts and texts made from the govinfo.gov copies that study/hypotheses/official_2018.py uses.
3. Planted faults: one thing in each accepted draft is changed (a rate, a country, a code, the start
   day). Every changed draft must be refused.
"""

import argparse
import copy
import json
from collections import Counter
from pathlib import Path

from globalintel import drafts, drafts_auto


def load(folder: Path) -> list[tuple[dict, dict]]:
    out = []
    for path in sorted(folder.glob("2*.json")):
        event = json.loads(path.read_text())
        event["as_of"] = event["first_public"]
        texts = {n: json.loads((folder / "text" / f"{n}.json").read_text())
                 for n in event["documents"]}
        out.append((event, texts))
    return out


def faults(event: dict) -> list[tuple[str, dict]]:
    """Copies of a draft with one fault each."""
    out = []

    def add(kind: str, change) -> None:
        bad = copy.deepcopy(event)
        change(bad)
        out.append((kind, bad))

    for n, channel in enumerate(event["channels"]):
        for rate in (channel["rate"] / 2, channel["rate"] + 0.05, 0.25 if channel["rate"] != 0.25 else 0.2):
            add("rate", lambda e, n=n, r=rate: e["channels"][n].update(rate=round(r, 6)))
        for other in {c["rate"] for c in event["channels"]} - {channel["rate"]}:
            add("rate of another country", lambda e, n=n, r=other: e["channels"][n].update(rate=r))
        add("country added", lambda e, n=n: e["channels"][n]["countries"].append("BR"))
        for code in channel["countries"]:
            if code != "*":
                add("country left out", lambda e, n=n, c=code: e["channels"][n]["countries"].remove(c))
        for code in channel["exclude_countries"]:
            add("exception left out",
                lambda e, n=n, c=code: e["channels"][n]["exclude_countries"].remove(c))
        if channel["hs"] != ["*"]:
            add("wrong code", lambda e, n=n: e["channels"][n].update(hs=["270112"]))
            add("code added", lambda e, n=n: e["channels"][n]["hs"].append("270112"))
        else:
            add("only one code", lambda e, n=n: e["channels"][n].update(hs=["270112"]))
        if len(event["channels"]) > 1:
            add("rate left out", lambda e, n=n: (e["channels"].pop(n), e["evidence"].pop(n)))
    for day in ("2025-01-01", "2027-02-01", None):
        add("start day", lambda e, d=day: e.update(effective=d))
    return out


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--drafts", type=Path, required=True)
    parser.add_argument("--old", type=Path)
    parser.add_argument("--home", type=Path, default=Path("/home/user/kgi-data"))
    args = parser.parse_args()
    engine = drafts.load_engine(args.home)

    def why(event: dict, texts: dict) -> tuple[list[str], list[str]]:
        return drafts.judge(event, texts, [], engine)["reasons"], drafts_auto.refusals(event, texts)

    result = {}
    accepted = []
    for name, folder in (("since_2025", args.drafts), ("unseen_2018_2019", args.old)):
        if not folder:
            continue
        every = load(folder)
        judged = [(e, t, *why(e, t)) for e, t in every if e["channels"]]
        good = [(e, t) for e, t, gate, strict in judged if not gate and not strict]
        accepted += good
        result[name] = {
            "drafts": len(every), "with_numbers": len(judged),
            "pass_the_check": [e["id"] for e, _, gate, _ in judged if not gate],
            "accepted_by_rule": [e["id"] for e, _ in good],
            "stopped_only_by_the_new_tests": {e["id"]: s for e, _, g, s in judged if s and not g}}
    planted, missed = Counter(), Counter()
    for event, texts in accepted:
        for kind, bad in faults(event):
            planted[kind] += 1
            gate, strict = why(bad, texts)
            if not gate and not strict:
                missed[kind] += 1
                print("MISSED", event["id"], kind)
    result["planted_faults"] = {"tried": dict(planted), "not_noticed": dict(missed)}
    (Path(__file__).parent / "auto.json").write_text(json.dumps(result, indent=1) + "\n")
    print(json.dumps(result, indent=1))


if __name__ == "__main__":
    main()
