"""Adds links that the first two rounds missed: S&P 500 partners named in the newest annual reports.

    python study/graph/round3/add.py GRAPH_FOLDER     # the folder with texts_new.csv and text_new/

A rule listed every sentence with a partner's name and a word of supply or sale that was not in data/links.csv: 100 pairs.
Claude read them once and kept those in KEEP. A quote that is not in the filing letter for letter stops the script."""

import csv
import gzip
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
AKAMAI = r"Our customers include many of the world.s leading corporations, such as .*?Marriott"
QUANTA = r"Representative customers include: .*?Xcel Energy Inc\."
CLOUD = r"We use public cloud providers, such as Amazon Web Services and Google Cloud Platform, for most of our systems"
NEWS = (r"The Company relies on Amazon Web Services to supply cloud-based services used in many of the Company.s business"
        r" activities and Google to provide workspace and other enterprise services\.")
CHIPS = r"memory devices from Intel, Micron Technology .*?are available from limited or sole sources of supply\."
KEEP = [  # company, partners, kind, quote as a pattern
    ("AKAM", "ADBE AFL ABNB ADSK CCL CMCSA EBAY EA MAR", "customer", AKAMAI),
    ("PWR", "AEP CNP NEE CMCSA NI DUK PCG ETR EXC FE SRE SO WMB XEL", "customer", QUANTA),
    ("VST", "AMZN", "customer", r"we announced that we had entered into a 20-year power purchase agreement .*?Nuclear Power Plant\."),
    ("VST", "META", "customer", r"we announced that we had entered into 20-year PPAs with Meta .*?PJM nuclear power plants"),
    ("SNDK", "WDC", "customer", (r"Western Digital Technologies, Inc\. .*?to purchase certain flash-based products with a minimum"
                                r" annual commitment of \$550 million")),
    ("FTNT", "MU WDC", "supplier", CHIPS),
    ("FCX", "XEL", "supplier", r"Climax operations receive electrical power through long-term contracts with Xcel Energy"),
    ("INTU", "AMZN GOOGL", "supplier", CLOUD), ("NWS", "AMZN GOOGL", "supplier", NEWS), ("NWSA", "AMZN GOOGL", "supplier", NEWS),
    ("PANW", "FLEX", "contract_manufacturer", (r"We depend on manufacturing partners, primarily our EMS provider, Flex, to"
                                              r" manufacture our hardware product lines\.")),
    ("TER", "FLEX", "contract_manufacturer", r"We depend on Flex Ltd\. .*?from its facility in Malaysia"),
]


def main() -> None:
    folder, path = Path(sys.argv[1]), ROOT / "data" / "links.csv"
    filings = {r["ticker"]: r for r in csv.DictReader((folder / "texts_new.csv").open(encoding="utf-8"))}
    with path.open(encoding="utf-8", newline="") as file:
        rows = list(csv.DictReader(file))
    have, added = {(r["from"], r["to"]) for r in rows}, []
    for company, partners, kind, pattern in KEEP:
        about = filings[company]
        with gzip.open(folder / "text_new" / f"{about['acc']}.txt.gz", "rt", encoding="utf-8") as file:
            text = re.sub(r"\s+", " ", file.read())
        found = re.search(pattern, text)
        if not found:
            raise SystemExit(f"not in the filing of {company}: {pattern[:60]}")
        for partner in partners.split():
            if (company, partner) in have or (partner, company) in have:
                print("known:", company, partner)
                continue
            added.append(dict.fromkeys(rows[0], "") | {
                "from": company, "to": partner, "kind": kind, "link": "confirmed_direct", "confidence": "medium",
                "as_of": about["fiscal_year_end"], "published_at": about["filed"], "quote": found[0],
                "source_url": about["read_at"], "publisher": f"{about['filer'].title()}, annual report (10-K)",
                "accession": about["accession"], "reader": "rule found it, one reader (Claude) accepted it",
                "status": "current"})
    order = {r["from"]: n for n, r in reversed(list(enumerate(rows)))}
    rows = sorted([*rows, *added], key=lambda r: order.get(r["from"], len(order)))
    with path.open("w", encoding="utf-8", newline="") as file:
        out = csv.DictWriter(file, fieldnames=list(rows[0]), lineterminator="\n")
        out.writeheader()
        out.writerows(rows)
    print(len(added), "links added,", len(rows), "in all")


if __name__ == "__main__":
    main()
