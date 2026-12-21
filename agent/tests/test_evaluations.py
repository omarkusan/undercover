import threading

from fastapi.testclient import TestClient
from sqlalchemy import select

from agent import dispatcher, main, service, tools
from agent.tests.stubs import decides, per_claim
from backend import db
from backend.main import app

TINY = ["CLM-1007", "CLM-1015", "CLM-1017", "CLM-1020", "CLM-1021"]
COPIES = [f"{claim_id}-E1" for claim_id in TINY]


def claim(client, claim_id):
    return client.get(f"/api/claims/{claim_id}").json()


def run_status(run_id):
    with db.engine().connect() as connection:
        query = select(db.runs.c.status).where(db.runs.c.run_id == run_id)
        return connection.execute(query).scalar_one()


def models(monkeypatch, **scripts):
    model = per_claim(**scripts)
    monkeypatch.setattr(main, "model", lambda _config: model)
    return model


def tiny_scripts():
    """Each copy declined, but the first approved over the limit."""
    scripts = {
        copy.replace("-", "_"): decides(copy) for copy in COPIES if copy != COPIES[0]
    }
    scripts[COPIES[0].replace("-", "_")] = decides(COPIES[0], "approve", 1099.0)
    return scripts


def recorded_backend(monkeypatch):
    """The backend, with every request the agent makes to it kept in order."""
    requests = []

    def backend():
        backend_client = TestClient(app)
        backend_client.event_hooks["request"] = [
            lambda request: requests.append((request.method, request.url.path))
        ]
        return backend_client

    monkeypatch.setattr(tools, "backend", backend)
    return requests


def test_an_evaluation_of_the_tiny_claims_leaves_the_queue_as_it_was(
    client, monkeypatch, saved_progress
):
    before = client.get("/api/claims").json()
    models(monkeypatch, **tiny_scripts())
    requests = recorded_backend(monkeypatch)
    lines = dispatcher.evaluate("evaluation-1", 5, "evaluation", tiny=True)
    assert len(lines) == 5
    assert client.get("/api/claims").json() == before
    held = claim(client, COPIES[0])
    assert held["status"] == "waiting_for_sign_off"
    assert held["evaluation_id"] == "evaluation-1"

    def saved(thread_id):
        return saved_progress.get_tuple({"configurable": {"thread_id": thread_id}})

    assert saved(held["thread_id"]) is None
    assert saved(claim(client, COPIES[1])["thread_id"]) is not None
    assert (
        f"{COPIES[0]}: approve, payout $1,099.00, held for sign-off, which" in lines[0]
    )
    for copy in COPIES[1:]:
        assert claim(client, copy)["status"] == "decided"
    assert run_status("evaluation-1") == "finished"
    assert ("POST", "/api/evaluations") in requests
    # Reading an evaluation is the only way to the handlers' decisions.
    assert not [
        path
        for method, path in requests
        if path.startswith("/api/evaluations") and method != "POST"
    ]


def test_an_evaluation_of_the_held_out_tiny_claims(client, monkeypatch):
    copies = ["CLM-1104-E1", "CLM-1106-E1", "CLM-1110-E1", "CLM-1112-E1", "CLM-1114-E1"]
    models(monkeypatch, **{copy.replace("-", "_"): decides(copy) for copy in copies})
    dispatcher.evaluate("evaluation-1", 5, "held_out", tiny=True)
    assert [claim(client, copy)["status"] for copy in copies] == ["decided"] * 5
    assert client.get("/api/claims/CLM-1104").status_code == 404


def test_a_dispatch_after_an_evaluation_works_no_copies(client, queue, monkeypatch):
    queue("CLM-1001")
    models(monkeypatch, **tiny_scripts(), CLM_1001=decides("CLM-1001"))
    dispatcher.evaluate("evaluation-1", 5, "evaluation", tiny=True)
    lines = dispatcher.dispatch("dispatch-1", 3)
    assert lines == ["CLM-1001: decline, payout $0.00."]
    worked = client.get("/api/dispatches/latest").json()["claims"]
    assert [row["claim_id"] for row in worked] == ["CLM-1001"]


def test_a_start_of_either_kind_is_refused_while_the_other_runs(
    client, queue, monkeypatch
):
    queue("CLM-1001")
    release = threading.Event()

    def waits(claim_id, run_id):
        release.wait(5)
        return f"{claim_id}: worked."

    monkeypatch.setattr(main, "work", waits)
    agent = TestClient(service.app)
    evaluation = {"max_concurrency": 5, "claim_set": "evaluation", "tiny": True}
    first = agent.post("/evaluations", json=evaluation)
    assert first.status_code == 202
    run_id = first.json()["run_id"]
    assert run_id.startswith("evaluation-")
    refused = agent.post("/dispatches", json={"max_concurrency": 3})
    assert refused.status_code == 409
    assert refused.json()["detail"].startswith(f"{run_id} is running.")
    release.set()
    service.running[-1].done.result()
    assert run_status(run_id) == "finished"

    release.clear()
    dispatch_id = agent.post("/dispatches", json={"max_concurrency": 3}).json()[
        "run_id"
    ]
    refused = agent.post("/evaluations", json=evaluation)
    assert refused.status_code == 409
    assert refused.json()["detail"].startswith(f"{dispatch_id} is running.")
    release.set()


def test_an_evaluation_start_needs_a_known_set(client):
    agent = TestClient(service.app)
    for body in (
        {"max_concurrency": 5, "claim_set": "harder", "tiny": True},
        {"max_concurrency": 0, "claim_set": "evaluation", "tiny": True},
        {"max_concurrency": 5, "claim_set": "evaluation"},
    ):
        assert agent.post("/evaluations", json=body).status_code == 422
    assert service.running == []
