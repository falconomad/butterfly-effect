"""Signed notes to other programs when something changed. Optional: polling always works.

`run` compares the current data with the state of the last run, writes one note per change into an
outbox, and tries to deliver what is due. A note is a hint to read the API again. It never holds
figures to act on. The first run for a data folder only remembers the state and sends nothing.
"""

from __future__ import annotations

import argparse
import hashlib
import hmac
import ipaddress
import json
import secrets
import socket
import sqlite3
import time
from collections.abc import Callable
from contextlib import closing
from datetime import datetime, timedelta
from pathlib import Path
from urllib.parse import urlsplit

import httpx

from ..health import moment, stamp, utcnow
from .domain import Snapshot, Store, digest

SCHEMA_VERSION = "1"
TYPES = {
    "event.created": "A significant new event",
    "event.escalated": "An event got worse",
    "event.resolved": "An event ended, was reversed or no longer applies",
    "exposure.changed": "A supplier, customer, plant or market of a company changed",
    "assessment.changed": "Figures of an event changed clearly",
    "score.changed": "The score of a company moved by 10 points or more",
}
SIGNIFICANT = 0.6  # economic significance from which a new event is worth a note
CLEAR_CHANGE = 10  # points of magnitude, or another direction
MOST_TICKERS = 50
WAITS = [timedelta(minutes=m) for m in (0, 1, 5, 30, 120, 480, 1440)]  # then the note is given up
ENDED = {"resolved", "reversed", "ended", "withdrawn", "suspended"}
TABLES = """
CREATE TABLE IF NOT EXISTS hook (
  hook_id TEXT PRIMARY KEY, service TEXT NOT NULL, environment TEXT NOT NULL, url TEXT NOT NULL,
  types TEXT NOT NULL, secret TEXT NOT NULL, old_secret TEXT, old_until TEXT,
  created_at TEXT NOT NULL, disabled_at TEXT);
CREATE TABLE IF NOT EXISTS delivery (
  delivery_id TEXT PRIMARY KEY, hook_id TEXT NOT NULL, event_id TEXT NOT NULL, body TEXT NOT NULL,
  tries INTEGER NOT NULL DEFAULT 0, next_try TEXT, delivered_at TEXT, last_result TEXT,
  UNIQUE (hook_id, event_id));
CREATE TABLE IF NOT EXISTS seen (environment TEXT PRIMARY KEY, version TEXT, state TEXT NOT NULL);
"""


def _open(state: Path) -> sqlite3.Connection:
    path = state / "webhooks.db"
    fresh = not path.exists()
    state.mkdir(parents=True, exist_ok=True, mode=0o700)
    con = sqlite3.connect(path, timeout=10)
    con.row_factory = sqlite3.Row
    if fresh:
        path.chmod(0o600)  # it holds the signing secrets
    con.executescript(TABLES)
    return con


# ---------------------------------------------------------------- what changed


def remember(snap: Snapshot) -> dict:
    """The part of a snapshot that later runs are compared with."""
    links: dict[str, dict[str, bool]] = {}
    for ticker, found in snap.links_of.items():
        links[ticker] = {digest([x["kind"], other, who]): x.get("status") != "not named again"
                         for x, other, who in found}
    return {
        "events": {e.event_id: e.status.value for e in snap.events.values()},
        "assessments": {n: {"version": snap.assessment_versions[n], "cells": {
            t: [a.direction.value, a.positive_magnitude, a.negative_magnitude]
            for t in rows for a, _, _ in [snap.cell(n, t)] if a.coverage == "estimated"}}
            for n, rows in snap.rows.items()},
        "links": links, "scores": {t: c["score"] for t, c in snap.cards.items()},
        "parts": sorted(snap.files), "moved": sorted(
            (snap.files.get("events", {}).get("moved") or {}).keys())}


def keep(old: dict, snap: Snapshot, new: dict) -> None:
    """What cannot be read now keeps its older state, or its return would look new."""
    gone = set(old["parts"]) - set(new["parts"])
    for key, needs in (("events", {"events", "impacts"}), ("moved", {"events", "impacts"}),
                       ("assessments", {"impacts"}), ("links", {"links", "companies"}),
                       ("scores", {"scorecards"})):
        if needs & gone:
            new[key] = old[key]
    new["parts"] = sorted({*new["parts"], *gone})
    for gap in snap.gaps:  # one measure can be damaged alone
        part, _, name = gap.partition("/")
        for key in ("events", "assessments") if part == "impacts" else ():
            if name in old[key]:
                new[key].setdefault(name, old[key][name])


