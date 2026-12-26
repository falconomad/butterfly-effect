"""Keeps the published description true: openapi/v1.json is what the server does, and v1 only grows.

`differences` compares the description with the server. `breaking` compares two descriptions and
names every change that can break a reader of the old one.
"""

from __future__ import annotations

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
CURRENT = ROOT / "openapi" / "v1.json"  # written by `openapi --write`
PUBLISHED = ROOT / "openapi" / "v1.published.json"  # what readers were promised


def text(spec: dict) -> str:
    return json.dumps(spec, indent=1, ensure_ascii=False, sort_keys=True) + "\n"


def differences(spec: dict, path: Path = CURRENT) -> bool:
    return not path.exists() or path.read_text(encoding="utf-8") != text(spec)


def _operations(spec: dict) -> dict[tuple[str, str], dict]:
    return {(path, method): op for path, item in spec["paths"].items()
            for method, op in item.items()}


def _kinds(shape: dict) -> set[str]:
    """The types a value can have, written so that two descriptions can be compared."""
    if "$ref" in shape:
        return {shape["$ref"].rsplit("/", 1)[-1]}
    if "anyOf" in shape:
        return set().union(*map(_kinds, shape["anyOf"]))
    if shape.get("type") == "array":
        return {f"list of {k}" for k in _kinds(shape.get("items", {}))}
    if "additionalProperties" in shape and isinstance(shape["additionalProperties"], dict):
        return {f"map of {k}" for k in _kinds(shape["additionalProperties"])}
    return {shape.get("type", "any")}


LIMITS = {"maximum": min, "maxLength": min, "maxItems": min, "exclusiveMaximum": min,
          "minimum": max, "minLength": max, "minItems": max, "exclusiveMinimum": max}


def _rules(shape: dict) -> dict:
    """The limits on a value. An optional value keeps them one level down, next to `null`."""
    out = {}
    for part in (shape, *(x for x in shape.get("anyOf", []) if x.get("type") != "null")):
        out |= {k: v for k, v in part.items() if k in LIMITS or k in ("enum", "pattern")}
    return out


def breaking(old: dict, new: dict) -> list[str]:
    """Every change from old to new that can break a client written for old."""
    out = []
    before, after = _operations(old), _operations(new)
    for key, op in before.items():
        name = f"{key[1].upper()} {key[0]}"
        if key not in after:
            out.append(f"{name} was removed")
            continue
        now = after[key]
        had = {(p["name"], p["in"]): p for p in op.get("parameters", [])}
        has = {(p["name"], p["in"]): p for p in now.get("parameters", [])}
        out += [f"{name}: parameter {k[0]} was removed" for k in had.keys() - has.keys()]
        for k, p in has.items():
            if p.get("required") and not had.get(k, {}).get("required"):
                out.append(f"{name}: parameter {k[0]} is now required")
            if k in had:
                gone = _kinds(had[k]["schema"]) - _kinds(p["schema"])
                if gone:
                    words = ", ".join(sorted(gone))
                    out.append(f"{name}: parameter {k[0]} no longer takes {words}")
                was, rules = _rules(had[k]["schema"]), _rules(p["schema"])
                for rule, tighter in LIMITS.items():
                    a, b = was.get(rule), rules.get(rule)
                    if b is not None and (a is None or (a != b and tighter(a, b) == b)):
                        out.append(f"{name}: parameter {k[0]} has a tighter {rule}")
                if "enum" in rules:
                    out += [f"{name}: parameter {k[0]} no longer takes the word {w}"
                            for w in was.get("enum", ["any text"]) if w not in rules["enum"]]
                if rules.get("pattern") not in (None, was.get("pattern")):
                    out.append(f"{name}: parameter {k[0]} has another pattern")
                if had[k]["schema"].get("default") != p["schema"].get("default"):
                    out.append(f"{name}: parameter {k[0]} has another default")
        out += [f"{name}: answer {c} was removed"
                for c in op["responses"].keys() - now["responses"].keys()]
        a = op["responses"].get("200", {}).get("content", {})
        b = now["responses"].get("200", {}).get("content", {})
        for media in a:
            if _kinds(a[media]["schema"]) != _kinds(b.get(media, {}).get("schema", {})):
                out.append(f"{name}: the answer has another shape")
        # Only where the old description named it.
        scope = op.get("x-permission")
        if op.get("security") != now.get("security") or (
                scope and scope != now.get("x-permission")):
            out.append(f"{name}: another permission is needed")
    shapes, others = (x["components"]["schemas"] for x in (old, new))
    for name, shape in shapes.items():
        now = others.get(name)
        if now is None:
            out.append(f"{name} was removed")
            continue
        if "enum" in shape:
            out += [f"{name}: the word {w} was removed"
                    for w in sorted(set(shape["enum"]) - set(now.get("enum", [])))]
            # A new word can surprise a reader that lists all of them. Readers must allow for it;
            # the rule is in docs/api/versioning.md, so it is not counted as breaking.
        fields, has = shape.get("properties", {}), now.get("properties", {})
        for field, was in fields.items():
            if field not in has:
                out.append(f"{name}.{field} was removed")
                continue
            if new_kinds := _kinds(has[field]) - _kinds(was):
                out.append(f"{name}.{field} can now be {', '.join(sorted(new_kinds))}")
            if field in shape.get("required", []) and field not in now.get("required", []):
                out.append(f"{name}.{field} may now be absent")
    return sorted(out)
