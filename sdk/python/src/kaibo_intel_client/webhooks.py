"""Checks a webhook before anything in it is used.

The signature is made over the time, the delivery id and the raw body. So give the body as it came
in, not a copy that was read as JSON and written again.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import re
import threading
import time
from collections import OrderedDict
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass
from typing import Any

MAX_AGE = 300  # seconds
MAX_BODY = 1_000_000
IDS = re.compile(r"[A-Za-z0-9_:-]{1,120}")  # no dot: a dot separates the signed parts


class WebhookError(Exception):
    """Do not use this message. Answer with 400 or 401."""


class DuplicateEvent(WebhookError):
    """A real message that we already have. Answer with 200, else the sender tries again."""


@dataclass(frozen=True)
class WebhookEvent:
    event_id: str
    delivery_id: str
    sent_at: int  # unix seconds
    schema_version: str
    payload: dict[str, Any]


def sign(secret: str | bytes, timestamp: int | str, delivery_id: str, body: bytes) -> str:
    """The signature that the server makes. Useful for tests."""
    key = secret.encode() if isinstance(secret, str) else secret
    return "v1=" + hmac.new(key, f"{timestamp}.{delivery_id}.".encode() + body,
                            hashlib.sha256).hexdigest()


def verify(headers: Mapping[str, str], body: bytes, secrets: str | bytes | Iterable[str | bytes],
           now: float | None = None, seen: Callable[[str], bool] | None = None) -> WebhookEvent:
    """The checked event, or `WebhookError`.

    `secrets`: one secret, or the old and the new one while the secret is changed.
    `seen(id)` must remember the id and return True if it was there before, in one step. `SeenIds`
    does that in memory. If handling the event fails later, make your store forget the id.
    """
    if not isinstance(body, bytes | bytearray):
        raise TypeError("Give the raw body as bytes.")
    keys = [secrets] if isinstance(secrets, str | bytes) else list(secrets)
    if not keys or not all(keys):
        raise ValueError("There is no secret, or an empty one.")
    given = {k.lower(): v for k, v in headers.items()}

    def header(name: str) -> str:
        value = given.get(name.lower())
        if not value:
            raise WebhookError(f"The header {name} is missing.")
        return value.strip()

    if len(body) > MAX_BODY:
        raise WebhookError("The body is too large.")
    event_id, delivery_id = header("X-Kaibo-Intel-Event-Id"), header("X-Kaibo-Intel-Delivery-Id")
    sent, version = header("X-Kaibo-Intel-Timestamp"), header("X-Kaibo-Intel-Schema-Version")
    signatures = [s.strip() for s in header("X-Kaibo-Intel-Signature").split(",")][:10]
    if not re.fullmatch(r"[0-9]{1,12}", sent) or not IDS.fullmatch(delivery_id):
        raise WebhookError("The time or the delivery id is not valid.")
    right = False
    for key in keys:
        wanted = sign(key, sent, delivery_id, bytes(body)).encode()
        for signature in signatures:
            right |= hmac.compare_digest(wanted, signature.encode("utf-8", "replace"))
    if not right:
        raise WebhookError("The signature is wrong.")
    if abs((time.time() if now is None else now) - int(sent)) > MAX_AGE:
        raise WebhookError("The message is too old, or a clock is wrong.")
    if version != "1":
        raise WebhookError("This version of the message is not known.")
    try:
        payload = json.loads(body)
    except (ValueError, RecursionError):
        payload = None
    if not isinstance(payload, dict):
        raise WebhookError("The body is not a JSON object.")
    # The signature does not cover the header with the event id, but it covers the body.
    if not IDS.fullmatch(event_id) or payload.get("event_id") != event_id:
        raise WebhookError("The event id is not valid, or not the one in the body.")
    if seen is not None and seen(event_id):
        raise DuplicateEvent("This event was received before.")
    return WebhookEvent(event_id, delivery_id, int(sent), version, payload)


class SeenIds:
    """Remembers ids in memory. After a restart it is empty: use a database if that matters."""

    def __init__(self, days: float = 7, most: int = 100_000,
                 clock: Callable[[], float] = time.time) -> None:
        self.seconds, self.most, self.clock = days * 86400, most, clock
        self._ids: OrderedDict[str, float] = OrderedDict()
        self._lock = threading.Lock()

    def __call__(self, name: str) -> bool:
        now = self.clock()
        with self._lock:
            while self._ids and (len(self._ids) >= self.most
                                 or now - next(iter(self._ids.values())) > self.seconds):
                self._ids.popitem(last=False)
            if name in self._ids:
                return True
            self._ids[name] = now
            return False

    def forget(self, event: WebhookEvent) -> None:
        """Call this if handling the event failed, so that the next try is accepted."""
        with self._lock:
            self._ids.pop(event.event_id, None)
