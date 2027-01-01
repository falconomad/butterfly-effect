"""Writes down today's labels of way A, so that what happens next can judge them.

    python study/signals/trial.py FOLDER            # adds one line to FOLDER/trial.jsonl, once per month
    python study/signals/trial.py FOLDER show       # counts and a few names
    python study/signals/trial.py FOLDER export BY  # data/signals.json for the page. BY: a JSON file with
                                                    # name, role and holdings of the person who stands for it
"""

import json
import sys
from datetime import UTC, datetime
from pathlib import Path

import numpy as np
import panel
import run


def export(folder: Path, held: list[dict], by: dict) -> dict:
    """What the page shows: labels, the reasons, the tested rates and those of the last twelve months."""
    tested = json.loads(Path(__file__).with_name("results.json").read_text())["choice"]["A plain"]["21"]
    last = held[-1]
    book = {"day": last["day"], "written": last["written"], "state": last["state"], "by": by,
            "groups": list(run.GROUPS), "tested": {"from": "2015-01", "to": "2024-10"} | {k: tested[k] for k in (
                "months", "buy_beat_average", "all_beat_average", "sell_below_average", "all_below_average",
                "buy_less_sell_pct", "after_costs_pct")},
            "labels": {t.replace("-", "."): [label, last["groups"][t]] for t, label in last["labels"].items()},
            "before": {h["day"]: {t.replace("-", "."): v for t, v in h["labels"].items()} for h in held[-13:-1]}}
    Path("data/signals.json").write_text(json.dumps(book, separators=(",", ":")) + "\n")
    return book


def main() -> None:
    folder = Path(sys.argv[1])
    book = folder / "trial.jsonl"
    held = [json.loads(line) for line in book.read_text().splitlines()] if book.exists() else []
    if "export" in sys.argv:
        export(folder, held, json.loads(Path(sys.argv[3]).read_text()))
        return
    if "show" not in sys.argv:
        rows = panel.build(folder, final=False, today=True)
        day = rows["date"].max().date().isoformat()
        if any(h["day"][:7] == day[:7] for h in held):
            sys.exit(f"{day[:7]} is already written down")
        groups = run.plain(run.ranked(rows, run.SIGNS), rows["date"])
        signal = groups.mean(axis=1)
        place = signal.rank(pct=True, method="first")
        label = np.where(place > 0.8, "buy", np.where(place <= 0.2, "sell", "hold"))
        entry = {"day": day, "written": datetime.now(UTC).isoformat(timespec="seconds"), "way": "A plain",
                 "state": "no proven edge", "labels": dict(zip(rows["ticker"], label.tolist(), strict=True)),
                 "signal": dict(zip(rows["ticker"], signal.round(4).tolist(), strict=True)),
                 "groups": dict(zip(rows["ticker"], groups.round(2).to_numpy().tolist(), strict=True))}
        with book.open("a") as file:
            file.write(json.dumps(entry) + "\n")
        held.append(entry)
    for h in held:
        order = sorted(h["signal"], key=h["signal"].get)
        print(h["day"], len(order), "companies; most for buy:", order[::-1][:8], "most for sell:", order[:8])


if __name__ == "__main__":
    main()
