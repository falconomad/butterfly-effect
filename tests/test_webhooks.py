"""Notes to other programs. Nothing leaves the machine: names and answers are faked."""

import hashlib
import hmac
import json
import socket
from datetime import timedelta

import httpx
import pytest
from api_data import EXPORT, FUEL, NEWS, NEXT, NOW, change, link, links, make, measures, news, write

from globalintel.webapi import webhooks as wh
from globalintel.webapi.domain import Store

URL = "https://hooks.example.org/in"
PUBLIC = "93.184.216.34"


@pytest.fixture(autouse=True)
def names(monkeypatch):
    """The only names that exist, and where they lead."""
    known = {"hooks.example.org": PUBLIC, "inside.example.org": "10.0.0.7",
             "localhost": "127.0.0.1"}

    def lookup(host, port, **_):
        try:
            return [(0, 0, 0, "", (known.get(host) or str(wh.ipaddress.ip_address(host)), port))]
        except ValueError:
            raise socket.gaierror from None
    monkeypatch.setattr(wh.socket, "getaddrinfo", lookup)
    return known


class World:
    def __init__(self, folder):
        self.live, self.at = make(folder / "live"), NOW
        self.hooks = wh.Hooks(folder / "state", "production", lambda: self.at)
        self.id, self.secret = self.hooks.add("kaibo", URL)
        self.answers, self.got = [], []

    def collect(self):
        return self.hooks.collect(Store(self.live, lambda: self.at).current())

    def deliver(self):
        def answer(request):
            self.got.append(request)
            said = self.answers.pop(0) if self.answers else 200
            if isinstance(said, Exception):
                raise said
            return httpx.Response(said)
        return self.hooks.deliver(httpx.Client(transport=httpx.MockTransport(answer)))

    def notes(self):
        self.got.clear()
        self.deliver()
        return [json.loads(r.content) for r in self.got]

    def status(self, name, word):
        """Another status for a measure, as a new run would write it."""
        path = self.live / "shocks" / f"{name}.json"
        write(path, json.loads(path.read_text()) | {"status": word, "as_of": "2026-12-26"})


@pytest.fixture
def world(tmp_path):
    made = World(tmp_path)
    assert made.collect() == 0  # the first run only remembers
    return made


# ---------------------------------------------------------------- what is news


def test_the_first_run_sends_nothing_and_no_change_is_no_news(world):
    assert world.notes() == [] and world.collect() == 0
    change(world.live, "events", generated_at="2026-12-26T11:30:00+00:00")
    assert world.collect() == 0


def test_each_kind_of_change(world):
    events = [news("ev-strait", NEWS[0]["title"], "resource_disruption", ["QA"], 0.9,
                   impact_id=FUEL, companies=["AIRX"], status="escalating"),
              news("ev-china", NEWS[1]["title"], "disaster", ["CN"], 0.8, status="resolved"),
              NEWS[2], news("ev-big", "A new war", severity=0.7),
              news("ev-small", "x", severity=0.3)]
    change(world.live, "events", events=events)
    change(world.live, "links", links=[*links(), link("SHPX", "country:DE", "plant_in")])
    body = measures()[FUEL][1]
    body["rows"][0][3][3] = [9000, 100, 0]  # the airline pays ten times as much
    write(world.live / "site" / "impacts" / f"{FUEL}.json", body)
    scores = json.loads((world.live / "site" / "scorecards.json").read_text())
    first = next(c for c in scores["cards"] if c["score"] is not None)
    was = first["score"]
    first["score"] = was + 10
    write(world.live / "site" / "scorecards.json", scores)
    assert world.collect() == 6
    found = {n["type"]: n for n in world.notes()}
    assert set(found) == set(wh.TYPES)
    assert found["score.changed"]["data"]["largest"] == [
        {"ticker": first["ticker"], "score": was + 10, "previous": was}]
    assert found["event.created"]["data"]["event_id"] == "ev-big"
    assert found["event.escalated"]["data"]["previous_status"] == "new"
    assert found["event.resolved"]["data"]["event_id"] == "ev-china"
    assert found["exposure.changed"]["data"]["tickers"] == ["SHPX"]
    moved = found["assessment.changed"]["data"]
    assert (moved["companies_changed"], moved["largest"]) == (1, ["AIRX"])
    assert all(n["schema_version"] == "1" and n["data_version"] for n in found.values())


