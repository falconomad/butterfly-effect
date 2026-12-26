"""The 60 other documents of the precision test: drawn once, then only the decision is refreshed.

    PYTHONPATH=src .venv/bin/python study/drafts/sample.py

They were drawn on 26 December 2026 with random.Random(20261226) from all documents since
2025-01-20 that no hand-written file rests on. The column `judged` was filled by one reader
(Claude) from the titles, and from the text or abstract for the documents that got a draft. It says
whether the document itself sets, changes, ends or proposes a duty, an export limit, a sanctions
programme or a trade agreement. Notices that only name people or firms count as "no".
"""

import csv
from pathlib import Path

from globalintel import drafts


def main():
    path = Path(__file__).parent / "sample60.csv"
    with path.open(newline="") as file:
        rows = list(csv.DictReader(file))
    docs = {d["id"]: d for d in drafts.documents(Path("/home/user/kgi-data/events.db"),
                                                 "2025-01-20")}
    for row in rows:
        row["decision"] = drafts.decide(docs[row["document"]])[1]
    with path.open("w", newline="") as file:
        out = csv.DictWriter(file, list(rows[0]))
        out.writeheader()
        out.writerows(rows)
    for decision in ("draft", "watch", "ignore"):
        group = [r["judged"] for r in rows if r["decision"] == decision]
        print(decision, len(group), "documents,", group.count("yes"), "about a real measure")


if __name__ == "__main__":
    main()
