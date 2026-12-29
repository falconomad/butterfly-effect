"""Runs beside the trading loop and keeps what the API says in its own file. For research only.

    KAIBO_INTEL_API_KEY=... python -m kaibo_client.reader --url https://HOST --out context.jsonl TICKER ...
"""

from __future__ import annotations

import argparse
import json
import threading
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path

from kaibo_intel_client import Client, CompanyContext, ContextReader


class Beside:
    """Reads again and again in its own thread. Nothing waits for it and nothing asks it."""

    def __init__(self, client: Client, tickers: list[str], out: Path, *, every: float = 3600,
                 deadline: float = 5) -> None:
        self._reader, self._tickers, self._out = ContextReader(client), tickers, out
        self._every, self._deadline = every, deadline
        self._end = threading.Event()
        self.readings: list[dict[str, CompanyContext]] = []
        self._thread = threading.Thread(target=self._run, daemon=True, name="context-beside")

    def start(self) -> None:
        self._thread.start()

    def stop(self, wait: float = 0) -> None:
        self._end.set()
        self._thread.join(wait)

    def _run(self) -> None:
        while not self._end.is_set():
            found = self._reader.read(self._tickers, self._deadline)
            try:
                store(self._out, found)
            except OSError:
                pass  # a full disk is no reason to stop
            self.readings.append(found)
            self._end.wait(self._every)


def store(out: Path, found: dict[str, CompanyContext],
          now: Callable[[], datetime] = lambda: datetime.now(UTC)) -> None:
    """One line per reading, with the time at which we received it."""
    line = {"received_at": now().isoformat(), "context": {t: c.to_dict() for t, c in found.items()}}
    with out.open("a", encoding="utf-8") as lines:
        lines.write(json.dumps(line, ensure_ascii=True) + "\n")


def main() -> None:
    parser = argparse.ArgumentParser(description="Keeps context for research. Never for orders.")
    parser.add_argument("--url", required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--every", type=float, default=0, help="seconds; 0: once")
    parser.add_argument("--deadline", type=float, default=5)
    parser.add_argument("tickers", nargs="+")
    args = parser.parse_args()
    with Client(args.url) as client:
        if args.every:
            beside = Beside(client, args.tickers, args.out, every=args.every,
                            deadline=args.deadline)
            beside.start()
            threading.Event().wait()
        store(args.out, ContextReader(client).read(args.tickers, args.deadline))


if __name__ == "__main__":
    main()
