"""Writes down today's labels of way A, so that what happens next can judge them. Private: no page reads it.

    python study/signals/trial.py FOLDER         # adds one line to FOLDER/trial.jsonl, once per month
    python study/signals/trial.py FOLDER show    # counts and a few names
"""

import json
import sys
from datetime import UTC, datetime
from pathlib import Path

import numpy as np
import panel
import run


def main() -> None:
    folder = Path(sys.argv[1])
    book = folder / "trial.jsonl"
    held = [json.loads(line) for line in book.read_text().splitlines()] if book.exists() else []
    if "show" not in sys.argv:
        rows = panel.build(folder, final=False, today=True)
        day = rows["date"].max().date().isoformat()
        if any(h["day"][:7] == day[:7] for h in held):
            sys.exit(f"{day[:7]} is already written down")
        signal = run.plain(run.ranked(rows, run.SIGNS), rows["date"]).mean(axis=1)
        place = signal.rank(pct=True, method="first")
        label = np.where(place > 0.8, "buy", np.where(place <= 0.2, "sell", "hold"))
        entry = {"day": day, "written": datetime.now(UTC).isoformat(timespec="seconds"), "way": "A plain",
                 "state": "no proven edge", "labels": dict(zip(rows["ticker"], label.tolist(), strict=True)),
                 "signal": dict(zip(rows["ticker"], signal.round(4).tolist(), strict=True))}
        with book.open("a") as file:
            file.write(json.dumps(entry) + "\n")
        held.append(entry)
    for h in held:
        order = sorted(h["signal"], key=h["signal"].get)
        print(h["day"], len(order), "companies; most for buy:", order[::-1][:8], "most for sell:", order[:8])


if __name__ == "__main__":
    main()
