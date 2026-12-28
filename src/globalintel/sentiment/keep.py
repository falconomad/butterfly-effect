"""Saves HOME/sentiment.db to a shared folder and brings it back. Apart from the engine's saved state."""

from __future__ import annotations

import contextlib
import gzip
import hashlib
import json
import shutil
import sqlite3
import tempfile
from datetime import UTC, datetime
from pathlib import Path

from .db import FILE

KEEP = 2
PART = 400 << 20      # the shared folder takes no file over 500 MB


def _hash(path: Path) -> str:
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def _versions(shared: Path) -> list[dict]:
    """Newest first. The description is written last, so a version without it is not complete."""
    found = [json.loads(p.read_text(encoding="utf-8")) for p in shared.glob("sentiment-*.json")]
    return sorted((f for f in found if all((shared / name).exists() for name in f["files"])), key=lambda f: f["version"], reverse=True)


def _articles(path: Path) -> int:
    with contextlib.closing(sqlite3.connect(path)) as db:
        return db.execute("SELECT count(*) FROM article").fetchone()[0]


def save(home: Path, shared: Path) -> dict:
    shared.mkdir(parents=True, exist_ok=True)
    before = _versions(shared)
    with tempfile.TemporaryDirectory() as folder:
        copy = Path(folder) / FILE
        with contextlib.closing(sqlite3.connect(home / FILE)) as a, contextlib.closing(sqlite3.connect(copy)) as b:
            a.backup(b)
            b.execute("PRAGMA journal_mode=DELETE")
        count = _articles(copy)
        if before and count < before[0]["articles"]:
            raise SystemExit(f"This database has {count} articles, the saved one has {before[0]['articles']}. Nothing was saved.")
        version = f"{datetime.now(UTC):%Y%m%dT%H%M%SZ}"
        zipped = Path(folder) / f"sentiment-{version}.db.gz"
        with copy.open("rb") as raw, gzip.open(zipped, "wb", compresslevel=6) as out:
            shutil.copyfileobj(raw, out, 1 << 20)
        files = {}
        with zipped.open("rb") as raw:
            while piece := raw.read(PART):
                name = f"{zipped.name}.{len(files)}"
                files[name] = hashlib.sha256(piece).hexdigest()
                (shared / name).write_bytes(piece)
        if any(_hash(shared / name) != total for name, total in files.items()):
            for name in files:
                (shared / name).unlink()
            raise SystemExit("The copy in the shared folder differs from the original. Nothing was saved.")
    about = {"version": version, "files": files, "articles": count}
    (shared / f"sentiment-{version}.json").write_text(json.dumps(about), encoding="utf-8")
    for old in _versions(shared)[KEEP:]:
        (shared / f"sentiment-{old['version']}.json").unlink()
        for name in old["files"]:
            (shared / name).unlink()
    return about


def load(home: Path, shared: Path) -> dict:
    """The newest sound version, unless what is here already has as many articles."""
    found = _versions(shared)
    if not found:
        raise SystemExit(f"There is no saved database in {shared}.")
    home.mkdir(parents=True, exist_ok=True)
    if (home / FILE).exists() and _articles(home / FILE) >= found[0]["articles"]:
        return found[0] | {"already_here": True}
    for about in found:
        if any(_hash(shared / name) != total for name, total in about["files"].items()):
            continue
        part, zipped = home / f"{FILE}.part", home / f"{FILE}.gz.part"
        with zipped.open("wb") as out:
            for name in about["files"]:
                out.write((shared / name).read_bytes())
        with gzip.open(zipped, "rb") as raw, part.open("wb") as out:
            shutil.copyfileobj(raw, out, 1 << 20)
        zipped.unlink()
        for ending in ("-wal", "-shm"):
            (home / f"{FILE}{ending}").unlink(missing_ok=True)
        part.replace(home / FILE)
        return about
    raise SystemExit("Every saved version is damaged. Nothing was changed.")
