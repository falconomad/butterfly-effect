"""Asks all questions and prints the answers.

    KAIBO_INTEL_API_KEY=... python -m kaibo_client --url http://127.0.0.1:8321 --ticker DAL \\
        --event hormuz-oil-shock-2026
"""

from __future__ import annotations

import argparse
import json
import sys

from kaibo_intel_client import ApiError, Client

from . import questions as q


def main() -> int:
    parser = argparse.ArgumentParser(description="The questions. Context only, never a trade.")
    parser.add_argument("--url", required=True)
    parser.add_argument("--ticker", required=True)
    parser.add_argument("--event", required=True)
    args = parser.parse_args()
    ticker, event = args.ticker, args.event
    with Client(args.url) as api:
        asked = [
            ("Latest significant events", lambda: q.latest_significant_events(api)),
            (f"Companies exposed to {event}", lambda: q.exposed_companies(api, event)),
            (f"Impact on {ticker}", lambda: q.impact_of(api, ticker)),
            (f"Events that affect {ticker}", lambda: q.events_of_company(api, ticker)),
            (f"Score of {ticker}", lambda: q.score_of(api, ticker)),
            (f"Network of {ticker}", lambda: q.network_of(api, ticker)),
            ("Companies under the most pressure", lambda: q.lowest_scores(api)),
            ("Gains and losses", lambda: q.gains_and_losses(api, ticker, event)),
            ("How it reaches the company", lambda: q.paths(api, event, ticker)),
            ("Change since the last version",
             lambda: q.change_since_last_version(api, ticker, event)),
            ("Evidence", lambda: q.evidence_for(api, ticker, event)),
            ("Freshness", lambda: q.freshness(api)),
            ("Conclusions with low confidence", lambda: q.low_confidence(api, event))]
        failed = 0
        for title, ask in asked:
            try:
                answer = json.dumps(ask(), indent=1)
            except ApiError as wrong:
                answer, failed = f"no answer: {wrong}", failed + 1
            print(f"\n# {title}\n{answer}")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
