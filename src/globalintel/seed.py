"""The part of the state that the hourly news run needs, small and without share prices.

    python -m globalintel.seed pack DATA OUT      # writes the files that go to the branch engine-state
    python -m globalintel.seed unpack IN DATA     # a new working folder from them

The repository is public. So only listed files go in, and only listed sources of documents. A price
of a share is in none of them. See docs/hourly.md.
"""

from __future__ import annotations

import argparse
import gzip
import json
import shutil
import sqlite3
import tempfile
from contextlib import closing
from datetime import UTC, datetime, timedelta
from pathlib import Path

from . import archive
from .page_files import about

SITE = ("companies.json", "links.json", "chains.json", "relations.json", "impacts.json", "events.json",
        "storylines.json",
        "market_view.json")    # market_view.json holds words and ranks only, as the public page
FILES = ("event_edits.json", "score_history.json")
BESIDE = ("members.csv", "names.json")    # in the folder impact next to DATA
LEFT_OUT = ("ofac_sdn", "ofac_consolidated", "screening_list", "ofac_change_text")    # whole lists of names
DAYS = 45     # older documents are not looked at by the events
LARGEST = 95_000_000    # GitHub takes no file over 100 MB


def _database(source: Path, target: Path, days: int | None) -> None:
    with tempfile.TemporaryDirectory() as folder:
        copy = Path(folder) / "copy.db"
        with closing(sqlite3.connect(f"file:{source}?mode=ro", uri=True)) as old, \
                closing(sqlite3.connect(copy)) as new:
            old.backup(new)
            if days:
                since = (datetime.now(UTC) - timedelta(days=days)).isoformat()
                marks = ",".join("?" * len(LEFT_OUT))
                # The store is append-only by triggers. This is a copy, so it may be made smaller, and
                # the triggers are put back.
                guards = new.execute("SELECT name, sql FROM sqlite_master WHERE type='trigger'").fetchall()
                for name, _ in guards:
                    new.execute(f'DROP TRIGGER "{name}"')
                new.execute(f"DELETE FROM document WHERE source IN ({marks}) OR published_at < ?",
                            (*LEFT_OUT, since))
                new.execute("DELETE FROM job_run")
                for _, sql in guards:
                    new.execute(sql)
                new.commit()
            new.execute("PRAGMA journal_mode=DELETE")
            new.execute("VACUUM")
        with copy.open("rb") as data, gzip.open(target, "wb", compresslevel=6) as out:
            shutil.copyfileobj(data, out)
    if target.stat().st_size > LARGEST:
        raise SystemExit(f"error: {target.name} is too large for GitHub")


def pack(data: Path, out: Path) -> dict:
    if out.exists() and any(out.iterdir()):
        raise SystemExit(f"error: {out} is not empty")
    for folder in ("site/impacts", "shocks", "impact"):
        (out / folder).mkdir(parents=True, exist_ok=True)
    _database(data / "engine.db", out / "engine.db.gz", DAYS)
    _database(data / "events_index.db", out / "events_index.db.gz", None)
    for name in FILES:
        shutil.copyfile(data / name, out / name)
    for name in SITE:
        shutil.copyfile(data / "site" / name, out / "site" / name)
    # What the daily run knows about the sources, in the form of the public page, without error texts.
    (out / "site" / "about_daily.json").write_text(json.dumps(about(data / "site")), encoding="utf-8")
    (out / "score_archive").mkdir()
    for path in archive.files(data)[-60:]:    # so that an hourly run does not write a day again
        shutil.copyfile(path, out / "score_archive" / path.name)
    for name in BESIDE:
        shutil.copyfile(data.parent / "impact" / name, out / "impact" / name)
    for path in sorted((data / "site" / "impacts").glob("*.json")):
        shutil.copyfile(path, out / "site" / "impacts" / path.name)
    for path in sorted((data / "shocks").glob("*.json")):
        shutil.copyfile(path, out / "shocks" / path.name)
    if json.loads((out / "site" / "market_view.json").read_text(encoding="utf-8")).get("numbers"):
        raise SystemExit("error: market_view.json holds numbers from share prices")
    files = [p for p in out.rglob("*") if p.is_file()]
    return {"files": len(files), "megabytes": round(sum(p.stat().st_size for p in files) / 1e6, 1)}


def unpack(source: Path, data: Path) -> dict:
    if (data / "engine.db").exists():
        raise SystemExit(f"error: {data} holds a state already")
    data.mkdir(parents=True, exist_ok=True)
    shutil.copytree(source / "impact", data.parent / "impact", dirs_exist_ok=True)
    for name in ("site", "shocks", *(["score_archive"] if (source / "score_archive").exists() else [])):
        shutil.copytree(source / name, data / name, dirs_exist_ok=True)
    for name in FILES:
        shutil.copyfile(source / name, data / name)
    for name in ("events_index.db", "engine.db"):    # engine.db last: it says that all is there
        with gzip.open(source / f"{name}.gz") as packed, (data / f"{name}.part").open("wb") as out:
            shutil.copyfileobj(packed, out)
        (data / f"{name}.part").replace(data / name)
    return {"unpacked": str(data)}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("what", choices=("pack", "unpack"))
    parser.add_argument("source", type=Path)
    parser.add_argument("target", type=Path)
    args = parser.parse_args()
    print(json.dumps((pack if args.what == "pack" else unpack)(args.source, args.target)))


if __name__ == "__main__":
    main()
