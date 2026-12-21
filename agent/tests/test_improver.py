import threading

import pytest
from fastapi.testclient import TestClient
from langchain_core.messages import AIMessage, ToolMessage
from langchain_openai import ChatOpenAI
from pydantic import Field

from agent import dispatcher, improver, main, service
from agent.tests.stubs import DeclinesEveryClaim, StubModel, priced
from backend.tests import rounds
from backend.tests.sign_in import as_handler

CHANGE = {
    "instructions": "Decide each claim as the claims manual says.",
    "model": "openai/gpt-6-luna",
    "reasoning_effort": "low",
    "reason": "A rule for each mistake.",
}
RECIPE = {"recipe": "1. Read the results.", "reason": "Shorter."}


class Improver(StubModel):
    """A stub improver that keeps the settings each call was bound with."""

    bound: list[dict] = Field(default_factory=list)

    def bind_tools(self, tools, **kwargs):
        self.bound.append(kwargs)
        return self


def call(name, number, **args):
    """A reply calling one of the improver's tools, at a cost of $0.01."""
    reply = AIMessage(
        content="", tool_calls=[{"name": name, "args": args, "id": f"call-{number}"}]
    )
    return priced(reply, 1000, 100, 0.01)


@pytest.fixture
def improving(monkeypatch):
    """The improver on a stub model, scripted with replies."""

    def use(*replies):
        model = Improver(messages=iter(replies))
        monkeypatch.setattr(improver, "model", lambda: model)
        return model

    return use


@pytest.fixture
def scored(client):
    """Version 1 with its three round runs, from an earlier round, so a round goes
    straight to the improver."""
    rounds.new_round(client, "round-0")
    rounds.scored(client, round_id="round-0")
    rounds.finish(client, "round-0")


@pytest.fixture
def straight_to_the_improver(monkeypatch):
    """Skip the current version's first evaluations, for a test that doesn't need
    its scores."""
    monkeypatch.setattr(improver, "first_evaluations", lambda _round_id: True)


@pytest.fixture
def evaluated(client, monkeypatch):
    """A round's evaluations played out through the backend, each copy decided as
    our handlers decided it, in place of the dispatcher."""

    def evaluate(round_id, run_id, evaluation):
        body = rounds.evaluation(
            run_id, evaluation["claim_set"], evaluation["version"], round_id
        )
        rounds.play(client, body, rounds.as_the_handler)

    monkeypatch.setattr(improver, "evaluate", evaluate)


def wait():
    service.running[-1].done.result()


def start(client):
    response = client.post("/api/rounds/start", headers=as_handler())
    assert response.status_code == 202
    wait()
    return response.json()["round_id"]


def decide(client, round_id, decision, reason=""):
    path = f"/api/rounds/{round_id}/{decision}"
    body = {"reason": reason} if decision == "reject" else None
    response = client.post(path, json=body, headers=as_handler())
    wait()
    return response


def get(client, round_id):
    return client.get(f"/api/rounds/{round_id}").json()


@pytest.mark.usefixtures("agent_service", "scored", "evaluated")
def test_a_round_runs_its_recipe_with_a_handler_approving_each_proposal(
    client, improving
):
    model = improving(
        call("read_results", 1),
        call("propose_change", 2, **CHANGE),
        call("propose_change", 3, **CHANGE),
        call("run_evaluation", 4),
        call("propose_recipe", 5, **RECIPE),
        priced(AIMessage(content="The round is done."), 1000, 100, 0.01),
    )
    round_id = start(client)
    waiting = get(client, round_id)
    assert (waiting["status"], waiting["stage"]) == ("waiting", "change_waiting")
    assert waiting["proposal"]["reason"] == CHANGE["reason"]
    assert len(client.get("/api/configuration/versions").json()) == 1

    decide(client, round_id, "reject", "Too broad.")
    rejection = model.received[2][-1]
    assert isinstance(rejection, ToolMessage)
    assert rejection.text == (
        "User rejected the tool call for `propose_change` with reason: Too broad."
    )
    assert get(client, round_id)["stage"] == "change_waiting"

    decide(client, round_id, "approve")
    approved = model.received[3][-1]
    assert approved.text.startswith("Approved and saved as version 2.")
    verdict = model.received[4][-1].text
    assert verdict.startswith(
        "Kept version 2: accuracy improved by more than the noise. Version 2 is now"
        " the current version."
    )
    assert get(client, round_id)["stage"] == "recipe_waiting"

    decide(client, round_id, "approve")
    finished = get(client, round_id)
    assert (finished["status"], finished["version_tried"], finished["kept"]) == (
        "finished",
        2,
        True,
    )
    assert [(d["kind"], d["decision"], d["reason"]) for d in finished["decisions"]] == [
        ("change", "reject", "Too broad."),
        ("change", "approve", ""),
        ("recipe", "approve", ""),
    ]
    assert len(finished["evaluations"]) == 3
    assert client.get("/api/recipes").json()[0]["recipe"] == RECIPE["recipe"]
    # Six model calls at $0.01, and the judge on three runs of 25 copies.
    assert finished["spent"] == pytest.approx(6 * 0.01 + 75 * 0.00002)
    assert all(kwargs["parallel_tool_calls"] is False for kwargs in model.bound)


