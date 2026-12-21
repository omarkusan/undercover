"""The claim agent's modules have no way to the scores or the handlers' decisions."""

import ast
from pathlib import Path

from fastapi.routing import APIRoute

from backend.main import app

AGENT = Path(__file__).resolve().parents[1]
CLAIM_AGENT = ["tools.py", "main.py", "graph.py", "dispatcher.py"]
METHODS = {"get": "GET", "post": "POST", "put": "PUT", "delete": "DELETE"}


def sample(node: ast.expr) -> str | None:
    """A path a string or f-string could be, with each value as x, if it's a route."""
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        text = node.value
    elif isinstance(node, ast.JoinedStr):
        text = "".join(
            part.value
            if isinstance(part, ast.Constant) and isinstance(part.value, str)
            else "x"
            for part in node.values
        )
    else:
        return None
    return text if text.startswith("/api/") else None


def paths_in(node: ast.expr, assigned: dict[str, list[ast.expr]]) -> list[str]:
    """Every route an argument could be, following a name to what it's assigned.
    A string ends the search, so an f-string's own pieces aren't counted alone."""
    if isinstance(node, ast.Constant | ast.JoinedStr):
        path = sample(node)
        return [] if path is None else [path]
    if isinstance(node, ast.Name):
        return [
            path for value in assigned.get(node.id, []) for path in paths_in(value, {})
        ]
    return [
        path
        for child in ast.iter_child_nodes(node)
        if isinstance(child, ast.expr)
        for path in paths_in(child, assigned)
    ]


def calls(source: str) -> list[tuple[str, str]]:
    """Each call to the backend in a module, as its method and a sample path."""
    found = []
    for function in ast.walk(ast.parse(source)):
        if not isinstance(function, ast.FunctionDef):
            continue
        assigned: dict[str, list[ast.expr]] = {}
        for node in ast.walk(function):
            if isinstance(node, ast.Assign):
                for target in node.targets:
                    if isinstance(target, ast.Name):
                        assigned.setdefault(target.id, []).append(node.value)
        for node in ast.walk(function):
            if (
                isinstance(node, ast.Call)
                and isinstance(node.func, ast.Attribute)
                and node.func.attr in METHODS
                and node.args
            ):
                method = METHODS[node.func.attr]
                found += [(method, path) for path in paths_in(node.args[0], assigned)]
    return found


def operation(method: str, path: str) -> str:
    """The backend operation a call reaches."""
    for route in app.routes:
        if (
            isinstance(route, APIRoute)
            and method in (route.methods or set())
            and route.path_regex.match(path)
        ):
            return route.name
    raise AssertionError(f"No operation for {method} {path}")


def off_limits(name: str) -> bool:
    """An evaluation read, a round operation or the improver's view."""
    reads = {"list_evaluations", "get_evaluation"}
    return name in reads or "round" in name or "improver" in name


def test_the_claim_agent_calls_no_evaluation_read_round_or_improver_view():
    reached = {
        operation(method, path)
        for module in CLAIM_AGENT
        for method, path in calls((AGENT / module).read_text(encoding="utf-8"))
    }
    assert {"get_claim", "decide_claim", "create_evaluation", "finish_run"} <= reached
    assert {"get_run_version", "get_current_version"} <= reached
    assert not {name for name in reached if off_limits(name)}


def test_the_check_finds_a_forbidden_call():
    source = (
        "def peek(client, run_id):\n"
        '    path = f"/api/evaluations/{run_id}" if run_id else "/api/claims"\n'
        "    return client.get(path)\n"
    )
    reached = {operation(method, path) for method, path in calls(source)}
    assert reached == {"get_evaluation", "list_claims"}
    assert off_limits("get_evaluation")
    assert not off_limits("create_evaluation")
