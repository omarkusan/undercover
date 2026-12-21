import threading
import time

import pytest
from fastapi.testclient import TestClient
from langchain_core.exceptions import ModelRateLimitError
from langchain_core.messages import AIMessage
from langchain_core.runnables import RunnableConfig

from agent import dispatcher, graph, main, service, tools
from agent.tests.stubs import call, decides, decision, per_claim, traced

RATE_LIMITED = ModelRateLimitError("Rate limited by the provider.")
TIMEOUT = TimeoutError("The model took too long.")
CLAIMS = [f"CLM-10{number:02d}" for number in range(1, 11)]


def claim(client, claim_id="CLM-1001"):
    return client.get(f"/api/claims/{claim_id}").json()


def latest(client):
    return client.get("/api/dispatches/latest").json()


def models(monkeypatch, **scripts):
    model = per_claim(**scripts)
    monkeypatch.setattr(main, "model", lambda _config: model)
    return model


def decide_now(claim_id, run_id):
    """A stand-in for the claim agent, which declines the claim at once."""
    with tools.backend() as client:
        client.post(f"/api/claims/{claim_id}/start", json={"thread_id": run_id})
        client.post(
            f"/api/claims/{claim_id}/decision",
            json={
                "decision": "decline",
                "payout": 0,
                "reasons": "Not covered.",
                "policy_section": "Section 9",
            },
        )
    return f"{claim_id}: decline, payout $0.00."


def test_never_more_than_n_claims_are_worked_at_once(client, queue, monkeypatch):
    queue(*CLAIMS)
    at_once = []
    lock = threading.Lock()

    def counting(claim_id, run_id):
        with lock:
            at_once.append(len(main.working) + 1)
            main.working.add(claim_id)
        time.sleep(0.05)
        with lock:
            main.working.discard(claim_id)
        return decide_now(claim_id, run_id)

    monkeypatch.setattr(main, "work", counting)
    lines = dispatcher.dispatch("dispatch-1", 3)
    assert max(at_once) == 3
    assert len(lines) == 10
    assert {claim(client, claim_id)["status"] for claim_id in CLAIMS} == {"decided"}
    assert latest(client)["status"] == "finished"


def test_a_dispatch_works_claims_in_progress_and_waiting_oldest_first(
    client, queue, monkeypatch
):
    queue("CLM-1001", "CLM-1002", "CLM-1005", "CLM-1008", "CLM-1011", "CLM-1018")
    decide_now("CLM-1005", "earlier")
    for attempt in ("thread-1", "thread-2"):
        client.post("/api/claims/CLM-1008/start", json={"thread_id": attempt})
        client.post(
            "/api/claims/CLM-1008/release",
            json={"thread_id": attempt, "problem": "The model failed."},
        )
    client.post("/api/claims/CLM-1011/start", json={"thread_id": "stopped"})
    main.working.add("CLM-1018")  # picked up after a sign-off in this process
    worked = []
    monkeypatch.setattr(
        main,
        "work",
        lambda claim_id, run_id: (
            worked.append(claim_id) or decide_now(claim_id, run_id)
        ),
    )
    try:
        dispatcher.dispatch("dispatch-1", 1)
    finally:
        main.working.discard("CLM-1018")
    assert worked == ["CLM-1001", "CLM-1011", "CLM-1002"]
    dispatch = latest(client)
    assert [c["claim_id"] for c in dispatch["claims"]] == worked
    assert (dispatch["model"], dispatch["reasoning_effort"]) == (
        "openai/gpt-6-luna",
        "low",
    )


def test_a_claim_that_hits_a_rate_limit_carries_on_as_the_same_attempt(
    client, queue, monkeypatch
):
    queue("CLM-1001")
    model = models(
        monkeypatch,
        CLM_1001=[
            call("get_claim", claim_id="CLM-1001"),
            *[RATE_LIMITED] * 4,
            decision("decline", 0),
            AIMessage(content="Declined."),
        ],
    )
    [line] = dispatcher.dispatch("dispatch-1", 3)
    assert line == "CLM-1001: decline, payout $0.00."
    decided = claim(client)
    assert decided["status"] == "decided"
    assert decided["attempts"] == 1
    assert len(model.received) == 7
    steps = client.get("/api/claims/CLM-1001/steps").json()
    texts = [step["text"] for step in steps]
    assert sum(text.startswith("get_claim {") for text in texts) == 1
    assert sum(text.startswith("decide_claim {") for text in texts) == 1
    assert "problem" not in {step["kind"] for step in steps}
    assert {step["thread_id"] for step in steps} == {decided["thread_id"]}


def test_a_claim_still_rate_limited_stays_in_progress_and_the_dispatch_goes_on(
    client, queue, monkeypatch, saved_progress
):
    queue("CLM-1001", "CLM-1008")
    models(
        monkeypatch,
        CLM_1001=[call("get_claim", claim_id="CLM-1001"), *[RATE_LIMITED] * 12],
        CLM_1008=decides("CLM-1008"),
    )
    lines = dispatcher.dispatch("dispatch-1", 3)
    assert sorted(lines) == [
        "CLM-1001 is still in progress after its retries, with its saved progress."
        " The next dispatch carries it on.",
        "CLM-1008: decline, payout $0.00.",
    ]
    stuck = claim(client)
    assert stuck["status"] == "in_progress"
    assert stuck["attempts"] == 1
    config: RunnableConfig = {"configurable": {"thread_id": stuck["thread_id"]}}
    assert graph.build(saved_progress).get_state(config).next == ("agent",)
    assert claim(client, "CLM-1008")["status"] == "decided"
    dispatch = latest(client)
    assert dispatch["status"] == "finished"
    assert dispatch["summary"]["in_progress"] == ["CLM-1001"]


