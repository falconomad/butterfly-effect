"""Does the test find something that is there? And can we say how much a company will move?

    python study/signals/control.py FOLDER       # writes control.json, no rule depends on it

Looked at after both rounds, so this is a check of the tool, not a sixth try.
"""

import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import run

folder = Path(sys.argv[1])
panel = pd.read_parquet(folder / "panel.parquet").sort_values(["date", "ticker"], ignore_index=True)
panel = panel[(panel["date"] >= "2015-01-01") & (panel["date"] < "2024-12-01")].reset_index(drop=True)
rng = np.random.default_rng(3)
true = run.ranked(panel, ["next21"])["next21"]
noise = pd.Series(rng.uniform(-1, 1, len(panel)))
out = {f"planted_{k}": run.measure(panel, true * k + noise) for k in (0.03, 0.05)}
size = (panel["next21"] - panel["beta"] * panel["spy21"]).abs()
month = pd.DataFrame({"date": panel["date"], "swing": panel["swing"], "size": size}).dropna().groupby("date")
ic = month.apply(lambda g: g["swing"].corr(g["size"], method="spearman"), include_groups=False)
each = month.apply(lambda g: pd.Series({
    "calm_fifth": g[g["swing"].rank(pct=True) <= 0.2]["size"].median(),
    "wild_fifth": g[g["swing"].rank(pct=True) > 0.8]["size"].median()}), include_groups=False).mean()
out["how_much_it_moves"] = {
    "months": len(ic), "rank_correlation": round(ic.mean(), 3), "t": round(ic.mean() / run.error(ic, 3), 1),
    "months_above_0": round(float((ic > 0).mean()), 2),
    "typical_move_calm_fifth_pct": round(each["calm_fifth"] * 100, 1),
    "typical_move_wild_fifth_pct": round(each["wild_fifth"] * 100, 1)}
Path(__file__).with_name("control.json").write_text(json.dumps(out, indent=1) + "\n")
print(json.dumps(out, indent=1))
