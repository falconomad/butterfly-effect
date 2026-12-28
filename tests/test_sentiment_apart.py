"""The sentiment module and the engine do not touch each other's figures."""

import ast
import json
import shutil
import sqlite3
from pathlib import Path

from globalintel import network_page
from globalintel.sentiment import HOME, ROOT
from globalintel.sentiment import db as store

CODE = ROOT / "src" / "globalintel"
SHARED = {"health", "event_rules", "http", "sources", "webapi"}     # paths, text cleaning, download, news format, API keys


def imports(path: Path) -> set[str]:
    """Modules of this program that a file imports, as paths from globalintel."""
    out, here = set(), path.relative_to(CODE).parts[:-1]
    for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
        if isinstance(node, ast.ImportFrom):
            base = here[:len(here) - node.level + 1] if node.level else ()
            whole = (*base, *(node.module or "").split(".")) if node.level else tuple((node.module or "").split("."))
            if not node.level:
                if whole[0] != "globalintel":
                    continue
                whole = whole[1:]
            whole = tuple(p for p in whole if p)
            out |= {"/".join(whole)} if whole else {a.name for a in node.names}
        elif isinstance(node, ast.Import):
            out |= {a.name.removeprefix("globalintel.") for a in node.names if a.name.startswith("globalintel")}
    return out


def test_sentiment_uses_only_small_shared_parts():
    for path in (CODE / "sentiment").glob("*.py"):
        used = {i.split("/")[0] for i in imports(path)} - {"sentiment"}
        assert used <= SHARED, f"{path.name} uses {used - SHARED}"


def test_nothing_in_the_engine_uses_sentiment():
    for path in CODE.rglob("*.py"):
        if "sentiment" not in path.relative_to(CODE).parts:
            assert not any(i.split("/")[0] == "sentiment" for i in imports(path)), path


def test_its_data_is_in_a_folder_and_a_database_of_its_own(tmp_path):
    from globalintel.health import DATA
    assert DATA not in (HOME, *HOME.parents) and store.FILE != "engine.db"
    store.connect(tmp_path).close()
    assert sorted(p.name for p in tmp_path.iterdir() if not p.name.endswith(("-wal", "-shm"))) == ["sentiment.db"]


def test_no_table_of_the_module_can_place_an_order_or_hold_a_score_of_the_engine(tmp_path):
    db = store.connect(tmp_path)
    tables = {n for (n,) in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    assert tables == {"slot", "article", "mention", "tone", "snapshot", "flag", "job"}
    words = " ".join(p.read_text(encoding="utf-8").lower() for p in (CODE / "sentiment").glob("*.py"))
    assert not any(w in words for w in ("alpaca", "scorecards.json", "engine.db", "api.openai", "anthropic"))


def test_the_page_takes_the_files_only_when_they_are_there(tmp_path):
    out = tmp_path / "page"
    out.mkdir()
    assert network_page.sentiment(out, tmp_path / "sentiment") is False
    (out / "sentiment").mkdir()
    (out / "sentiment" / "old.json").write_text("{}")
    assert network_page.sentiment(out, tmp_path / "sentiment") is False and (out / "sentiment" / "old.json").exists()
    made = tmp_path / "sentiment" / "out"
    made.mkdir(parents=True)
    (made / "overview.json").write_text(json.dumps({"form": 1}))
    assert network_page.sentiment(out, tmp_path / "sentiment") is True
    assert [p.name for p in (out / "sentiment").iterdir()] == ["overview.json"]


def test_the_engines_start_file_does_not_change_with_sentiment(tmp_path):
    """The page's own data is the same with and without the module."""
    data = tmp_path / "live"
    (data / "site").mkdir(parents=True)
    (data / "site" / "scorecards.json").write_text(json.dumps({
        "generated_at": "2026-12-28T12:00:00+00:00", "compared_with": None, "coverage": {}, "cards": []}))
    network_page.build(data, tmp_path / "a")
    (tmp_path / "sentiment" / "out").mkdir(parents=True)
    (tmp_path / "sentiment" / "out" / "overview.json").write_text("{}")
    network_page.build(data, tmp_path / "b")
    assert (tmp_path / "a" / "start.json").read_bytes() == (tmp_path / "b" / "start.json").read_bytes()
    assert (tmp_path / "b" / "sentiment").is_dir() and not (tmp_path / "a" / "sentiment").exists()
    shutil.rmtree(tmp_path / "a")


def test_history_of_the_engine_is_not_opened(tmp_path):
    """connect() makes its own file and leaves a database beside it alone."""
    with sqlite3.connect(tmp_path / "engine.db") as other:
        other.execute("CREATE TABLE event (id)")
    before = (tmp_path / "engine.db").read_bytes()
    store.connect(tmp_path).close()
    assert (tmp_path / "engine.db").read_bytes() == before