def test_a_claim_that_fails_is_tried_once_more_in_the_same_dispatch(
    client, queue, monkeypatch
):
    queue("CLM-1001", "CLM-1008", "CLM-1011")
    models(
        monkeypatch,
        CLM_1001=[*[TIMEOUT] * 4, *decides("CLM-1001")],
        CLM_1008=[TIMEOUT] * 8,
        CLM_1011=decides("CLM-1011"),
    )
    lines = dispatcher.dispatch("dispatch-1", 3)
    retried = claim(client)
    assert retried["status"] == "decided"
    assert retried["attempts"] == 2
    left = claim(client, "CLM-1008")
    assert left["status"] == "left_for_handler"
    assert left["attempts"] == 2
    assert claim(client, "CLM-1011")["status"] == "decided"
    assert len(lines) == 3
    assert any(line.endswith("Left for a handler after 2 attempts.") for line in lines)
    assert latest(client)["summary"]["left_for_handler"] == ["CLM-1008"]


def test_cost_and_time_are_recorded_with_the_dispatch(client, queue, monkeypatch):
    queue("CLM-1001", "CLM-1008")
    models(monkeypatch, CLM_1001=decides("CLM-1001"), CLM_1008=decides("CLM-1008"))
    dispatcher.dispatch("dispatch-1", 3)
    dispatch = latest(client)
    for worked in dispatch["claims"]:
        assert worked["started_at"] is not None
        assert worked["seconds"] > 0
    assert dispatch["agent_seconds"] == sum(c["seconds"] for c in dispatch["claims"])


def test_a_claim_worked_by_the_dispatcher_is_tagged_with_its_run(
    client, queue, monkeypatch
):
    queue("CLM-1001")
    handlers = traced(monkeypatch)
    models(monkeypatch, CLM_1001=decides("CLM-1001"))
    dispatcher.dispatch("dispatch-1", 3)
    [(name, metadata, session)] = handlers[0].roots
    thread_id = claim(client)["thread_id"]
    assert name == "CLM-1001"
    assert metadata["langfuse_tags"] == ["dispatch-1"]
    assert session == {
        "session_id": f"CLM-1001:{thread_id}",
        "trace_name": "CLM-1001",
        "tags": ["dispatch-1"],
    }


def test_a_dispatch_with_no_claims_finishes(client, queue):
    queue()
    assert dispatcher.dispatch("dispatch-1", 3) == []
    dispatch = latest(client)
    assert (dispatch["claims"], dispatch["status"]) == ([], "finished")


def test_a_dispatcher_that_fails_leaves_its_run_stopped(client, queue, monkeypatch):
    queue("CLM-1001")

    def finish_fails(state):
        raise RuntimeError("The backend went away.")

    monkeypatch.setattr(dispatcher, "finish", finish_fails)
    monkeypatch.setattr(main, "work", decide_now)
    with pytest.raises(RuntimeError, match="The backend went away."):
        dispatcher.dispatch("dispatch-1", 3)
    assert latest(client)["status"] == "stopped"


def test_a_claim_is_never_worked_twice_at_once_in_one_process(client):
    main.working.add("CLM-1001")
    try:
        assert main.work("CLM-1001", "dispatch-1") == (
            "CLM-1001 is already being worked, so it's left to that."
        )
    finally:
        main.working.discard("CLM-1001")
    assert claim(client)["status"] == "waiting"


def test_a_second_start_is_refused_while_a_dispatch_runs(client, queue, monkeypatch):
    queue("CLM-1001")
    release = threading.Event()

    def waits(claim_id, run_id):
        release.wait(5)
        return decide_now(claim_id, run_id)

    monkeypatch.setattr(main, "work", waits)
    agent = TestClient(service.app)
    first = agent.post("/dispatches", json={"max_concurrency": 3})
    assert first.status_code == 202
    run_id = first.json()["run_id"]
    assert run_id.startswith("dispatch-")
    second = agent.post("/dispatches", json={"max_concurrency": 3})
    assert second.status_code == 409
    assert second.json()["detail"] == (
        f"{run_id} is running. Another dispatch, evaluation or round"
        " can start when it ends."
    )
    release.set()
    service.running[-1].done.result()
    assert latest(client)["run_id"] == run_id
    assert latest(client)["status"] == "finished"
    assert agent.post("/dispatches", json={"max_concurrency": 25}).status_code == 202


def test_a_start_needs_between_1_and_25_claim_agents(client):
    agent = TestClient(service.app)
    for n in (0, 26):
        assert agent.post("/dispatches", json={"max_concurrency": n}).status_code == 422
    assert service.running == []


def test_when_the_service_starts_a_run_left_running_is_marked_stopped(client, capsys):
    client.post(
        "/api/dispatches",
        json={
            "run_id": "dispatch-1",
            "max_concurrency": 3,
            "model": "openai/gpt-6-luna",
            "reasoning_effort": "low",
            "config_version": 1,
            "claim_ids": [],
        },
    )
    with TestClient(service.app) as agent:
        assert agent.get("/health").status_code == 200
    assert latest(client)["status"] == "stopped"
    assert "dispatch-1 was left running, so it's marked stopped." in (
        capsys.readouterr().out
    )


def test_the_service_starts_at_once_while_the_backend_is_down(monkeypatch, capsys):
    monkeypatch.setattr(service, "BACKEND_WAIT", 2)
    with TestClient(service.app) as agent:
        assert agent.get("/health").status_code == 200
    monkeypatch.setattr(service, "BACKEND_WAIT", 0)
    stopping = threading.Event()
    service.stop_running_runs(stopping)
    assert capsys.readouterr().out.endswith(
        "The backend didn't answer, so no run was marked stopped.\n"
    )
