"""Whatever happens to the API, the trading loop decides the same and never waits."""

import ast
import json
import os
import subprocess
import sys
import threading
import time
from datetime import UTC, datetime, timedelta
from pathlib import Path

import fixture_data as data
import pytest
from api_process import CLIENT_PATHS, HERE
from fault_server import FaultServer, http
from kaibo_client import trading
from kaibo_client.reader import Beside
from kaibo_intel_client import Client, PartUnavailable

TICKERS = ["TSTA", "TSTB", "TSTC"]
DAYS, PACE = 120, 0.002
SLOWEST_DAY = 0.5  # seconds; without waiting it is far below a millisecond


@pytest.fixture(scope="module")
def alone(tmp_path_factory):
    """The decisions without any reader. All others must be the same, byte for byte."""
    out = tmp_path_factory.mktemp("alone") / "decisions.jsonl"
    trading.run(TICKERS, DAYS, out)
    found = out.read_bytes()
    assert found.count(b'"enter"') > 5
    return found


class Trial:
    """The trading loop with a reader beside it."""

    def __init__(self, folder: Path, alone: bytes) -> None:
        self.folder, self.alone = folder, alone

    def run(self, url: str, key: str = "a-test-key", *, deadline: float = 2.0,
            every: float = 0.03, meanwhile=None, still_reading: bool = False):
        """Trades, checks the decisions, and returns all readings."""
        decisions, context = self.folder / "decisions.jsonl", self.folder / "context.jsonl"
        context.unlink(missing_ok=True)
        with Client(url, key, retries=1, backoff=0.01, read_timeout=30) as client:
            beside = Beside(client, TICKERS, context, every=every, deadline=deadline)

            def after_a_reading():  # so the first reading is always from before the change
                end = time.monotonic() + 10
                while not beside.readings and time.monotonic() < end:
                    time.sleep(0.01)
                time.sleep(DAYS * PACE / 3)
                meanwhile()

            change = threading.Thread(target=after_a_reading) if meanwhile else None
            beside.start()
            if change:
                change.start()
            longest = trading.run(TICKERS, DAYS, decisions, PACE)
            if still_reading:  # the loop is done while the first reading still hangs
                assert beside.readings == []
            assert decisions.read_bytes() == self.alone
            assert longest < SLOWEST_DAY
            if change:
                change.join()
            # One reading may have begun before the change. The one after it has seen it.
            wanted = len(beside.readings) + (2 if meanwhile else 1)
            end = time.monotonic() + 10
            while len(beside.readings) < wanted and time.monotonic() < end:
                time.sleep(0.01)
            assert len(beside.readings) >= wanted
            beside.stop(wait=deadline + 1)
        assert beside.readings
        kept = context.read_text()
        assert key not in kept
        assert len(kept.splitlines()) == len(beside.readings)
        return beside.readings

    @staticmethod
    def words(reading) -> set[str]:
        return {c.status.value for c in reading.values()}


@pytest.fixture
def trial(tmp_path, alone):
    return Trial(tmp_path, alone)


def test_reader_on_and_all_is_well(trial, api, key):
    readings = trial.run(api.url, key)
    assert all(trial.words(r) == {"ok"} for r in readings)


def test_server_is_down(trial, api):
    readings = trial.run("http://127.0.0.1:9")
    assert all(trial.words(r) == {"unavailable"} for r in readings)


@pytest.mark.parametrize("mode", ["hang", "drip_head", "drip_body"])
def test_server_hangs_or_drips(trial, mode):
    with FaultServer(mode) as server:
        readings = trial.run(server.url, deadline=1.0, still_reading=True)
        assert server.requests
    assert all(trial.words(r) == {"unavailable"} for r in readings)


@pytest.mark.parametrize("answer", [
    http("200 OK", b'{"data": '), http("200 OK", b"\x00\xff"), http("200 OK", b'{"status": 5}'),
    http("200 OK", b"[]"), http("500 Internal Server Error", b"oops"), b"not http at all\r\n\r\n",
    http("302 Found", b"", "Location: http://127.0.0.1:9/")],
    ids=["damaged", "binary", "wrong type", "wrong shape", "500", "not http", "redirect"])
