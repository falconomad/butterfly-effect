"""The description in openapi/ is what the server does, and version 1 only grows."""

import copy
import importlib.util
import json
import re

import pytest

from globalintel.webapi import __main__ as command
from globalintel.webapi import contract
from globalintel.webapi.auth import SCOPES

CARD = "/api/v1/companies/{ticker}/scorecard"
LIST = "/api/v1/scorecards"


@pytest.fixture(scope="module")
def spec():
    return json.loads(json.dumps(command.described()))


@pytest.fixture
def new(spec):
    return copy.deepcopy(spec)


def parameter(spec, path, name):
    return next(p for p in spec["paths"][path]["get"]["parameters"] if p["name"] == name)


def test_the_saved_description_is_what_the_server_does(spec):
    assert not contract.differences(spec), "run: python -m globalintel.webapi openapi --write"
    assert command.main(["openapi"]) == 0


def test_nothing_that_was_promised_is_broken(spec):
    assert contract.breaking(json.loads(contract.PUBLISHED.read_text()), spec) == []


def test_every_address_is_described(spec):
    names = [op["operationId"] for item in spec["paths"].values() for op in item.values()]
    assert len(names) == len(set(names))
    for path, item in spec["paths"].items():
        assert path.startswith("/api/v1/") and set(item) == {"get"}
        if "/health" in path:
            assert "x-permission" not in item["get"]
        else:
            assert item["get"]["x-permission"] in SCOPES and item["get"]["security"]
            assert {"401", "403", "429"} <= item["get"]["responses"].keys()


def test_the_same_description_breaks_nothing(spec, new):
    assert contract.breaking(spec, new) == []


def test_what_is_removed_is_found(spec, new):
    del new["paths"][LIST]
    shapes = new["components"]["schemas"]
    del shapes["Scorecard"]["properties"]["score_low"]
    shapes["Scorecard"]["required"].remove("score_high")
    shapes["Coverage"]["enum"].remove("not_assessed")
    del shapes["Debt"]
    new["paths"][CARD]["get"]["parameters"] = [
        p for p in new["paths"][CARD]["get"]["parameters"] if p["name"] != "require_fresh"]
    del new["paths"][CARD]["get"]["responses"]["404"]
    assert contract.breaking(spec, new) == sorted([
        f"GET {LIST} was removed", "Scorecard.score_low was removed",
        "Scorecard.score_high may now be absent", "Coverage: the word not_assessed was removed",
        "Debt was removed", f"GET {CARD}: parameter require_fresh was removed",
        f"GET {CARD}: answer 404 was removed"])


def test_new_demands_on_the_caller_are_found(spec, new):
    asked = new["paths"][LIST]["get"]["parameters"]
    asked.append({"name": "reason", "in": "query", "required": True, "schema": {"type": "string"}})
    parameter(new, LIST, "limit")["schema"]["maximum"] = 100
    parameter(new, LIST, "min_score")["schema"]["anyOf"][0]["maximum"] = 50  # an optional value
    parameter(new, LIST, "sort")["schema"]["enum"].remove("ticker")
    parameter(new, LIST, "max_score")["schema"] = {"type": "string"}
    parameter(new, CARD, "ticker")["schema"]["pattern"] = "^[A-Z]{1,5}$"
    parameter(new, CARD, "require_fresh")["schema"]["default"] = True
    assert contract.breaking(spec, new) == sorted([
        f"GET {LIST}: parameter reason is now required",
        f"GET {LIST}: parameter limit has a tighter maximum",
        f"GET {LIST}: parameter min_score has a tighter maximum",
        f"GET {LIST}: parameter sort no longer takes the word ticker",
        f"GET {LIST}: parameter max_score no longer takes integer, null",
        f"GET {CARD}: parameter ticker has another pattern",
        f"GET {CARD}: parameter require_fresh has another default"])


