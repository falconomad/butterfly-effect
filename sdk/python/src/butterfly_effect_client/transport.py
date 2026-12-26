"""One GET with a hard end, and the breaker that stops asking a server that keeps failing.

The requests run on an event loop in a background thread. Only that way a slow server, which sends
one byte at a time, can be cut off exactly at the deadline. Normal HTTP timeouts start again with
every byte.
"""

from __future__ import annotations

import asyncio
import threading
import time
from collections.abc import Callable
from concurrent.futures import TimeoutError as WaitOver
from dataclasses import dataclass

import httpx

from .errors import ApiError, BadAnswer, DeadlineExceeded, NetworkError

GRACE = 0.25  # seconds to wait for the loop after its own deadline


@dataclass(frozen=True)
class Reply:
    status: int
    headers: httpx.Headers
    body: bytes


class Wire:
    """Sends requests. Returns errors as values, so that no traceback holds the headers."""

    def __init__(self, make: Callable[[], httpx.AsyncClient], most_bytes: int) -> None:
        self._make, self._most = make, most_bytes
        self._lock = threading.Lock()
        self._loop: asyncio.AbstractEventLoop | None = None
        self._http: httpx.AsyncClient | None = None
        self._closed = False

    def _running(self) -> asyncio.AbstractEventLoop:
        with self._lock:
            if self._closed:
                raise RuntimeError("This client is closed.")
            if self._loop is None:
                self._http = self._make()
                self._loop = asyncio.new_event_loop()
                threading.Thread(target=self._loop.run_forever, daemon=True,
                                 name="butterfly-effect-client").start()
            return self._loop

    def get(self, url: str, headers: dict[str, str], seconds: float) -> Reply | ApiError:
        if not seconds > 0:
            return DeadlineExceeded("There was no time left for this call.")
        loop = self._running()
        task = asyncio.run_coroutine_threadsafe(self._get(url, headers, seconds), loop)
        try:
            return task.result(seconds + GRACE)
        except WaitOver:
            task.cancel()
        return DeadlineExceeded(f"No complete answer in {seconds:.1f} seconds.")

    async def _get(self, url: str, headers: dict[str, str], seconds: float) -> Reply | ApiError:
        try:
            async with asyncio.timeout(seconds), self._http.stream(
                    "GET", url, headers=headers) as answer:
                body = bytearray()
                async for piece in answer.aiter_raw():
                    body += piece
                    if len(body) > self._most:
                        return BadAnswer(f"The answer is larger than {self._most} bytes.",
                                         status=answer.status_code)
                return Reply(answer.status_code, answer.headers, bytes(body))
        except TimeoutError:
            return DeadlineExceeded(f"No complete answer in {seconds:.1f} seconds.")
        except httpx.TimeoutException as exc:
            return NetworkError(f"The server was too slow ({type(exc).__name__}).")
        except (httpx.HTTPError, httpx.StreamError, httpx.InvalidURL, OSError) as exc:
            return NetworkError(f"The connection failed ({type(exc).__name__}: {str(exc)[:200]}).")

    def close(self) -> None:
        with self._lock:
            self._closed = True
            loop, self._loop = self._loop, None
        if loop is None:
            return
        try:
            asyncio.run_coroutine_threadsafe(self._http.aclose(), loop).result(2)
        except Exception:  # noqa: BLE001, S110 - closing must not fail the caller
            pass
        loop.call_soon_threadsafe(loop.stop)


class Breaker:
    """Opens after `failures` bad calls in a row. After `seconds` one call may test the server."""

    def __init__(self, failures: int, seconds: float,
                 clock: Callable[[], float] = time.monotonic) -> None:
        self.failures, self.seconds, self.clock = failures, seconds, clock
        self._lock = threading.Lock()
        self._failed, self._since, self._probing = 0, None, False

    @property
    def state(self) -> str:
        with self._lock:
            if self._since is None:
                return "closed"
            return "half_open" if self.clock() - self._since >= self.seconds else "open"

    def enter(self) -> float | None:
        """None if the call may go out, else the seconds until it is worth asking again."""
        with self._lock:
            if self._since is None:
                return None
            left = self.seconds - (self.clock() - self._since)
            if left > 0:
                return left
            if self._probing:
                return 1.0
            self._probing = True
            return None

    def leave(self, good: bool) -> None:
        with self._lock:
            self._probing = False
            if good:
                self._failed, self._since = 0, None
                return
            self._failed += 1
            if self._failed >= self.failures:
                self._since = self.clock()
