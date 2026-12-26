"""One polite HTTP client: fixed spacing between requests, a few retries, no credentials."""

from __future__ import annotations

import time

import httpx

RETRY = {429, 500, 502, 503, 504}


class Client:
    def __init__(self, spacing: float = 0.5, transport: httpx.BaseTransport | None = None) -> None:
        self.spacing = spacing
        self._last = 0.0
        self._http = httpx.Client(
            timeout=60, follow_redirects=True, transport=transport,
            headers={"User-Agent": "global-intelligence-research/0.1"},
        )

    def get(self, url: str, params=None, tries: int = 4) -> httpx.Response:
        for attempt in range(1, tries + 1):
            time.sleep(max(0.0, self._last + self.spacing - time.monotonic()))
            self._last = time.monotonic()
            wait = 0.0
            try:
                response = self._http.get(url, params=params)
            except httpx.TransportError:
                if attempt == tries:
                    raise
            else:
                if response.status_code not in RETRY or attempt == tries:
                    response.raise_for_status()
                    return response
                if response.status_code == 429:  # asked to slow down: wait as told, or a minute
                    told = response.headers.get("Retry-After", "")
                    wait = min(int(told), 300) if told.isdigit() else 60
            time.sleep(wait or self.spacing * 2**attempt)
        raise AssertionError("unreachable")
