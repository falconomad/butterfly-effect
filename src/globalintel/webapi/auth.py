"""Keys, permissions, rate limits and the audit log.

A key belongs to one named service in one environment. Only its hash is stored. Every permission is
a permission to read: there is no address that writes, so no key can change anything.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import re
import secrets
import sqlite3
import threading
import time
from collections.abc import Callable
from contextlib import closing
from dataclasses import dataclass
from datetime import datetime, timedelta
from pathlib import Path

from ..health import moment, stamp, utcnow

SCOPES = {
    "events:read": "Events, their timeline and evidence",
    "companies:read": "Company profiles and dependencies",
    "impacts:read": "Figures per event and company, sector view, matrix",
    "graph:read": "The paths from an event to companies",
    "ops:read": "Request counts and answer times",
}
KAIBO = ("events:read", "companies:read", "impacts:read", "graph:read")
ENVIRONMENTS = ("development", "production")
PREFIX = {"development": "csc_dev", "production": "csc_live"}
KEY = re.compile(r"(csc_dev|csc_live)_([a-z0-9]{12})_([A-Za-z0-9_-]{43})")
TABLE = """
CREATE TABLE IF NOT EXISTS api_key (
  key_id TEXT PRIMARY KEY, service TEXT NOT NULL, environment TEXT NOT NULL,
  scopes TEXT NOT NULL, secret_sha256 TEXT NOT NULL, per_minute INTEGER NOT NULL,
  created_at TEXT NOT NULL, expires_at TEXT NOT NULL, revoked_at TEXT, replaced_by TEXT)
