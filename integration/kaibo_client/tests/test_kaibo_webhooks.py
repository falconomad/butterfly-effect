"""The real sender of notes, a receiver on a real socket, and the check of the client."""

import json
import threading
from datetime import UTC, datetime, timedelta
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Self

import fixture_data as data
import httpx
import pytest
from kaibo_intel_client.webhooks import DuplicateEvent, SeenIds, WebhookError, verify

from globalintel.webapi.domain import Store
from globalintel.webapi.webhooks import Hooks


class Clock:
    def __init__(self) -> None:
        self.time = datetime.now(UTC)

    def __call__(self) -> datetime:
        return self.time

    def later(self, **time: float) -> None:
        self.time += timedelta(**time)


class Receiver:
    """Answers as the README of the client says. `broken`: it fails after the check."""

    def __init__(self, clock: Clock) -> None:
        self.clock, self.secrets, self.seen = clock, [], SeenIds()
        self.broken = False
        self.raw, self.answers, self.events = [], [], []
        outer = self

        class Handler(BaseHTTPRequestHandler):
            def do_POST(self) -> None:
                body = self.rfile.read(int(self.headers["Content-Length"]))
                status = outer.receive(dict(self.headers), body)
                outer.raw.append((dict(self.headers), body))
                outer.answers.append(status)
                self.send_response(status)
                self.send_header("Content-Length", "0")
                self.end_headers()

            def log_message(self, *_: object) -> None:
                pass

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.url = f"http://127.0.0.1:{self.server.server_port}/notes"
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def __enter__(self) -> Self:
        return self

    def __exit__(self, *_: object) -> None:
        self.server.shutdown()
        self.server.server_close()

    def receive(self, headers: dict[str, str], body: bytes) -> int:
        try:
            event = verify(headers, body, self.secrets, self.clock().timestamp(), self.seen)
        except DuplicateEvent:
            return 200
        except WebhookError:
            return 400
        if self.broken:
            self.seen.forget(event)
            return 500
        self.events.append(event)
        return 200


class World:
    """A data folder, the sender and the receiver, with one clock for both."""

    def __init__(self, folder, receiver: Receiver, clock: Clock) -> None:
        self.data, self.receiver, self.clock = data.build(folder / "data"), receiver, clock
        self.hooks = Hooks(folder / "state", "development", clock)
        self.store = Store(self.data)
        self.hook_id, secret = self.hooks.add("kaibo-test", receiver.url)
        receiver.secrets = [secret]

    def collect(self) -> int:
        return self.hooks.collect(self.store.current())

    def news(self, name: str) -> None:
        """A new and significant event."""
        path = self.data / "site" / "events.json"
        body = json.loads(path.read_text())
        body["events"].append(data.news(
            name, f"Test event {name}", self.clock().isoformat(timespec="seconds"),
            checked="corroborated", severity=0.9, companies=[], figures=None))
        data.save(path, body, "events")


@pytest.fixture
def world(tmp_path):
    clock = Clock()
    with Receiver(clock) as receiver:
        found = World(tmp_path, receiver, clock)
        assert found.collect() == 0  # the first run only remembers
        yield found


def test_the_first_run_sends_nothing_and_then_each_change_is_sent_once(world):
    assert world.hooks.deliver() == {"delivered": 0, "failed": 0, "given_up": 0}
    assert world.receiver.raw == []
    world.news("test-new-one")
    path = world.data / "site" / "impacts" / f"{data.FUEL}.json"
    body = json.loads(path.read_text())
    body["rows"][0][3] = data.effect(40e3, 9000, 40, 0)
    data.save(path, body, "impact")
    assert world.collect() == 2
    assert world.collect() == 0
    assert world.hooks.deliver()["delivered"] == 2
    assert world.hooks.deliver()["delivered"] == 0
    found = {e.payload["type"]: e for e in world.receiver.events}
    assert found.keys() == {"event.created", "assessment.changed"}
    assert found["event.created"].payload["data"]["event_id"] == "test-new-one"
    assert found["assessment.changed"].payload["data"]["largest"] == ["TSTA"]
    for e in found.values():
        assert e.event_id == e.payload["event_id"]
        assert e.schema_version == e.payload["schema_version"] == "1"


def test_a_failed_note_comes_again_with_the_same_ids(world):
    world.news("test-new-one")
    world.collect()
    world.receiver.broken = True
    assert world.hooks.deliver() == {"delivered": 0, "failed": 1, "given_up": 0}
    assert world.hooks.deliver() == {"delivered": 0, "failed": 0, "given_up": 0}  # not yet due
    world.receiver.broken = False
    world.clock.later(minutes=10)  # longer than a signature is good for
    assert world.hooks.deliver() == {"delivered": 1, "failed": 0, "given_up": 0}
    assert world.receiver.answers == [500, 200]
    (first, body), (second, again) = world.receiver.raw
    assert body == again
    for name in ("X-Kaibo-Intel-Delivery-Id", "X-Kaibo-Intel-Event-Id"):
        assert first[name] == second[name]
    assert int(second["X-Kaibo-Intel-Timestamp"]) - int(first["X-Kaibo-Intel-Timestamp"]) == 600
    assert first["X-Kaibo-Intel-Signature"] != second["X-Kaibo-Intel-Signature"]
    assert len(world.receiver.events) == 1


def test_a_double_and_a_changed_note_are_refused(world):
    world.news("test-new-one")
    world.collect()
    world.hooks.deliver()
    headers, body = world.receiver.raw[0]
    secrets, now = world.receiver.secrets, world.clock().timestamp()
    with pytest.raises(DuplicateEvent):
        verify(headers, body, secrets, now, world.receiver.seen)

    def post(head: dict[str, str], content: bytes) -> int:
        return httpx.post(world.receiver.url, headers=head, content=content).status_code

    assert post(headers, body) == 200  # so that the sender stops, but nothing is done twice
    assert post(headers, body.replace(b"test-new-one", b"test-new-two")) == 400
    assert post(headers | {"X-Kaibo-Intel-Event-Id": "chg_other"}, body) == 400
    assert post(headers | {"X-Kaibo-Intel-Delivery-Id": "dlv_other"}, body) == 400
    assert len(world.receiver.events) == 1
    world.clock.later(minutes=6)
    assert post(headers, body) == 400


def test_the_secret_is_changed_without_losing_a_note(world):
    old = world.receiver.secrets
    new = [world.hooks.rotate(world.hook_id)]
    world.news("test-one")
    world.collect()
    assert world.hooks.deliver()["delivered"] == 1  # the receiver still has the old one
    headers, body = world.receiver.raw[-1]
    assert verify(headers, body, new, world.clock().timestamp())
    world.clock.later(hours=25)
    world.news("test-two")
    world.collect()
    assert world.hooks.deliver()["failed"] == 1
    assert world.receiver.answers[-1] == 400  # the old one has ended
    world.receiver.secrets = [*old, *new]
    world.clock.later(minutes=2)
    assert world.hooks.deliver()["delivered"] == 1
    assert [e.payload["data"]["event_id"] for e in world.receiver.events] == [
        "test-one", "test-two"]
