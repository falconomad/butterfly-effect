"""A small JSON Schema checker for the files in schemas/v1. Standard library only.

It knows the part of the standard that our schemas use. A keyword it does not know is an error and
is never skipped, so a schema cannot promise a check that nobody makes.
"""

from __future__ import annotations

import json
import re
from datetime import datetime
from functools import lru_cache
from pathlib import Path

FOLDER = Path(__file__).resolve().parents[2] / "schemas" / "v1"
TYPES = {"object": dict, "array": list, "string": str, "boolean": bool, "null": type(None)}
NOTES = {"$schema", "$id", "$defs", "title", "description"}
KNOWN = NOTES | {"$ref", "type", "enum", "const", "anyOf", "required", "properties",
                 "additionalProperties", "items", "minItems", "maxItems", "minLength", "maxLength",
                 "pattern", "minimum", "maximum", "format"}


class SchemaError(ValueError):
    """The schema itself is wrong."""


@lru_cache(maxsize=64)
def load(name: str, folder: Path = FOLDER) -> dict:
    return json.loads((folder / f"{name}.json").read_text(encoding="utf-8"))


def names(folder: Path = FOLDER) -> list[str]:
    return sorted(p.stem for p in folder.glob("*.json"))


def _resolve(ref: str, root: dict, folder: Path) -> tuple[dict, dict]:
    file, _, path = ref.partition("#")
    if file:
        root = load(file.removesuffix(".json"), folder)
    node = root
    for part in filter(None, path.split("/")):
        if part not in node:
            raise SchemaError(f"{ref} not found")
        node = node[part]
    return node, root


def _is(value, kind: str) -> bool:
    if kind == "number":
        return isinstance(value, int | float) and not isinstance(value, bool)
    if kind == "integer":
        return isinstance(value, int) and not isinstance(value, bool)
    if kind not in TYPES:
        raise SchemaError(f"unknown type {kind}")
    return isinstance(value, TYPES[kind])


def _date(value: str, kind: str) -> bool:
    try:
        moment = datetime.fromisoformat(value)
    except ValueError:
        return False
    # "date-time": a day alone is allowed, because many sources state no time. A time needs a zone.
    if kind == "date":
        return len(value) == 10
    if kind != "date-time":
        raise SchemaError(f"unknown format {kind}")
    return len(value) == 10 or moment.tzinfo is not None


def _walk(value, schema: dict, root: dict, folder: Path, at: str, out: list[str], most: int):
    if len(out) >= most:
        return
    if unknown := set(schema) - KNOWN:
        raise SchemaError(f"keyword not supported: {', '.join(sorted(unknown))}")
    if "$ref" in schema:
        target, target_root = _resolve(schema["$ref"], root, folder)
        _walk(value, target, target_root, folder, at, out, most)
    if "type" in schema:
        kinds = schema["type"] if isinstance(schema["type"], list) else [schema["type"]]
        if not any(_is(value, k) for k in kinds):
            out.append(f"{at}: expected {' or '.join(kinds)}, found {type(value).__name__}")
            return
    if "const" in schema and value != schema["const"]:
        out.append(f"{at}: must be {schema['const']!r}")
    if "enum" in schema and value not in schema["enum"]:
        out.append(f"{at}: {str(value)[:60]!r} is not an allowed value")
    if "anyOf" in schema:
        tries = []
        for option in schema["anyOf"]:
            found: list[str] = []
            _walk(value, option, root, folder, at, found, most)
            tries.append(found)
        if all(tries):
            out.append(f"{at}: fits none of the allowed forms ({min(tries, key=len)[0]})")
    if isinstance(value, dict):
        fields = schema.get("properties", {})
        out += [f"{at}: {name} is missing" for name in schema.get("required", [])
                if name not in value]
        rest = schema.get("additionalProperties", True)
        for name, item in value.items():
            inside = fields.get(name, rest)
            if inside is False:
                out.append(f"{at}: {name} is not allowed")
            elif isinstance(inside, dict):
                _walk(item, inside, root, folder, f"{at}.{name}", out, most)
    elif isinstance(value, list):
        if not schema.get("minItems", 0) <= len(value) <= schema.get("maxItems", len(value)):
            out.append(f"{at}: {len(value)} items is outside the limits")
        if "items" in schema:
            for i, item in enumerate(value):
                _walk(item, schema["items"], root, folder, f"{at}[{i}]", out, most)
    elif isinstance(value, str):
        if not schema.get("minLength", 0) <= len(value) <= schema.get("maxLength", len(value)):
            out.append(f"{at}: length {len(value)} is outside the limits")
        if "pattern" in schema and not re.search(schema["pattern"], value):
            out.append(f"{at}: {value[:60]!r} has the wrong form")
        if "format" in schema and not _date(value, schema["format"]):
            out.append(f"{at}: {value[:60]!r} is not a {schema['format']}")
    elif _is(value, "number") and not (
            schema.get("minimum", value) <= value <= schema.get("maximum", value)):
        out.append(f"{at}: {value} is outside the limits")


def errors(value, name: str, folder: Path = FOLDER, most: int = 20) -> list[str]:
    """What is wrong with value, in plain words. An empty list means that it fits the schema."""
    out: list[str] = []
    root = load(name, folder)
    _walk(value, root, root, folder, "$", out, most)
    return out[:most]