"""


@dataclass(frozen=True)
class Caller:
    key_id: str
    service: str
    scopes: frozenset[str]
    per_minute: int


class Denied(Exception):
    def __init__(self, code: str, text: str) -> None:
        super().__init__(text)
        self.code = code


def _open(path: Path) -> sqlite3.Connection:
    fresh = not path.exists()
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    con = sqlite3.connect(path, timeout=10)
    con.row_factory = sqlite3.Row
    if fresh:
        path.chmod(0o600)
    con.execute(TABLE)
    return con


class Keys:
    scopes = SCOPES    # another API with permissions of its own names them in a subclass

    def __init__(self, path: Path, environment: str,
                 now: Callable[[], datetime] = utcnow) -> None:
        if environment not in ENVIRONMENTS:
            raise ValueError(f"unknown environment {environment}")
        self.path, self.environment, self.now = path, environment, now

    def create(self, service: str, scopes: list[str], *, days: int = 90,
               per_minute: int = 120) -> tuple[str, str]:
        """Returns the id and the key itself. The key is shown once and cannot be read again."""
        if not re.fullmatch(r"[a-z0-9][a-z0-9-]{1,40}", service):
            raise ValueError("A service name has lower case letters, digits and hyphens.")
        if wrong := set(scopes) - set(self.scopes):
            raise ValueError(f"unknown permission {', '.join(sorted(wrong))}")
        if not scopes or not 1 <= days <= 366 or not 1 <= per_minute <= 6000:
            raise ValueError("A key needs a permission, 1 to 366 days and 1 to 6000 a minute.")
        key_id = "".join(secrets.choice("abcdefghijklmnopqrstuvwxyz0123456789") for _ in range(12))
        secret, now = secrets.token_urlsafe(32), self.now()
        with closing(_open(self.path)) as con, con:
            con.execute("INSERT INTO api_key VALUES (?,?,?,?,?,?,?,?,NULL,NULL)", (
                key_id, service, self.environment, " ".join(sorted(scopes)),
                hashlib.sha256(secret.encode()).hexdigest(), per_minute, stamp(now),
                stamp(now + timedelta(days=days))))
        return key_id, f"{PREFIX[self.environment]}_{key_id}_{secret}"

    def rotate(self, key_id: str, *, grace_hours: float = 24, days: int = 90) -> tuple[str, str]:
        """A new key with the same rights. The old one works for the grace time."""
        old = self._row(key_id)
        if old is None or old["revoked_at"] or moment(old["expires_at"]) <= self.now():
            raise ValueError(f"no usable key {key_id}")
        new_id, key = self.create(old["service"], old["scopes"].split(), days=days,
                                  per_minute=old["per_minute"])
        end = min(moment(old["expires_at"]), self.now() + timedelta(hours=grace_hours))
        with closing(_open(self.path)) as con, con:
            con.execute("UPDATE api_key SET expires_at=?, replaced_by=? WHERE key_id=?",
                        (stamp(end), new_id, key_id))
        return new_id, key

    def revoke(self, key_id: str) -> None:
        with closing(_open(self.path)) as con, con:
            if not con.execute("UPDATE api_key SET revoked_at=? WHERE key_id=? AND environment=?"
                               " AND revoked_at IS NULL", (stamp(self.now()), key_id,
                                                          self.environment)).rowcount:
                raise ValueError(f"no usable key {key_id}")

    def listed(self) -> list[dict]:
        with closing(_open(self.path)) as con:
            return [{k: r[k] for k in r.keys() if k != "secret_sha256"} for r in con.execute(  # noqa: SIM118
                "SELECT * FROM api_key WHERE environment=? ORDER BY created_at",
                (self.environment,))]

    def _row(self, key_id: str) -> sqlite3.Row | None:
        with closing(_open(self.path)) as con:
            return con.execute("SELECT * FROM api_key WHERE key_id=? AND environment=?",
                               (key_id, self.environment)).fetchone()

    def check(self, key: str | None) -> Caller:
        """Who is calling. Read from disk each time, so that a revoked key stops at once."""
        if not key:
            raise Denied("missing_key", "Send your key as 'Authorization: Bearer KEY'.")
        found = KEY.fullmatch(key)
        row = self._row(found[2]) if found and found[1] == PREFIX[self.environment] else None
        right = hashlib.sha256((found[3] if found else "").encode()).hexdigest()
        if not hmac.compare_digest(right, row["secret_sha256"] if row else "0" * 64):
            raise Denied("invalid_key", "This key is not valid here.")
        if row["revoked_at"]:
            raise Denied("revoked_key", "This key was revoked.")
        if moment(row["expires_at"]) <= self.now():
            raise Denied("expired_key", "This key has expired.")
        return Caller(row["key_id"], row["service"], frozenset(row["scopes"].split()),
                      row["per_minute"])


class Limiter:
    """A token bucket per name. It lives in this process: run one process, or divide the limit."""

    def __init__(self, clock: Callable[[], float] = time.monotonic, most: int = 10_000) -> None:
        self.clock, self.most, self._lock = clock, most, threading.Lock()
        self._held: dict[str, tuple[float, float]] = {}

    def take(self, name: str, per_minute: int) -> tuple[bool, int, float]:
        """Allowed or not, what is left, and the seconds until the next request is allowed."""
        now = self.clock()
        with self._lock:
            if name not in self._held and len(self._held) >= self.most:
                self._held = {k: v for k, v in self._held.items() if now - v[1] < 60}
                if len(self._held) >= self.most:
                    self._held.pop(next(iter(self._held)))
            left, at = self._held.get(name, (float(per_minute), now))
            left = min(per_minute, left + (now - at) * per_minute / 60)
            good = left >= 1
            left -= good
            self._held[name] = (left, now)
        return good, int(left), 0.0 if good else (1 - left) * 60 / per_minute


class Audit:
    """One line per request: who, what, the result. Never a key and never a query value."""

    def __init__(self, path: Path | None) -> None:
        self.path, self._lock = path, threading.Lock()

    def write(self, **entry: object) -> None:
        line = json.dumps({"at": stamp(utcnow()), **entry}, ensure_ascii=True)
        with self._lock:
            if self.path is None:
                print(line, flush=True)
                return
            self.path.parent.mkdir(parents=True, exist_ok=True)
            with self.path.open("a", encoding="utf-8") as out:
                out.write(line + "\n")
