"""Prints what we know about some companies. Context only: nothing here is a reason to trade.

    export KAIBO_INTEL_API_KEY=...
    python sdk/python/examples/kaibo_context.py https://HOST DAL XOM AAPL
"""

from __future__ import annotations

import sys

from kaibo_intel_client import Client, ContextReader


def money(usd: float | None) -> str:
    return "size unknown" if usd is None else f"{usd / 1e6:+,.1f} million dollars a year"


def main() -> int:
    if len(sys.argv) < 3:
        print(__doc__)
        return 2
    url, *tickers = sys.argv[1:]
    with Client(url) as client:
        for name, c in ContextReader(client).read(tickers, deadline_seconds=5).items():
            print(f"\n{name}: {c.status} ({c.use})")
            for reason in c.reasons:
                print(f"  note: {reason}")
            if not c.usable:
                continue
            print(f"  data from {c.freshness.as_of}, confidence {c.confidence}")
            if c.score is not None:
                print(f"  score {c.score} of 100 ({c.score_low} to {c.score_high},"
                      f" {c.score_confidence} confidence). 50 is neutral. Not a probability.")
                for d in c.drivers[:5]:
                    print(f"  {d.direction}: {d.event_title}. {d.why}")
                for n in c.could_come_next:
                    print(f"  not in the score: {n.event_title} ({n.status})")
            for word, parts in (("gain", c.positive), ("loss", c.negative)):
                for p in parts or ():  # None: no figures
                    print(f"  {word}: {money(p.usd)}, {p.event_title}, {p.confidence} confidence,"
                          f" {len(p.evidence_ids)} pieces of evidence")
            print(f"  close to zero: {len(c.near_zero)} events. Unknown: {len(c.unknown)} events.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