def test_answers_that_make_no_sense(trial, answer):
    with FaultServer(answer) as server:
        readings = trial.run(server.url)
    assert all(trial.words(r) == {"unavailable"} for r in readings)


def test_an_answer_that_breaks_off(trial):
    with FaultServer("cut") as server:
        readings = trial.run(server.url)
    assert all(trial.words(r) == {"unavailable"} for r in readings)


def test_the_key_is_revoked_while_trading(trial, own_api):
    key_id, key = own_api.key("--per-minute", "6000")
    readings = trial.run(own_api.url, key, meanwhile=lambda: own_api.revoke(key_id))
    assert trial.words(readings[0]) == {"ok"}
    assert trial.words(readings[-1]) == {"unauthorised"}


def test_the_key_may_not_read_impacts(trial, api):
    readings = trial.run(api.url, api.key("--scope", "events:read", "--per-minute", "6000")[1])
    assert all(trial.words(r) == {"unauthorised"} for r in readings)


def test_the_limit_is_reached(trial, api):
    # Two requests for each ticker, so that one reading fits.
    readings = trial.run(api.url, api.key("--per-minute", str(2 * len(TICKERS)))[1])
    assert trial.words(readings[0]) == {"ok"}
    last = readings[-1].values()
    assert {c.status.value for c in last} == {"unavailable"}
    assert all("many requests" in c.reasons[0] for c in last)


def test_the_data_becomes_old(trial, own_api):
    def age():
        (own_api.data / "ledger.jsonl").unlink()
        data.build(own_api.data, hours_old=40)

    readings = trial.run(own_api.url, own_api.key("--per-minute", "6000")[1], meanwhile=age)
    assert trial.words(readings[0]) == {"ok"}
    last = readings[-1]
    assert trial.words(last) == {"stale"}
    assert all(c.positive is None and c.negative is None and not c.usable for c in last.values())


def test_parts_go_missing_or_are_damaged(trial, own_api):
    site = own_api.data / "site"
    key = own_api.key("--per-minute", "6000")[1]
    readings = trial.run(own_api.url, key, meanwhile=(site / "links.json").unlink)
    assert trial.words(readings[-1]) == {"partial"}
    assert "links" in readings[-1]["TSTA"].reasons[0]
    # The figures of one event are damaged: the others stay, and the gap is named.
    (site / "impacts" / f"{data.FUEL}.json").write_text('{"id": "te')
    readings = trial.run(own_api.url, key)
    assert trial.words(readings[-1]) == {"partial"}
    assert readings[-1]["TSTA"].negative is None
    assert readings[-1]["TSTA"].score is not None  # made before the damage
    assert any(data.FUEL in why for why in readings[-1]["TSTA"].reasons)
    readings = trial.run(own_api.url, key, meanwhile=(site / "impacts.json").unlink)
    assert trial.words(readings[-1]) == {"unavailable"}


@pytest.mark.parametrize("damage", [
    Path.unlink, lambda p: p.write_text('{"cards": ['), lambda p: p.write_text("{}"),
    lambda p: p.write_text(p.read_text().replace('"score": ', '"score": 1'))],
    ids=["missing", "cut off", "empty", "wrong score"])
def test_the_scorecards_are_missing_or_damaged(trial, own_api, damage):
    key = own_api.key("--per-minute", "6000")[1]
    path = own_api.data / "site" / "scorecards.json"
    readings = trial.run(own_api.url, key, meanwhile=lambda: damage(path))
    assert all(c.score is not None for c in readings[0].values())
    last = readings[-1]
    assert trial.words(last) == {"partial"}
    for c in last.values():
        assert (c.score, c.score_low, c.score_high, c.drivers) == (None, None, None, ())
        assert any(why.startswith("No score: ") for why in c.reasons)
    assert last["TSTA"].negative  # the figures do not need the scorecards
    with Client(own_api.url, key, retries=0) as client:
        for ask in (lambda: client.get_scorecard("TSTA"), client.list_scorecards,
                    lambda: client.get_company_network("TSTA")):
            with pytest.raises(PartUnavailable):
                ask()
        assert "scorecards" in {g.part for g in client.get_health().gaps}


