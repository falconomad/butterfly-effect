"""Checks made AFTER seeing the result (see study/RESULTS.md). They cannot turn a miss into a pass.

Shift test: move the whole calendar of episodes by a random number of sessions, wrapping round, so
that the spacing between episodes, and the overlap of their windows, stays as it really was.
"""

import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

from globalintel.study import FACTORS, WINDOWS, Panel, episodes

panel = Panel(Path(sys.argv[1]))
events = pd.read_csv("study/events.csv", dtype=str)
events = events[(events["direction"] != "neither") & (events["breadth"] == "broad")]
found = episodes(panel.days, events)
days = [d for d, way in zip(found["day"], found["directions"], strict=True) if way == {"tighten"}]
rng = np.random.default_rng(11)
out = {}
for model in FACTORS:
    for window in WINDOWS:
        s = panel.all_slopes(window, model)
        first, n = s.index[0], len(s)
        at = np.array([d - first for d in days if d in s.index])
        v = s.to_numpy()
        seen = v[at]
        shifts = np.arange(25, n - 25)
        null = np.array([v[(at + k) % n].mean() for k in shifts])
        years = np.array([panel.days[first + a].year for a in at])
        no_one = [np.delete(seen, i).mean() for i in range(len(seen))]
        apart = [a for i, a in enumerate(at) if i == 0 or a - at[i - 1] > 20]
        out[f"{model}/{window}"] = {
            "mean": seen.mean(), "p_shift": (1 + (null <= seen.mean()).sum()) / (1 + len(null)),
            "leave_one_out": [min(no_one), max(no_one)],
            "by_period": {k: [int(m.sum()), float(seen[m].mean())] for k, m in {
                "2016-2017": years < 2018, "2018-2019": (years > 2017) & (years < 2020),
                "2020-2021": (years > 2019) & (years < 2022), "2022-2024": years > 2021}.items()},
            "episodes_over_20_sessions_after_previous": [len(apart), float(v[apart].mean())],
        }
Path("study/followup.json").write_text(json.dumps(out, indent=1, default=float) + "\n")
print(json.dumps(out, indent=1, default=float))
