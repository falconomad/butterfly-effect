"""Starts the real API as its own process."""

from __future__ import annotations

import os
import re
import signal
import socket
import subprocess
import sys
import time
from pathlib import Path

import fixture_data

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
CLIENT_PATHS = [HERE.parent, ROOT / "sdk/python/src"]  # all that the kaibo program needs


class Api:
    """`python -m globalintel.webapi` with its own state folder."""

    def __init__(self, home: Path) -> None:
        self.home, self.data, self.process = home, home / "data", None
        with socket.create_server(("127.0.0.1", 0)) as free:
            self.port = free.getsockname()[1]
        self.url = f"http://127.0.0.1:{self.port}"

    def command(self, *args: str) -> list[str]:
        return [sys.executable, "-m", "globalintel.webapi", "--state", str(self.home / "state"),
                *args]

    @property
    def env(self) -> dict[str, str]:
        clean = {k: v for k, v in os.environ.items() if not k.startswith("KAIBO_INTEL_")}
        return clean | {"PYTHONPATH": str(ROOT / "src")}

    def key(self, *args: str) -> tuple[str, str]:
        """(id, key) of a new key."""
        out = subprocess.run(self.command("keys", "create", "--service", "kaibo-test", *args),
                             env=self.env, capture_output=True, text=True, check=True).stdout
        key_id, key = (re.search(rf"^{w} +(\S+)", out, re.MULTILINE)[1] for w in ("id", "key"))
        return key_id, key

    def revoke(self, key_id: str) -> None:
        subprocess.run(self.command("keys", "revoke", key_id), env=self.env, check=True,
                       capture_output=True)

    def start(self) -> None:
        self.process = subprocess.Popen(
            self.command("serve", "--data", str(self.data), "--port", str(self.port),
                         "--audit-log", str(self.home / "audit.jsonl")),
            env=self.env, stdout=subprocess.DEVNULL, stderr=(self.home / "server.log").open("w"))
        for _ in range(300):
            if self.process.poll() is not None:
                break
            try:
                socket.create_connection(("127.0.0.1", self.port), timeout=0.2).close()
                return
            except OSError:
                time.sleep(0.05)
        raise RuntimeError((self.home / "server.log").read_text())

    def kill(self) -> None:
        if self.process and self.process.poll() is None:
            self.process.send_signal(signal.SIGKILL)
            self.process.wait(10)


def start(home: Path) -> Api:
    api = Api(home)
    fixture_data.build(api.data)
    api.start()
    return api
