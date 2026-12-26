"""Command line: python -m globalintel.cli backfill|daily --db FILE"""

from __future__ import annotations

import argparse
from datetime import date, timedelta

from .http import Client
from .page import write_page
from .sources import federal_register as fr
from .sources import ofac, screening_list, white_house
from .store import Store

AGENCY = "conditions[agencies][]"
FEDERAL_REGISTER = {
    "fr_bis": [(AGENCY, "industry-and-security-bureau")],
    "fr_ofac": [(AGENCY, "foreign-assets-control-office")],
    "fr_ustr": [(AGENCY, "trade-representative-office-of-united-states")],
    "fr_president": [("conditions[type][]", "PRESDOCU")],
}


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("command", choices=["backfill", "daily", "page"])
    parser.add_argument("--db", required=True)
    parser.add_argument("--start", type=date.fromisoformat, default=date(2016, 1, 1))
    parser.add_argument("--only", nargs="*", help="run only these jobs")
    parser.add_argument("--out", help="page: the HTML file to write")
    args = parser.parse_args()
    if args.command == "page":
        print(write_page(args.db, args.out))
        return
    backfill = args.command == "backfill"
    today = date.today()
    start = args.start if backfill else today - timedelta(days=7)
    store, client = Store(args.db), Client()
    jobs = {
        name: lambda c=conditions: fr.fetch(client, start, today, c)
        for name, conditions in FEDERAL_REGISTER.items()
    }
    jobs |= {
        "white_house": lambda: white_house.fetch(client, None if backfill else 1),
        "screening_list": lambda: screening_list.fetch(client, store.latest("screening_list")),
        **{n: lambda n=n: ofac.fetch_list(client, n, store.latest(n)) for n in ofac.LISTS},
        "ofac_change": lambda: ofac.fetch_changes(
            client, ofac.ARCHIVE_START if backfill else today - timedelta(days=30)
        ),
    }
    if backfill:
        jobs["ofac_change_text"] = lambda: ofac.fetch_text(client, args.start)
    if args.only:
        jobs = {name: jobs[name] for name in args.only}
    failed = []
    for job, make in jobs.items():
        try:
            seen, added = store.run(job, make(), backfilled=backfill)
            print(f"{job}: {seen} seen, {added} added", flush=True)
        except Exception as exc:  # noqa: BLE001 - one broken source must not stop the others
            failed.append(job)
            print(f"{job}: FAILED {exc}", flush=True)
    if failed:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
