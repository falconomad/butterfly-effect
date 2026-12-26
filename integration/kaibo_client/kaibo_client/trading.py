"""A stand-in for kaibo's trading loop: invented prices, a fixed rule, decisions written to a file.

It imports nothing of the reader and reads nothing that the reader writes. A test proves both. It
sends no order to anyone.
"""

from __future__ import annotations

import argparse
import json
import random
import time
from collections.abc import Iterator
from pathlib import Path


def prices(tickers: list[str], days: int, seed: int = 7) -> Iterator[dict[str, float]]:
    """Invented closing prices. The same seed always gives the same ones."""
    chance = random.Random(seed)
    now = dict.fromkeys(tickers, 100.0)
    for _ in range(days):
        now = {t: round(p * (1 + chance.gauss(0.0003, 0.015)), 4) for t, p in now.items()}
        yield now


def run(tickers: list[str], days: int, out: Path, pace: float = 0.0) -> float:
    """Decides once per day and writes one line. Returns the longest time that one day took."""
    seen: dict[str, list[float]] = {t: [] for t in tickers}
    held: set[str] = set()
    longest = 0.0
    with out.open("w", encoding="utf-8") as lines:
        for day, close in enumerate(prices(tickers, days)):
            began = time.perf_counter()
            decisions = {}
            for t, price in close.items():
                past = seen[t]
                past.append(price)
                average = sum(past[-20:]) / len(past[-20:])
                if len(past) >= 20 and price > average and t not in held:
                    decisions[t] = "enter"
                    held.add(t)
                elif price < average and t in held:
                    decisions[t] = "leave"
                    held.discard(t)
                else:
                    decisions[t] = "keep"
            lines.write(json.dumps({"day": day, "close": close, "decisions": decisions}) + "\n")
            longest = max(longest, time.perf_counter() - began)
            time.sleep(pace)
    return longest


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Fake trading loop. It sends nothing.")
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--days", type=int, default=250)
    parser.add_argument("--pace", type=float, default=0.0)
    parser.add_argument("tickers", nargs="+")
    args = parser.parse_args()
    run(args.tickers, args.days, args.out, args.pace)
