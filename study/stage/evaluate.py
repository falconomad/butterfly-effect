"""How often is the stage of a measure right? python study/stage/evaluate.py [part]   part: tune or test"""

import json
import sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, "src")
from globalintel import stage  # noqa: E402

GROUP = {"proposed": "open", "announced": "open", "refused": "refused", "passed": "decided",
         "enacted": "decided", "in_force": "decided", "paused": "paused", "ended": "ended", None: "none"}
part = sys.argv[1] if len(sys.argv) > 1 else "tune"
rows = [json.loads(line) for line in Path(__file__).with_name("events.jsonl").open()]
rows = [r for r in rows if r["part"] == part]
seen = Counter()
for r in rows:
    got = stage.of_event(r["category"], r["titles"], r["title"])
    said = GROUP[got and got["stage"]]
    seen[r["label"], said] += 1
    if said != r["label"]:
        print(f"{r['n']:3} {r['label']:8} read as {said:8} {(got or {}).get('stage')} | {r['title'][:100]}")
right = sum(n for (a, b), n in seen.items() if a == b)
print(f"{part}: {right} of {len(rows)} right.",
      f"Open but read as decided: {seen['open', 'decided']} of {sum(n for (a, _), n in seen.items() if a == 'open')}.",
      f"No measure but read as decided: {seen['none', 'decided']} of {sum(n for (a, _), n in seen.items() if a == 'none')}.")
