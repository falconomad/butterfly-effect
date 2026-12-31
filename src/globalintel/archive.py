"""Keeps scores as they were. Files in DATA/score_archive are written once and never changed.

One file per day and version of the method: the first scores made that day under that version. So a new
method starts a new file, and old scores stay what they were. Each file holds a fingerprint of its content."""

from __future__ import annotations

import gzip
import hashlib
import json
import re
from pathlib import Path

FOLDER = "score_archive"
NAME = re.compile(r"(\d{4}-\d\d-\d\d)_v(\w+)\.json\.gz")


def small(card: dict) -> dict:
    """What is needed to explain the score later, without texts that can be looked up by event id."""
    return {**{k: card.get(k) for k in ("score", "score_low", "score_high", "positive", "negative", "confidence",
                                        "score_without_news")},
            "drivers": [[d["event_id"], d["kind"], d["up"], d["down"], d.get("counted", 1.0)] for d in card["drivers"]]}


def fingerprint(cards: dict) -> str:
    return hashlib.sha256(json.dumps(cards, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def keep(data: Path, made: dict) -> Path | None:
    """Writes the scores of this day, if this day and version have no file yet."""
    path = data / FOLDER / f"{made['generated_at'][:10]}_v{made['version']}.json.gz"
    if path.exists():
        return None
    cards = {c["ticker"]: small(c) for c in made["cards"]}
    body = {"generated_at": made["generated_at"], "version": made["version"], "sha256": fingerprint(cards),
            "cards": cards}
    path.parent.mkdir(parents=True, exist_ok=True)
    part = path.with_suffix(".part")
    part.write_bytes(gzip.compress(json.dumps(body, separators=(",", ":")).encode(), mtime=0))
    part.replace(path)
    return path


def read(path: Path) -> dict:
    """One file. An error if somebody changed its content."""
    body = json.loads(gzip.decompress(path.read_bytes()))
    if fingerprint(body["cards"]) != body["sha256"]:
        raise ValueError(f"{path.name} was changed after it was written")
    return body


def files(data: Path) -> list[Path]:
    return sorted(p for p in (data / FOLDER).glob("*.json.gz") if NAME.fullmatch(p.name))
