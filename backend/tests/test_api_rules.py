from pathlib import Path

import pytest
from fastapi.routing import APIRoute

from agent import service
from backend.main import app

ROOT = Path(__file__).resolve().parents[2]
APPS = pytest.mark.parametrize("api", [app, service.app], ids=["backend", "agent"])


@APPS
def test_every_operation_has_an_id_and_a_one_line_docstring(api):
    for route in api.routes:
        if isinstance(route, APIRoute):
            assert route.operation_id == route.name, route.path
            doc = (route.endpoint.__doc__ or "").strip()
            assert doc, route.path
            assert "\n" not in doc, route.path


def refs(schema: object) -> list[str]:
    """The names of the models a schema refers to, at any depth."""
    if isinstance(schema, dict):
        found = [schema["$ref"].split("/")[-1]] if "$ref" in schema else []
        return found + [name for value in schema.values() for name in refs(value)]
    if isinstance(schema, list):
        return [name for value in schema for name in refs(value)]
    return []


def assert_no_optional_inputs(schema: dict) -> None:
    """Every parameter, request body and model inside a request is required."""
    models = schema.get("components", {}).get("schemas", {})
    for path, operations in schema["paths"].items():
        for operation in operations.values():
            for parameter in operation.get("parameters", []):
                assert parameter["required"], (path, parameter["name"])
            body = operation.get("requestBody")
            if not body:
                continue
            assert body["required"], path
            names = refs(body["content"]["application/json"]["schema"])
            while names:
                model = models[names.pop()]
                assert set(model["properties"]) == set(model["required"]), path
                names += refs(model["properties"])


@APPS
def test_no_operation_has_an_optional_input(api):
    assert_no_optional_inputs(api.openapi())


def test_the_check_looks_inside_the_models_of_a_request(client):
    schema = client.get("/openapi.json").json()
    schema["components"]["schemas"]["Line"]["required"].remove("quantity")
    with pytest.raises(AssertionError):
        assert_no_optional_inputs(schema)


def product_files(folder: str) -> dict[str, str]:
    """The text of each product file in a folder, tests left out, by its name."""
    return {
        file.relative_to(ROOT).as_posix(): file.read_text(encoding="utf-8")
        for file in (ROOT / folder).rglob("*")
        if file.suffix in {".py", ".md"} and "tests" not in file.parts
    }


def test_only_seeding_reads_the_answer_key_files():
    readers = {
        name for name, text in product_files("backend").items() if "evals" in text
    }
    assert readers == {"backend/db.py"}


def test_only_seeding_and_the_evaluations_read_the_answer_key_tables():
    for table in ("handler_decisions", "held_out_claims"):
        readers = {
            name for name, text in product_files("backend").items() if table in text
        }
        assert readers == {"backend/db.py", "backend/evaluations.py"}, table


def test_the_agent_reaches_data_only_through_the_backend():
    code = "\n".join(product_files("agent").values())
    assert "data/" not in code
    assert "evals" not in code
    assert "handler_decisions" not in code