def test_a_measure_that_ends_is_resolved(world):
    world.status(EXPORT, "ended")
    assert world.collect() == 1
    note = world.notes()[0]
    assert (note["type"], note["data"]["event_id"]) == ("event.resolved", EXPORT)


def test_a_hook_gets_only_the_types_it_asked_for(world):
    world.hooks.disable(world.id)
    world.hooks.add("other", URL, ["event.resolved"])
    change(world.live, "events", events=[*NEWS, news("ev-big", "A new war", severity=0.9)])
    assert world.collect() == 0
    with pytest.raises(ValueError, match="unknown type"):
        world.hooks.add("other", URL, ["trade.now"])


@pytest.mark.parametrize("part", ["impacts", "events", "links", "companies", f"impacts/{FUEL}"])
def test_a_missing_part_is_no_news_and_neither_is_its_return(world, part):
    path = world.live / "site" / f"{part}.json"
    held = path.read_text()
    path.write_text("{half")
    assert world.collect() == 0
    path.write_text(held)
    assert world.collect() == 0 and world.notes() == []


def test_what_changed_during_a_gap_is_still_told(world):
    path = world.live / "site" / "impacts.json"
    held = path.read_text()
    path.unlink()
    change(world.live, "events", events=[*NEWS, news("ev-big", "A new war", severity=0.9)])
    assert world.collect() == 0
    path.write_text(held)
    assert world.collect() == 1
    assert world.notes()[0]["data"]["event_id"] == "ev-big"


def test_an_event_that_was_joined_with_another_is_not_new(world):
    change(world.live, "events", events=[*NEWS, news("ev-merged", "Old id", severity=0.9)])
    assert world.collect() == 0


# ---------------------------------------------------------------- sending


def test_the_same_change_is_sent_once(world):
    world.status(NEXT, "withdrawn")
    assert world.collect() == 1
    world.status(NEXT, "proposed")
    assert world.collect() == 0
    world.status(NEXT, "withdrawn")
    assert world.collect() == 0  # the same change of the same day
    assert len(world.notes()) == 1 and world.notes() == []


def test_the_signature_can_be_checked(world):
    world.status(EXPORT, "ended")
    world.collect()
    world.deliver()
    sent = world.got[0]
    head = sent.headers
    text = f"{head['x-kaibo-intel-timestamp']}.{head['x-kaibo-intel-delivery-id']}.".encode() + sent.content
    right = hmac.new(world.secret.encode(), text, hashlib.sha256).hexdigest()
    assert head["x-kaibo-intel-signature"] == f"v1={right}"
    assert head["x-kaibo-intel-event-id"] == json.loads(sent.content)["event_id"]
    # To the address that was checked, under the name that was given.
    assert sent.url.host == PUBLIC and head["host"] == "hooks.example.org"
    assert sent.extensions["sni_hostname"] == "hooks.example.org"


def test_tries_get_rarer_and_then_stop(world):
    world.status(EXPORT, "ended")
    world.collect()
    ids = set()
    for n, wait in enumerate(wh.WAITS):
        world.at += wait - timedelta(seconds=1)
        if n:
            assert world.deliver() == {"delivered": 0, "failed": 0, "given_up": 0}
        world.at += timedelta(seconds=1)
        world.answers = [500 if n % 2 else httpx.ConnectError("no")]
        last = n == len(wh.WAITS) - 1
        assert world.deliver() == {"delivered": 0, "failed": int(not last), "given_up": int(last)}
        ids.add(world.got[-1].headers["x-kaibo-intel-delivery-id"])
    assert len(ids) == 1 and len(world.got) == len(wh.WAITS)
    world.at += timedelta(days=30)
    assert world.notes() == []
    assert [(r["given_up"], r["waiting"]) for r in world.hooks.listed()] == [(1, 0)]


