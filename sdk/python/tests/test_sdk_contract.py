"""Every method and model against openapi/v1.json. This is what the server promises."""

import enum
import inspect
import json
import types
import typing
from pathlib import Path

import httpx
import pytest
from pydantic import BaseModel
from sample_answers import reply

from kaibo_intel_client import Client
from kaibo_intel_client import models as m
from kaibo_intel_client.errors import ApiError

SPEC = json.loads((Path(__file__).resolve().parents[3] / "openapi" / "v1.json").read_text())
SHAPES = SPEC["components"]["schemas"]
OPERATIONS = [(path, op) for path, item in SPEC["paths"].items() for op in item.values()]
OURS = {"deadline"}
VALUES = {"ticker": "DAL", "event_id": "an-event", "sector": "Industrials",
          "evidence_id": "src_0123456789abcdef", "storyline_id": "line-dispute-cn-us"}


def ours(name: str) -> type | None:
    """The type of the client for a name in the description, such as Many_CompanyRef_."""
    outer, _, inner = name.partition("_")
    if inner:
        return getattr(m, outer)[getattr(m, inner.rstrip("_"))]
    return getattr(m, name, None)


def promised(shape: dict) -> set[str]:
    """The kinds of value that the server may send."""
    if "$ref" in shape:
        return {shape["$ref"].rsplit("/", 1)[-1]}
    if "anyOf" in shape:
        return set().union(*map(promised, shape["anyOf"]))
    if shape.get("type") == "array":
        return {f"[{k}]" for k in promised(shape["items"])}
    if isinstance(shape.get("additionalProperties"), dict):
        return {f"{{{k}}}" for k in promised(shape["additionalProperties"])}
    return {shape["type"]}


def accepted(kind: object) -> set[str]:
    """The kinds of value that a field of the client takes, in the same words."""
    origin, inside = typing.get_origin(kind), typing.get_args(kind)
    if origin is typing.Annotated:
        return accepted(inside[0])
    if origin in (typing.Union, types.UnionType):
        found = set().union(*map(accepted, inside))
        # A known word or any other text: both stand for the enum in the description.
        return found - {"string"} if any(
            isinstance(k, type) and issubclass(k, enum.Enum) for k in inside) else found
    if origin is list:
        return {f"[{k}]" for k in accepted(inside[0])}
    if origin is dict:
        return {f"{{{k}}}" for k in accepted(inside[1])}
    if kind is type(None):
        return {"null"}
    if isinstance(kind, type) and issubclass(kind, BaseModel | enum.Enum):
        name = kind.__name__
        return {name.replace("[", "_").replace("]", "_")}
    return {{str: "string", int: "integer", float: "number", bool: "boolean"}[kind]}


@pytest.mark.parametrize("name", sorted(SHAPES))
def test_every_shape_is_the_same_here(name):
    kind, shape = ours(name), SHAPES[name]
    assert kind is not None, f"{name} has no type in the client"
    if "enum" in shape:
        assert {w.value for w in kind} == set(shape["enum"])
        return
    for field, promise in shape["properties"].items():
        assert field in kind.model_fields, f"{name}.{field} is not in the client"
        info = kind.model_fields[field]
        required = field in shape.get("required", [])
        assert info.is_required() == required, f"{name}.{field}: required differs"
        have = accepted(typing.Annotated[(info.annotation, *info.metadata)]
                        if info.metadata else info.annotation)
        assert promised(promise) <= have, f"{name}.{field}: {promised(promise)} but we take {have}"
    assert not kind.model_fields.keys() - shape["properties"].keys(), "a field nobody sends"


def test_the_type_check_notices_a_difference():
    assert not promised({"anyOf": [{"type": "string"}, {"type": "null"}]}) <= accepted(str)
    assert not promised({"type": "number"}) <= accepted(int | None)
    assert promised({"$ref": "#/components/schemas/Range"}) <= accepted(m.Range | None)


def test_every_operation_has_a_method_and_no_method_is_invented():
    names = {op["operationId"] for _, op in OPERATIONS}
    have = {n for n, _ in inspect.getmembers(Client, inspect.isfunction)
            if n.startswith(("get_", "list_"))}
    assert have == names
    assert all(set(item) == {"get"} for item in SPEC["paths"].values())


@pytest.mark.parametrize(("path", "op"), OPERATIONS,
                         ids=[op["operationId"] for _, op in OPERATIONS])
def test_method_sends_what_the_description_says(path, op):
    asked = []

    def answer(request: httpx.Request) -> httpx.Response:
        asked.append(request)
        return reply({})

    parameters = {p["name"]: p for p in op.get("parameters", [])}
    with Client("https://example.test", "a-key", transport=httpx.MockTransport(answer)) as client:
        method = getattr(client, op["operationId"])
        takes = inspect.signature(method).parameters
        assert takes.keys() - OURS == parameters.keys()
        values = {}
        for name, p in parameters.items():
            shape = p["schema"]
            kind = next(s for s in [shape, *shape.get("anyOf", [])] if "type" in s or "$ref" in s)
            if p["in"] == "path":
                values[name] = VALUES[name]
                assert takes[name].default is inspect.Parameter.empty
            elif kind.get("type") == "array":
                values[name] = ["an-event", "other"]
            elif "$ref" in kind:
                values[name] = SHAPES[kind["$ref"].rsplit("/", 1)[-1]]["enum"][0]
            else:
                values[name] = {"boolean": True, "integer": 7, "number": 0.5, "string": "US"}[
                    kind["type"]]
        try:
            method(**values)
        except ApiError as wrong:  # {} is a right answer only for a few
            assert wrong.status == 200
        # The return type is the one in the description.
        shape = op["responses"]["200"]["content"]["application/json"]["schema"]
        returned = typing.get_type_hints(method)["return"]
        assert accepted(returned) == promised(shape)
    request = asked[0]
    where = path
    for name, p in parameters.items():
        if p["in"] == "path":
            where = where.replace(f"{{{name}}}", values.pop(name))
    assert request.method == "GET"
    assert request.url.path == where
    sent = request.url.params
    assert set(sent.keys()) == values.keys()
    for name, value in values.items():
        want = [str(v).lower() if isinstance(v, bool) else str(v)
                for v in (value if isinstance(value, list) else [value])]
        assert sent.get_list(name) == want
    # The key goes only where it is needed.
    assert ("authorization" in request.headers) == ("security" in op)


def test_the_client_does_not_import_the_server():
    source = Path(inspect.getfile(Client)).parent
    for path in source.glob("*.py"):
        assert "globalintel" not in path.read_text()
