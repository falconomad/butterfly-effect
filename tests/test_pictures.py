"""The picture library of the page: every picture is free to reuse, credited, there in both sizes, and has a rule."""
import json
import re
from pathlib import Path

HERE = Path(__file__).parents[1] / "src/globalintel/network/pictures"
PICTURES = json.loads((HERE / "list.json").read_text(encoding="utf-8"))
FREE = re.compile(r"^(CC0|Public domain|CC BY(-SA)? [1-4]\.[05]( [a-z]{2})?)$", re.IGNORECASE)


def test_each_picture_is_free_and_credited():
    for name, p in PICTURES.items():
        assert FREE.match(p["lic"]), name
        assert p["by"] and p["what"], name
        assert p["src"].startswith("https://commons.wikimedia.org/"), name
        assert p["lic"].lower() in ("cc0", "public domain") or p["lurl"].startswith("http"), name


def test_each_picture_is_there_in_both_sizes_and_can_be_chosen():
    for name, p in PICTURES.items():
        assert p["f"] == f"{name}.webp"
        assert 1000 < (HERE / "s" / p["f"]).stat().st_size < 40_000, name
        assert 3000 < (HERE / "l" / p["f"]).stat().st_size < 260_000, name
        assert any(p.get(k) for k in ("words", "at", "cat")), name
        for w in p.get("words", []):
            re.compile(w)


def test_no_file_without_an_entry():
    for size in ("s", "l"):
        assert {f.stem for f in (HERE / size).glob("*.webp")} <= set(PICTURES)
