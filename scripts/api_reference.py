"""Writes docs/api/reference.md from openapi/v1.json. Do not edit that page by hand.

    uv run python scripts/api_reference.py          # write
    uv run python scripts/api_reference.py --check  # only say whether it is current
"""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SPEC, PAGE = ROOT / "openapi" / "v1.json", ROOT / "docs" / "api" / "reference.md"
RULES = {"minimum": "at least {}", "maximum": "at most {}", "maxLength": "at most {} characters",
         "maxItems": "at most {} values", "pattern": "form `{}`"}


def anchor(name: str) -> str:
    return re.sub(r"[^a-z0-9 _-]", "", name.lower()).replace(" ", "-")


def cell(text: object) -> str:
    return " ".join(str(text or "").split()).replace("|", "\\|")


def kind(shape: dict) -> str:
    """The type in words, with links to the shapes on the page."""
    if "$ref" in shape:
        name = shape["$ref"].rsplit("/", 1)[-1]
        return f"[{name}](#{anchor(name)})"
    if "anyOf" in shape:
        return " or ".join(kind(s) for s in shape["anyOf"])
    if shape.get("type") == "array":
        return f"list of {kind(shape.get('items', {}))}"
    if isinstance(shape.get("additionalProperties"), dict):
        return f"map of name to {kind(shape['additionalProperties'])}"
    if shape.get("enum"):
        return "one of " + ", ".join(f"`{w}`" for w in shape["enum"])
    return shape.get("type", "any")


def rules(shape: dict) -> list[str]:
    parts = [shape, *(s for s in shape.get("anyOf", []) if s.get("type") != "null")]
    found = [text.format(f"{p[k]:g}" if isinstance(p[k], float) else p[k])
             for p in parts for k, text in RULES.items() if k in p]
    if shape.get("default") is not None:
        found.append(f"default `{json.dumps(shape['default']).strip(chr(34))}`")
    return found


def notes(shape: dict, text: str | None = None) -> str:
    said = cell(text or shape.get("description"))
    limits = ", ".join(rules(shape))
    return f"{said} ({limits})" if said and limits else said or cell(limits)


def operation(path: str, op: dict) -> list[str]:
    about = op.get("description", "").split("\n\nPermission:")[0]
    scope = op.get("x-permission")
    out = [f"### {op['summary']}", "", f"`GET {path}`", "", cell(about) if about != op["summary"]
           else "", "", f"Name: `{op['operationId']}`. " + (
               f"Permission: `{scope}`." if scope else "No key needed."), ""]
    if asked := op.get("parameters"):
        out += ["| Parameter | In | Type | Notes |", "| --- | --- | --- | --- |"]
        for p in sorted(asked, key=lambda p: (p["in"] != "path", p["name"] in (
                "limit", "cursor", "require_fresh"))):
            words = notes(p["schema"], p.get("description"))
            need = "**Required.** " if p.get("required") else ""
            out.append(f"| `{p['name']}` | {p['in']} | {cell(kind(p['schema']))} | {need}{words} |")
        out.append("")
    good = op["responses"]["200"]["content"]["application/json"]["schema"]
    failed = [k for k in op["responses"] if k >= "400"]
    out.append(f"Answer: {kind(good)}." + (f" Errors: {', '.join(failed)}." if failed else ""))
    return [*out, ""]


def shape_of(name: str, shape: dict) -> list[str]:
    out = [f"### {name}", ""]
    if shape.get("description"):
        out += [cell(shape["description"]), ""]
    if "enum" in shape:
        return [*out, "One of: " + ", ".join(f"`{w}`" for w in shape["enum"]) + ".", ""]
    must = shape.get("required", [])
    out += ["| Field | Type | Notes |", "| --- | --- | --- |"]
    out += [f"| `{field}` | {cell(kind(of))}{'' if field in must else ', has a default'} |"
            f" {notes(of)} |" for field, of in shape.get("properties", {}).items()]
    return [*out, ""]


def render(spec: dict) -> str:
    out = ["# Reference", "",
           "Made by `scripts/api_reference.py` from `openapi/v1.json`. Do not edit it by hand.", "",
           (f"Contract version {spec['info']['version']}. **Preview: not validated, not hosted"
            " anywhere.**"), "",
           ("Every address can only be read. A parameter that is not listed here is refused with"
            " 400. Every answer has the headers `X-Request-Id` and `traceparent`."), "",
           "| Permission | Opens |", "| --- | --- |",
           *(f"| `{k}` | {v} |" for k, v in spec["x-permissions"].items()), ""]
    groups: dict[str, list] = {t["name"]: [] for t in spec["tags"]}
    for path, item in spec["paths"].items():
        groups[item["get"]["tags"][0]].append((path, item["get"]))
    groups["Scorecard"].sort(key=lambda x: x[1]["operationId"] != "get_scorecard")
    out += ["## All addresses", "", "| Address | What |", "| --- | --- |"]
    out += [f"| `{path}` | [{op['summary']}](#{anchor(op['summary'])}) |"
            for found in groups.values() for path, op in found]
    out.append("")
    for tag, found in groups.items():
        out += [f"## {tag}", ""]
        for path, op in found:
            out += operation(path, op)
    out += ["## Shapes", "", ("A new field or a new word can be added in version 1. See"
                                 " [versioning](versioning.md)."), ""]
    for name, shape in sorted(spec["components"]["schemas"].items()):
        out += shape_of(name, shape)
    return re.sub(r"\n{3,}", "\n\n", "\n".join(out)).rstrip() + "\n"


def main(argv: list[str]) -> int:
    page = render(json.loads(SPEC.read_text(encoding="utf-8")))
    if "--check" in argv:
        current = PAGE.exists() and PAGE.read_text(encoding="utf-8") == page
        print("current" if current else "old: run scripts/api_reference.py")
        return 0 if current else 1
    PAGE.parent.mkdir(parents=True, exist_ok=True)
    PAGE.write_text(page, encoding="utf-8")
    print(f"{PAGE.relative_to(ROOT)}: {len(page.splitlines())} lines")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
