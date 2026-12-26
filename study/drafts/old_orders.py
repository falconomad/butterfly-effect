"""Makes drafts from 12 duty orders of 2018 and 2019, for the test in auto.py.

    PYTHONPATH=src .venv/bin/python study/drafts/old_orders.py --texts KGI/backtest/official --out DIR

The reading rules were written on orders since January 2025. So these are orders that they never saw.
The texts are the govinfo.gov copies that study/hypotheses/official_2018.py uses. No network.
"""

import argparse
from datetime import date
from pathlib import Path
from types import SimpleNamespace

from globalintel import drafts

ALUMINUM, STEEL = (f"Adjusting Imports of {m} Into the United States" for m in ("Aluminum", "Steel"))
ACTION = "Notice of Action Pursuant to Section 301: China's Acts, Policies, and Practices"
CHANGE = "Notice of Modification of Section 301 Action: China's Acts, Policies, and Practices"
ORDERS = {  # number: day of print, title. The proclamations have a title of their own
    "2018-05477": ("2018-03-15", ALUMINUM), "2018-05478": ("2018-03-15", STEEL),
    "2018-12137": ("2018-06-05", ALUMINUM), "2018-12140": ("2018-06-05", STEEL),
    "2018-13248": ("2018-06-20", ACTION), "2018-17709": ("2018-08-16", ACTION),
    "2018-20610": ("2018-09-21", CHANGE), "2018-21303": ("2018-09-28", CHANGE),
    "2019-09681": ("2019-05-09", CHANGE), "2019-11002": ("2019-05-23", STEEL),
    "2019-17865": ("2019-08-20", CHANGE), "2019-18838": ("2019-08-30", CHANGE)}


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--texts", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()

    class FromDisk(drafts.Reader):
        def get(self, url: str) -> SimpleNamespace:
            path = args.texts / url.rsplit("/", 1)[1]
            pdf = path.suffix == ".pdf"
            return SimpleNamespace(text="" if pdf else path.read_text(errors="replace"),
                                   content=path.read_bytes() if pdf else b"")

    reader = FromDisk(args.out / "text")
    for number, (day, title) in ORDERS.items():
        record = {"document_number": number, "publication_date": day, "effective_on": None,
                  "type": "Presidential Document" if title.startswith("Adjusting") else "Notice",
                  "title": title, "abstract": "", "action": "", "dates": ""}
        doc = {"id": f"fr-{number}", "source": "federal_register", "title": title,
               "url": drafts.govinfo(day, number, "html"), "published": day, "received": day,
               "text": "", "abstract": "", "prints": [], "record": record}
        texts = [reader.read(doc)]
        draft = drafts.make([doc], texts, "tariff", date.fromisoformat(day))
        drafts.write(args.out / f"{number}.json", drafts.stamp(draft, texts, "test"))
        print(number, len(draft["channels"]), "channels", draft["effective"], title[:50])


if __name__ == "__main__":
    main()
