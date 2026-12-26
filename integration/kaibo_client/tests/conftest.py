"""Sets the paths, and gives the tests a real API over invented data."""

import sys
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
for folder in (HERE, HERE.parent, ROOT / "sdk/python/src", ROOT / "sdk/python/tests", ROOT / "src"):
    if str(folder) not in sys.path:
        sys.path.insert(0, str(folder))

from api_process import start


@pytest.fixture(scope="session")
def api(tmp_path_factory):
    """One server for all tests that only read."""
    found = start(tmp_path_factory.mktemp("api"))
    yield found
    found.kill()


@pytest.fixture(scope="session")
def key(api):
    return api.key("--per-minute", "6000")[1]


@pytest.fixture
def own_api(tmp_path):
    """A server that the test may damage."""
    found = start(tmp_path)
    yield found
    found.kill()