@pytest.mark.usefixtures("agent_service", "straight_to_the_improver")
def test_a_proposal_outside_the_models_allowed_goes_straight_back(client, improving):
    model = improving(
        call("propose_change", 1, **CHANGE | {"model": "openai/gpt-7"}),
        AIMessage(content="I'll leave the configuration as it is."),
    )
    round_id = start(client)
    answer = model.received[1][-1].text
    assert answer.endswith(
        "with reason: openai/gpt-7 at low isn't one of the models allowed, so no"
        " handler saw this proposal. The models allowed are openai/gpt-6-luna at"
        " none, low, medium; google/gemini-3.5-flash-lite at minimal, low;"
        " deepseek/deepseek-v4.1-flash at low."
    )
    finished = get(client, round_id)
    assert (finished["status"], finished["version_tried"]) == ("finished", None)
    assert finished["decisions"] == []
    assert finished["why"] == "the improver finished before a verdict"


@pytest.mark.usefixtures("agent_service", "straight_to_the_improver")
def test_an_approval_is_refused_while_a_dispatch_runs(client, improving, monkeypatch):
    improving(call("propose_change", 1, **CHANGE))
    round_id = start(client)
    release = threading.Event()
    monkeypatch.setattr(dispatcher, "dispatch", lambda run_id, n: release.wait(5))
    dispatch_id = (
        TestClient(service.app)
        .post("/dispatches", json={"max_concurrency": 1})
        .json()["run_id"]
    )
    response = client.post(f"/api/rounds/{round_id}/approve", headers=as_handler())
    release.set()
    wait()
    assert response.status_code == 409
    assert response.json()["detail"] == (
        f"{dispatch_id} is running. Another dispatch, evaluation or round can start"
        " when it ends."
    )
    waiting = get(client, round_id)
    assert (waiting["status"], waiting["decisions"]) == ("waiting", [])
    assert len(client.get("/api/configuration/versions").json()) == 1


@pytest.mark.usefixtures("agent_service", "straight_to_the_improver")
def test_a_dispatch_is_refused_while_the_improver_works(client, improving, monkeypatch):
    release = threading.Event()
    monkeypatch.setattr(improver, "improve", lambda round_, start: release.wait(5))
    round_id = client.post("/api/rounds/start", headers=as_handler()).json()["round_id"]
    refused = TestClient(service.app).post("/dispatches", json={"max_concurrency": 1})
    release.set()
    wait()
    assert refused.status_code == 409
    assert refused.json()["detail"].startswith(f"{round_id} is running.")


@pytest.mark.usefixtures("agent_service", "straight_to_the_improver")
def test_a_waiting_round_is_resumed_by_a_new_improver_from_its_checkpoint(
    client, improving
):
    improving(call("read_results", 1), call("propose_change", 2, **CHANGE))
    round_id = start(client)
    # The service restarts: a waiting round is left waiting.
    assert client.post("/api/runs/stop-running").json() == []
    resumed = improving(AIMessage(content="I'll stop here."))
    decide(client, round_id, "approve")
    [messages] = resumed.received
    assert messages[1].text == improver.TASK
    assert messages[-1].text.startswith("Approved and saved as version 2.")
    assert get(client, round_id)["status"] == "finished"


@pytest.mark.usefixtures("agent_service", "straight_to_the_improver")
def test_a_round_stopped_partway_through_its_evaluations_keeps_version_1(
    client, improving, monkeypatch
):
    improving(call("propose_change", 1, **CHANGE), call("run_evaluation", 2))
    round_id = start(client)

    def stopped_during(round_id, run_id, evaluation):
        client.post(f"/api/rounds/{round_id}/stop", headers=as_handler())

    monkeypatch.setattr(improver, "evaluate", stopped_during)
    decide(client, round_id, "approve")
    stopped = get(client, round_id)
    assert (stopped["status"], stopped["kept"], stopped["why"]) == (
        "stopped",
        False,
        "the round was stopped before its verdict",
    )
    assert client.get("/api/configuration/current/agent").json()["number"] == 1


