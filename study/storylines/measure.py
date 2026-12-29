"""How often the storylines are right, against labels made by hand. See docs/news.md, Storylines.

    python study/storylines/measure.py

december.csv: the week on which the rules were written. september.csv: a week that was grouped once,
after the rules were fixed. "?" marks events where a person cannot say either; they are left out.
"""

import csv
from itertools import combinations
from pathlib import Path

for week in ("december", "september"):
    with (Path(__file__).parent / f"{week}.csv").open(encoding="utf-8") as file:
        rows = [r for r in csv.DictReader(file) if r["label"] != "?"]
    both = right = wanted = 0
    for a, b in combinations(rows, 2):
        same, found = a["label"] == b["label"], a["storyline"] == b["storyline"]
        both, right, wanted = both + found, right + (found and same), wanted + same
    print(f"{week}: {len(rows)} events, {len({r['storyline'] for r in rows})} storylines,"
          f" {len({r['label'] for r in rows})} by hand. Of the pairs put together {right / both:.0%} belong"
          f" together. Of the pairs that belong together {right / wanted:.0%} were found.")