def changes(old: dict, snap: Snapshot, new: dict) -> list[dict]:
    """One entry per change. A part that is missing on one side is left out: a gap is no news."""
    out: list[dict] = []

    def note(kind: str, subject: str, state: object, **data: object) -> None:
        # The data version keeps a change that comes back later apart from the first one. A repeated
        # run on the same data gives the same id.
        out.append({"event_id": "chg_" + digest([kind, subject, state, snap.version], 24),
                    "type": kind, "data": data})

    both = set(old["parts"]) & set(new["parts"])
    if {"events", "impacts"} <= both:
        for key, status in new["events"].items():
            event, was = snap.events[key], old["events"].get(key)
            about = {"event_id": key, "title": event.title, "status": status,
                     "previous_status": was, "address": f"/api/v1/events/{key}"}
            weight = event.dimensions.economic_significance
            fresh = was is None and key not in old["moved"] and (
                event.type == "assessed_measure" or (weight or 0) >= SIGNIFICANT)
            if fresh and status not in ENDED:
                note("event.created", key, None, **about)
            elif was and was != status:
                turn = event.latest_development
                if status == "escalating":
                    note("event.escalated", key, [status, turn], **about)
                elif status in ENDED and was not in ENDED:
                    note("event.resolved", key, [status, turn], **about)
    if "impacts" in both:
        for key, now in new["assessments"].items():
            was = old["assessments"].get(key)
            if was is None or was["version"] == now["version"]:
                continue
            moved = []
            for ticker in sorted(now["cells"].keys() | was["cells"].keys()):
                a = was["cells"].get(ticker, ["unknown", 0, 0])
                b = now["cells"].get(ticker, ["unknown", 0, 0])
                step = max(abs((x or 0) - (y or 0)) for x, y in zip(a[1:], b[1:], strict=True))
                if a[0] != b[0] or step >= CLEAR_CHANGE:
                    moved.append((-step, ticker))
            if moved:
                note("assessment.changed", key, now["version"], event_id=key,
                     title=snap.events[key].title, companies_changed=len(moved),
                     largest=[t for _, t in sorted(moved)[:MOST_TICKERS]],
                     address=f"/api/v1/events/{key}/companies")
    if {"links", "companies"} <= both:
        moved = sorted(t for t in new["links"].keys() | old["links"].keys()
                       if new["links"].get(t) != old["links"].get(t))
        if moved:
            note("exposure.changed", "links", digest(new["links"], 32),
                 companies_changed=len(moved), tickers=moved[:MOST_TICKERS],
                 address="/api/v1/companies/{ticker}/exposures")
    if "scorecards" in both:
        was, now = old["scores"], new["scores"]
        moved = sorted((-abs(now[t] - was[t]), t) for t in now.keys() & was.keys()
                       if None not in (now[t], was[t]) and abs(now[t] - was[t]) >= CLEAR_CHANGE)
        if moved:
            note("score.changed", "scores", None, companies_changed=len(moved),
                 largest=[{"ticker": t, "score": now[t], "previous": was[t]}
                          for _, t in moved[:MOST_TICKERS]],
                 address="/api/v1/companies/{ticker}/scorecard")
    return out


# ---------------------------------------------------------------- the outbox


def signature(secret: str, sent: int, delivery_id: str, body: bytes) -> str:
    # The event id is not in the header text that is signed, but it is in the body.
    mixed = f"{sent}.{delivery_id}.".encode() + body
    return "v1=" + hmac.new(secret.encode(), mixed, hashlib.sha256).hexdigest()