@pytest.mark.usefixtures("agent_service", "straight_to_the_improver")
def test_the_improvers_model_calls_are_capped_for_each_round(client, improving):
    improving(*(call("read_results", n) for n in range(40)))
    round_id = start(client)
    finished = get(client, round_id)
    assert finished["status"] == "finished"
    assert finished["spent"] == pytest.approx(improver.MAX_MODEL_CALLS * 0.01)


@pytest.mark.usefixtures("agent_service")
def test_a_round_runs_its_missing_first_evaluation_through_the_dispatcher(
    client, improving, monkeypatch
):
    rounds.new_round(client, "round-0")
    for run_id, claim_set in (("earlier-1", "evaluation"), ("earlier-2", "held_out")):
        rounds.play(client, rounds.evaluation(run_id, claim_set, round_id="round-0"))
    rounds.finish(client, "round-0")
    round_tags = []

    def tags(run_id):
        round_tags.append(main.round_tag.get())
        return [run_id]

    monkeypatch.setattr(main, "tags", tags)
    claim_agent = DeclinesEveryClaim(messages=iter([]))
    monkeypatch.setattr(main, "model", lambda _config: claim_agent)
    improving(AIMessage(content="Nothing to change."))
    round_id = start(client)
    finished = get(client, round_id)
    [run] = finished["evaluations"]
    assert (run["claim_set"], run["status"], run["round_id"]) == (
        "held_out",
        "finished",
        round_id,
    )
    assert run["max_concurrency"] == 25
    assert run["measures"]["accuracy"] is not None
    # Each claim is tagged with the round as well as its run.
    assert round_tags == [round_id] * 25
    [version] = client.get("/api/configuration/versions").json()
    assert version["scores"]["held_out"]["runs"] == 2


@pytest.mark.usefixtures("agent_service")
def test_a_round_that_cant_afford_its_first_evaluations_finishes(client, improving):
    rounds.new_round(client, "round-0")
    # Two held-out runs at $0.011 a claim could cost $0.55, more than the limit.
    rounds.play(client, rounds.evaluation("dear", round_id="round-0"), cost=0.011)
    rounds.finish(client, "round-0")
    improving()
    round_id = start(client)
    finished = get(client, round_id)
    assert finished["status"] == "finished"
    assert finished["why"] == (
        "Refused: the evaluations could cost about $0.55 and $0.50 of the round's"
        " limit is left"
    )
    assert finished["evaluations"] == []


def test_the_improvers_traces_go_in_one_session_for_the_round(monkeypatch):
    monkeypatch.setenv("LANGFUSE_PUBLIC_KEY", "pk-test")
    monkeypatch.setattr(improver, "CallbackHandler", lambda: "handler")
    config = improver.tracing({"round_id": "round-1", "thread_id": "t", "number": 1})
    assert config.get("metadata") == {"langfuse_session_id": "round-1"}
    assert config.get("callbacks") == ["handler"]
    assert config.get("run_name") == "Improver round 1"


@pytest.mark.usefixtures("agent_service", "straight_to_the_improver")
def test_a_round_whose_improver_fails_is_stopped_with_the_error(client, improving):
    improving(call("propose_change", 1, **CHANGE), ValueError("The model broke."))
    round_id = start(client)
    decide(client, round_id, "approve")
    stopped = get(client, round_id)
    assert (stopped["status"], stopped["kept"], stopped["why"]) == (
        "stopped",
        False,
        "ValueError: The model broke.",
    )
    assert client.get("/api/configuration/current/agent").json()["number"] == 1


@pytest.mark.usefixtures("straight_to_the_improver")
def test_the_service_passes_on_the_backends_refusal_of_a_round(client):
    rounds.new_round(client, "round-0")
    response = TestClient(service.app).post("/rounds", json={"handler_id": "HND-01"})
    assert response.status_code == 409
    assert response.json()["detail"] == "Round 1 is still open"


@pytest.mark.usefixtures("agent_service", "straight_to_the_improver")
def test_there_is_nothing_to_evaluate_before_a_change(client, improving):
    model = improving(call("run_evaluation", 1), AIMessage(content="Done."))
    start(client)
    assert model.received[1][-1].text == (
        "There's no new version to evaluate. Propose a change first."
    )


def test_the_improver_uses_luna_at_medium_or_the_model_in_model_name(monkeypatch):
    monkeypatch.setenv("OPENROUTER_API_KEY", "sk-or-test")
    monkeypatch.delenv("MODEL_NAME", raising=False)
    luna = improver.model()
    assert isinstance(luna, ChatOpenAI)
    assert (luna.model_name, luna.reasoning_effort) == ("openai/gpt-6-luna", "medium")
    monkeypatch.setenv("MODEL_NAME", "openrouter/free")
    free = improver.model()
    assert isinstance(free, ChatOpenAI)
    assert (free.model_name, free.reasoning_effort) == ("openrouter/free", None)