def test_the_scorecards_are_old_and_the_rest_is_new(trial, own_api):
    path = own_api.data / "site" / "scorecards.json"

    def age():
        body = json.loads(path.read_text())
        old = (datetime.now(UTC) - timedelta(days=5)).isoformat()
        data.save(path, body | {"generated_at": old}, "scorecards")

    readings = trial.run(own_api.url, own_api.key("--per-minute", "6000")[1], meanwhile=age)
    last = readings[-1]
    assert trial.words(last) == {"partial"}
    assert all(c.score is None and "too old" in c.reasons[-1] for c in last.values())


def test_the_server_is_killed_in_the_middle_and_comes_back(trial, own_api):
    key = own_api.key("--per-minute", "6000")[1]
    readings = trial.run(own_api.url, key, meanwhile=own_api.kill)
    assert trial.words(readings[0]) == {"ok"}
    assert trial.words(readings[-1]) == {"unavailable"}
    own_api.start()
    assert trial.words(trial.run(own_api.url, key)[-1]) == {"ok"}


@pytest.mark.parametrize("mode", ["ok", "hang", "down"])
def test_each_in_its_own_process_and_the_reader_is_killed(tmp_path, alone, api, key, mode):
    """The way it would really run: two programs that share nothing."""
    context, decisions = tmp_path / "context.jsonl", tmp_path / "decisions.jsonl"
    clean = {"PATH": os.environ["PATH"]}
    with FaultServer("hang") as server:
        url = {"ok": api.url, "hang": server.url, "down": "http://127.0.0.1:9"}[mode]
        reader = subprocess.Popen(
            [sys.executable, "-m", "kaibo_client.reader", "--url", url, "--out", str(context),
             "--every", "0.05", *TICKERS],
            env=clean | {"KAIBO_INTEL_API_KEY": key, "PYTHONPATH": ":".join(map(str, CLIENT_PATHS))})
        try:
            end = time.monotonic() + 20
            ready = (lambda: server.requests) if mode == "hang" else context.exists
            while not ready() and time.monotonic() < end:
                time.sleep(0.01)
            assert ready()
            loop = subprocess.Popen(
                [sys.executable, "-m", "kaibo_client.trading", "--out", str(decisions), "--days",
                 str(DAYS), "--pace", "0.01", *TICKERS],
                env=clean | {"PYTHONPATH": str(CLIENT_PATHS[0])})  # it cannot even find the client
            time.sleep(0.3)
            assert loop.poll() is None
            assert reader.poll() is None
        finally:
            reader.kill()
            reader.wait(10)
        assert loop.wait(20) == 0
    assert decisions.read_bytes() == alone
    if mode != "hang":
        first = json.loads(context.read_text().splitlines()[0])["context"]
        assert {c["status"] for c in first.values()} == {"ok" if mode == "ok" else "unavailable"}


def test_the_trading_module_does_not_import_the_client():
    source = Path(trading.__file__)
    names = set()
    for node in ast.walk(ast.parse(source.read_text())):
        if isinstance(node, ast.Import):
            names |= {a.name.split(".")[0] for a in node.names}
        elif isinstance(node, ast.ImportFrom):
            assert node.level == 0
            names.add(node.module.split(".")[0])
    assert names <= set(sys.stdlib_module_names)
    # And what is really loaded when it runs.
    done = subprocess.run(
        [sys.executable, "-c", "import sys, kaibo_client.trading; print(*sys.modules)"], check=True,
        capture_output=True, text=True,
        env={"PYTHONPATH": ":".join(map(str, CLIENT_PATHS))})
    loaded = {m.split(".")[0] for m in done.stdout.split()}
    assert not loaded & {"kaibo_intel_client", "globalintel", "httpx", "pydantic"}
    assert "kaibo_client.reader" not in done.stdout


def test_the_programs_import_only_the_client():
    for path in (HERE.parent / "kaibo_client").glob("*.py"):
        for node in ast.walk(ast.parse(path.read_text())):
            names = [a.name for a in node.names] if isinstance(node, ast.Import) else (
                [node.module] if isinstance(node, ast.ImportFrom) and not node.level else [])
            for name in names:
                top = name.split(".")[0]
                assert top in sys.stdlib_module_names or top == "kaibo_intel_client", path
