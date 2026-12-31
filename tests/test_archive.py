"""Old scores stay as they were."""

import gzip
import json

import pytest

from globalintel import archive


def made(score, version="7", day="2026-12-31"):
    card = {"ticker": "DAL", "score": score, "score_low": 20, "score_high": 60, "confidence": "low",
            "drivers": [{"event_id": "e1", "kind": "news", "up": [0, 0, 0], "down": [0.1, 0.2, 0.3]}]}
    return {"generated_at": f"{day}T12:00:00+00:00", "version": version, "cards": [card]}


def test_the_first_scores_of_a_day_and_version_stay(tmp_path):
    first = archive.keep(tmp_path, made(40))
    assert archive.keep(tmp_path, made(10)) is None
    assert archive.read(first)["cards"]["DAL"]["score"] == 40
    archive.keep(tmp_path, made(35, version="8"))
    archive.keep(tmp_path, made(30, day="2027-01-01"))
    assert [p.name for p in archive.files(tmp_path)] == [
        "2026-12-31_v7.json.gz", "2026-12-31_v8.json.gz", "2027-01-01_v7.json.gz"]


def test_a_changed_file_is_refused(tmp_path):
    path = archive.keep(tmp_path, made(40))
    body = json.loads(gzip.decompress(path.read_bytes()))
    body["cards"]["DAL"]["score"] = 90
    path.write_bytes(gzip.compress(json.dumps(body).encode()))
    with pytest.raises(ValueError, match="changed after"):
        archive.read(path)
