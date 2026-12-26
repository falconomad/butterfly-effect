"""Checks on data/links.csv: sales by country against the filing text, and completeness.

    PYTHONPATH=src python study/graph/check.py --data /home/user/kgi-data
"""

import argparse
import csv
import json
import re
from pathlib import Path

from globalintel.graph_links import ROOT, Texts, read_csv

OUT = ROOT / "study" / "graph"


def printed(amount: float) -> list[str]:
    """How a filing may print the amount: in millions, thousands, or billions."""
    forms = [f"{amount / 1e6:,.0f}", f"{amount / 1e6:,.1f}", f"{amount / 1e3:,.0f}"]
    return [f for f in forms if len(f) > 2]


def plain(name: str) -> str:
    name = re.sub(r"\(.*?\)|,? (Inc|Corp|Corporation|Company|Co|Ltd|Limited|LLC|plc)\b\.?", "", name)
    return re.sub(r"[^a-z0-9]", "", name.lower())


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data", type=Path, default=Path("/home/user/kgi-data"))
    graph = parser.parse_args().data / "graph"
    links = read_csv(ROOT / "data" / "links.csv")
    filings = {r["ticker"]: r for r in read_csv(graph / "texts_new.csv")}
    texts, seen, same, loose, wrong = Texts(graph / "text_new", filings), 0, 0, 0, []
    for r in read_csv(graph / "inputs" / "geo.csv.gz"):
        held = filings.get(r["ticker"])
        if (not held or r["line_type"] != "revenue" or len(r["iso_codes"]) != 2
                or r["period_end"] != held["fiscal_year_end"] or r["iso_codes"] == "US"):
            continue
        seen += 1
        rows = [s for s in texts.lines(r["ticker"]) if r["label"].split()[0].lower() in s.lower()]
        found = any(re.search(rf"(?<![\d,.]){re.escape(f)}(?![\d,])", s)
                    for f in printed(float(r["amount"])) for s in rows)
        same += found
        anywhere = found or any(f in s for f in printed(float(r["amount"]))
                                for s in texts.lines(r["ticker"]))
        loose += anywhere
        if not anywhere:
            wrong.append(f"{r['ticker']} {r['label']} {float(r['amount']):.0f}")
    names = {r["Symbol"]: plain(r["Security"]) for r in read_csv(graph.parent / "impact" / "members.csv")}
    ours = {}
    for r in links:
        if r["kind"] in ("supplier", "customer", "contract_manufacturer"):
            ours[r["from"], plain(names.get(r["to"], r["to"]))] = r
            ours[r["from"], r["to"].lower()] = r
    theirs, held_too, again = 0, 0, {}
    for r in read_csv(graph / "inputs" / "sampoq.csv"):
        if r["relation_type"] not in ("supplier", "customer"):
            continue
        if r["source_ticker"] in names:
            theirs += 1
            name = plain(r["related_name"])
            hit = next((o for o in ours if o[0] == r["source_ticker"] and len(o[1]) > 2 and
                        (o[1] == r["related_ticker"].lower() or name.startswith(o[1])
                         or o[1].startswith(name))), None)
            held_too += bool(hit)
            if hit:
                link = ours[hit]
                again.setdefault((link["from"], link["to"], link["kind"]), r["filing_date"])
    result = {"sales_rows_with_our_text_of_the_same_year": seen, "amount_printed_next_to_country": same,
              "amount_printed_anywhere": loose,
              "not_found": wrong, "names_in_sampoq": theirs, "of_these_in_our_graph": held_too,
              "our_links_named_again": len(again)}
    (OUT / "check.json").write_text(json.dumps(result, indent=1, ensure_ascii=False) + "\n")
    with (ROOT / "data" / "links_named_again.csv").open("w", encoding="utf-8", newline="") as file:
        writer = csv.writer(file, lineterminator="\n")
        writer.writerow(["from", "to", "kind", "named_again"])
        writer.writerows([*k, v] for k, v in sorted(again.items()))
    print(result)


if __name__ == "__main__":
    main()
