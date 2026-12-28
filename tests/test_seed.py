"""What goes into the public branch for the hourly run, and what must not."""

import json
import sqlite3
from datetime import UTC, datetime

import pytest

from globalintel import seed
from globalintel.store import Store


@pytest.fixture
def data(tmp_path):
    live = tmp_path / "live"
    for folder in ("live/site/impacts", "live/shocks", "impact", "prices"):
        (tmp_path / folder).mkdir(parents=True)
    Store(live / "engine.db")
    now = datetime.now(UTC).isoformat()
    with sqlite3.connect(live / "engine.db") as db:
        names = [r[1] for r in db.execute("PRAGMA table_info(document)")]
        for n, (source, at) in enumerate([("gdelt", now), ("gdelt", "2020-01-01"), ("ofac_sdn", now)]):
            row = {name: f"{name}{n}" for name in names} | {
                "source": source, "published_at": at, "version": 1, "payload": "{}"}
            row.pop("id", None)
            db.execute(f"INSERT INTO document ({','.join(row)}) VALUES ({','.join('?' * len(row))})",
                       list(row.values()))
    sqlite3.connect(live / "events_index.db").execute("CREATE TABLE slot (name TEXT)")
    for name in (*seed.FILES, *(f"site/{n}" for n in seed.SITE), "site/impacts/a.json", "shocks/a.json"):
        (live / name).write_text("{}")
    for name in seed.BESIDE:
        (tmp_path / "impact" / name).write_text("x")
    (live / "series.parquet").write_text("prices")
    (tmp_path / "prices" / "daily.parquet").write_text("prices")
    return live


def test_there_and_back(data, tmp_path):
    out, new = tmp_path / "out", tmp_path / "new" / "live"
    seed.pack(data, out)
    assert not [p for p in out.rglob("*") if p.suffix == ".parquet" or "price" in p.name]
    seed.unpack(out, new)
    with sqlite3.connect(new / "engine.db") as db:
        assert [r[0] for r in db.execute("SELECT source FROM document")] == ["gdelt"]
        with pytest.raises(sqlite3.IntegrityError):    # the guard of the store is back
            db.execute("DELETE FROM document")
    assert (new.parent / "impact" / "members.csv").exists()
    with sqlite3.connect(data / "engine.db") as db:    # and the original is untouched
        assert db.execute("SELECT count(*) FROM document").fetchone()[0] == 3
    with pytest.raises(SystemExit):
        seed.unpack(out, new)    # never over a state


def test_numbers_from_share_prices_stay_here(data, tmp_path):
    (data / "site" / "market_view.json").write_text(json.dumps({"numbers": True}))
    with pytest.raises(SystemExit, match="share prices"):
        seed.pack(data, tmp_path / "out")


def test_a_file_too_large_for_github_is_named(data, tmp_path, monkeypatch):
    monkeypatch.setattr(seed, "LARGEST", 10)
    with pytest.raises(SystemExit, match="too large"):
        seed.pack(data, tmp_path / "out")