def safe_address(url: str, environment: str) -> tuple[str, str]:
    """The host, and the IP to connect to. A note may not reach into a private network."""
    parts = urlsplit(url)
    if not parts.hostname or parts.username or parts.password:
        raise ValueError("The address is not valid.")
    if parts.scheme != "https" and not (environment == "development" and parts.scheme == "http"):
        raise ValueError("A webhook needs an https address.")
    try:
        found = {i[4][0] for i in socket.getaddrinfo(
            parts.hostname, parts.port or 443, proto=socket.IPPROTO_TCP)}
    except OSError:
        raise ValueError("The host of the address was not found.") from None
    for ip in found:
        at = ipaddress.ip_address(ip)
        if not at.is_global and not (environment == "development" and at.is_loopback):
            raise ValueError("The address leads to a private network.")
    return parts.hostname, min(found)


class Hooks:
    def __init__(self, state: Path, environment: str,
                 now: Callable[[], datetime] = utcnow) -> None:
        self.state, self.environment, self.now = state, environment, now

    def add(self, service: str, url: str, types: list[str] | None = None) -> tuple[str, str]:
        types = types or list(TYPES)
        if wrong := set(types) - set(TYPES):
            raise ValueError(f"unknown type {', '.join(sorted(wrong))}")
        if not service:
            raise ValueError("Give the name of the service.")
        safe_address(url, self.environment)
        hook_id, secret = "whk_" + secrets.token_hex(6), "whsec_" + secrets.token_urlsafe(32)
        with closing(_open(self.state)) as con, con:
            con.execute("INSERT INTO hook VALUES (?,?,?,?,?,?,NULL,NULL,?,NULL)", (
                hook_id, service, self.environment, url, " ".join(sorted(types)), secret,
                stamp(self.now())))
        return hook_id, secret

    def rotate(self, hook_id: str, grace_hours: float = 24) -> str:
        """A new secret. Until the grace time ends, notes carry both signatures."""
        secret = "whsec_" + secrets.token_urlsafe(32)
        with closing(_open(self.state)) as con, con:
            if not con.execute(
                    "UPDATE hook SET old_secret=secret, secret=?, old_until=? WHERE hook_id=? AND"
                    " environment=? AND disabled_at IS NULL", (secret, stamp(
                        self.now() + timedelta(hours=grace_hours)), hook_id,
                        self.environment)).rowcount:
                raise ValueError(f"no active webhook {hook_id}")
        return secret

    def disable(self, hook_id: str) -> None:
        with closing(_open(self.state)) as con, con:
            if not con.execute("UPDATE hook SET disabled_at=? WHERE hook_id=? AND environment=? AND"
                               " disabled_at IS NULL", (stamp(self.now()), hook_id,
                                                       self.environment)).rowcount:
                raise ValueError(f"no active webhook {hook_id}")

    def listed(self) -> list[dict]:
        with closing(_open(self.state)) as con:
            return [dict(r) for r in con.execute(
                "SELECT h.hook_id, service, url, types, h.created_at, disabled_at,"
                " sum(delivered_at IS NOT NULL) delivered,"
                " sum(delivered_at IS NULL AND next_try IS NOT NULL) waiting,"
                " sum(delivered_at IS NULL AND next_try IS NULL AND delivery_id IS NOT NULL) given_up"
                " FROM hook h LEFT JOIN delivery d ON d.hook_id=h.hook_id WHERE environment=?"
                " GROUP BY h.hook_id ORDER BY h.created_at", (self.environment,))]

    def collect(self, snap: Snapshot) -> int:
        """Write a note for each change since the last run. Returns how many are new."""
        new, now = remember(snap), stamp(self.now())
        with closing(_open(self.state)) as con, con:
            row = con.execute("SELECT * FROM seen WHERE environment=?",
                              (self.environment,)).fetchone()
            if row and row["version"] == snap.version:
                return 0
            found = changes(json.loads(row["state"]), snap, new) if row else []
            made = 0
            for hook in con.execute("SELECT * FROM hook WHERE environment=? AND disabled_at IS NULL",
                                    (self.environment,)).fetchall():
                for change in found:
                    if change["type"] not in hook["types"].split():
                        continue
                    body = json.dumps({**change, "schema_version": SCHEMA_VERSION,
                                       "occurred_at": now, "data_version": snap.version},
                                      ensure_ascii=False, separators=(",", ":"))
                    made += con.execute(
                        "INSERT OR IGNORE INTO delivery (delivery_id,hook_id,event_id,body,next_try)"
                        " VALUES (?,?,?,?,?)", ("dlv_" + secrets.token_hex(12), hook["hook_id"],
                                                change["event_id"], body, now)).rowcount
            if row:
                keep(json.loads(row["state"]), snap, new)
            con.execute("INSERT OR REPLACE INTO seen VALUES (?,?,?)", (
                self.environment, snap.version, json.dumps(new, separators=(",", ":"))))
        return made

    def deliver(self, client: httpx.Client | None = None) -> dict[str, int]:
        """Try every note that is due, once. The delivery id stays the same on every try."""
        result = {"delivered": 0, "failed": 0, "given_up": 0}
        client = client or httpx.Client(timeout=httpx.Timeout(10, connect=5),
                                        follow_redirects=False, trust_env=False)
        with closing(_open(self.state)) as con, client:
            due = con.execute(
                "SELECT d.*, h.url, h.secret, h.old_secret, h.old_until FROM delivery d JOIN hook h"
                " USING (hook_id) WHERE environment=? AND disabled_at IS NULL AND delivered_at IS NULL"
                " AND next_try <= ? ORDER BY next_try, d.rowid",
                (self.environment, stamp(self.now()))).fetchall()
            for row in due:
                good, said = self._send(client, row)
                tries = row["tries"] + 1
                again = None if good or tries >= len(WAITS) else stamp(self.now() + WAITS[tries])
                result["delivered" if good else "failed" if again else "given_up"] += 1
                with con:
                    con.execute("UPDATE delivery SET tries=?, next_try=?, delivered_at=?,"
                                " last_result=? WHERE delivery_id=?", (
                                    tries, again, stamp(self.now()) if good else None, said,
                                    row["delivery_id"]))
        return result

    def _send(self, client: httpx.Client, row: sqlite3.Row) -> tuple[bool, str]:
        body, sent = row["body"].encode(), int(self.now().timestamp())
        signs = [signature(row["secret"], sent, row["delivery_id"], body)]
        if row["old_secret"] and moment(row["old_until"]) > self.now():
            signs.append(signature(row["old_secret"], sent, row["delivery_id"], body))
        try:
            # Checked again, and sent to the checked IP: a name can lead elsewhere later.
            host, ip = safe_address(row["url"], self.environment)
            to = httpx.URL(row["url"])
            with client.stream("POST", to.copy_with(host=ip), content=body, extensions={
                    "sni_hostname": host}, headers={
                    "Host": to.netloc.decode(), "Content-Type": "application/json",
                    "User-Agent": "kaibo-intel-webhooks/1",
                    "X-Kaibo-Intel-Event-Id": row["event_id"], "X-Kaibo-Intel-Delivery-Id": row["delivery_id"],
                    "X-Kaibo-Intel-Timestamp": str(sent), "X-Kaibo-Intel-Schema-Version": SCHEMA_VERSION,
                    "X-Kaibo-Intel-Signature": ",".join(signs)}) as answer:
                return 200 <= answer.status_code < 300, f"status {answer.status_code}"
        except (httpx.HTTPError, ValueError) as exc:
            return False, type(exc).__name__


def manage(args: argparse.Namespace, state: Path) -> int:
    hooks = Hooks(state, args.environment)
    if args.action in ("disable", "rotate") and not args.hook_id:
        raise ValueError("Give the id of the webhook.")
    if args.action == "add":
        hook_id, secret = hooks.add(args.service or "", args.url or "", args.type)
        print(f"id     {hook_id}\nsecret {secret}\nThe receiver checks signatures with the secret.")
    elif args.action == "rotate":
        print(f"secret {hooks.rotate(args.hook_id)}\nThe old one is also used for 24 hours.")
    elif args.action == "disable":
        hooks.disable(args.hook_id)
        print(f"{args.hook_id} gets nothing more")
    elif args.action == "list":
        for row in hooks.listed():
            print("  ".join(f"{k}={v}" for k, v in row.items() if v is not None))
    else:
        began = time.monotonic()
        made = hooks.collect(Store(args.data).current())
        done = hooks.deliver()
        print(f"{made} new notes, {done['delivered']} delivered, {done['failed']} to try again,"
              f" {done['given_up']} given up, {time.monotonic() - began:.1f}s")
    return 0