def test_changed_types_and_permissions_are_found(spec, new):
    fields = new["components"]["schemas"]["Scorecard"]["properties"]
    fields["score"] = {"type": "number"}
    fields["drivers_total"] = {"anyOf": [{"type": "integer"}, {"type": "null"}]}
    new["paths"][CARD]["get"]["x-permission"] = "graph:read"
    answer = new["paths"][LIST]["get"]["responses"]["200"]["content"]["application/json"]
    answer["schema"] = {"$ref": "#/components/schemas/Live"}
    assert contract.breaking(spec, new) == sorted([
        "Scorecard.score can now be number", "Scorecard.drivers_total can now be null",
        f"GET {CARD}: another permission is needed", f"GET {LIST}: the answer has another shape"])


def test_additions_are_allowed(spec, new):
    shapes = new["components"]["schemas"]
    shapes["Scorecard"]["properties"]["extra"] = {"type": "string"}
    shapes["Coverage"]["enum"].append("a_new_word")
    shapes["Extra"] = {"type": "object", "properties": {}}
    new["paths"]["/api/v1/extra"] = copy.deepcopy(new["paths"][LIST])
    asked = new["paths"][LIST]["get"]["parameters"]
    asked.append({"name": "more", "in": "query", "schema": {"type": "string"}})
    parameter(new, LIST, "limit")["schema"]["maximum"] = 500
    parameter(new, LIST, "sort")["schema"]["enum"].append("name")
    assert contract.breaking(spec, new) == []


def test_a_break_cannot_be_published(spec, new, tmp_path, monkeypatch, capsys):
    shapes = new["components"]["schemas"]
    shapes["Scorecard"]["properties"]["gone"] = {"type": "string"}
    old = contract.text(new)
    monkeypatch.setattr(contract, "CURRENT", tmp_path / "v1.json")
    monkeypatch.setattr(contract, "PUBLISHED", tmp_path / "v1.published.json")
    monkeypatch.setattr(contract, "differences", lambda s: False)
    contract.PUBLISHED.write_text(old)
    assert command.main(["openapi", "--publish"]) == 1
    assert "breaking: Scorecard.gone was removed" in capsys.readouterr().out
    assert contract.PUBLISHED.read_text() == old


def test_the_reference_page_is_current():
    path = contract.ROOT / "scripts" / "api_reference.py"
    found = importlib.util.spec_from_file_location("api_reference", path)
    script = importlib.util.module_from_spec(found)
    found.loader.exec_module(script)
    assert script.main(["--check"]) == 0, "run: python scripts/api_reference.py"
    text = script.PAGE.read_text()
    anchors = {script.anchor(line.lstrip("# ")) for line in text.splitlines() if line[:1] == "#"}
    assert set(re.findall(r"\]\(#([^)]+)\)", text)) <= anchors


def test_every_error_word_is_explained():
    code = "".join(p.read_text() for p in (contract.ROOT / "src/globalintel/webapi").glob("*.py"))
    used = set(re.findall(r'(?:Problem|Unwelcome)\(\s*\d+(?: if \w+ else \d+)?,\s*"(\w+)"', code))
    used |= set(re.findall(r'Denied\("(\w+)"', code)) | {"not_found", "read_only", "rate_limited"}
    used |= {"internal_error"}
    page = (contract.ROOT / "docs" / "api" / "errors.md").read_text()
    assert len(used) > 15 and not [w for w in used if f"| `{w}` |" not in page]


def test_links_in_the_api_pages_lead_somewhere():
    for page in (contract.ROOT / "docs" / "api").glob("*.md"):
        text = page.read_text()
        assert "\u2014" not in text, page.name  # no long dashes
        for target in re.findall(r"\]\(([^)#]+)\)", text):
            assert (page.parent / target).exists(), (page.name, target)
        for target in re.findall(
                r"`((?:docs|scripts|tests|openapi|sdk|data|schemas)/[\w/.-]+)`", text):
            assert (contract.ROOT / target).exists(), (page.name, target)