def test_a_later_try_can_work_and_a_redirect_is_no_success(world):
    world.status(EXPORT, "ended")
    world.collect()
    world.answers = [302]
    assert world.deliver()["failed"] == 1
    world.at += timedelta(minutes=1)
    assert world.deliver()["delivered"] == 1
    assert world.hooks.listed()[0]["delivered"] == 1


def test_a_new_secret_and_the_old_one_for_a_day(world):
    fresh = world.hooks.rotate(world.id)

    def signs(name):
        world.status(name, "ended")
        world.collect()
        world.deliver()
        return world.got[-1].headers["x-kaibo-intel-signature"].split(",")
    assert fresh != world.secret and len(signs(EXPORT)) == 2
    world.at += timedelta(hours=25)
    assert len(signs(NEXT)) == 1
    for act in (world.hooks.rotate, world.hooks.disable):
        with pytest.raises(ValueError, match="no active webhook"):
            act("whk_none")
    world.hooks.disable(world.id)
    with pytest.raises(ValueError, match="no active webhook"):
        world.hooks.rotate(world.id)


def test_secrets_are_not_listed_and_the_file_is_private(world):
    assert world.secret not in str(world.hooks.listed())
    assert (world.hooks.state / "webhooks.db").stat().st_mode & 0o077 == 0


# ---------------------------------------------------------------- where a note may go


@pytest.mark.parametrize("url", [
    "https://inside.example.org/x", "https://localhost/x", "https://127.0.0.1/x",
    "https://169.254.169.254/latest", "https://192.168.1.1/x", "https://[::1]/x",
    "https://[::ffff:10.0.0.1]/x", "https://0.0.0.0/x"])
def test_private_networks_are_refused(world, url):
    with pytest.raises(ValueError, match="private network"):
        world.hooks.add("kaibo", url)


@pytest.mark.parametrize("url", [
    "http://hooks.example.org/in", "ftp://hooks.example.org", "https://a:b@hooks.example.org/",
    "https://", "https://nowhere.example.org/"])
def test_other_addresses_are_refused(world, url):
    with pytest.raises(ValueError):
        world.hooks.add("kaibo", url)


def test_on_a_developer_machine_plain_http_is_fine(tmp_path):
    assert wh.safe_address("http://localhost:9/x", "development") == ("localhost", "127.0.0.1")
    with pytest.raises(ValueError, match="private network"):
        wh.safe_address("http://inside.example.org/x", "development")


def test_a_name_that_moves_inside_later_is_not_followed(world, names):
    world.status(EXPORT, "ended")
    world.collect()
    names["hooks.example.org"] = "10.0.0.9"
    assert world.deliver()["failed"] == 1 and not world.got


def test_the_real_command(tmp_path, capsys):
    from globalintel.webapi.__main__ import main
    live = make(tmp_path / "live", score=False)
    base = ["--state", str(tmp_path / "s"), "webhooks"]
    assert main([*base, "add", "--service", "kaibo", "--url", URL, "--type", "event.created"]) == 0
    assert "secret whsec_" in capsys.readouterr().out
    assert main([*base, "run", "--data", str(live)]) == 0
    assert "0 new notes" in capsys.readouterr().out
    assert main([*base, "list"]) == 0 and "whsec_" not in capsys.readouterr().out
    assert main([*base, "disable"]) == 2


def test_a_change_that_comes_back_is_sent_again(world):
    more = [*links(), link("SHPX", "country:DE", "plant_in")]
    for n, found in enumerate((more, links(), more)):
        change(world.live, "links", links=found, generated_at=f"2026-12-26T11:3{n}:00+00:00")
        assert world.collect() == 1
    assert len({n["event_id"] for n in world.notes()}) == 3
