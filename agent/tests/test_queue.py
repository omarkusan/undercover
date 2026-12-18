import importlib

import pytest
from langchain_core.messages import AIMessage, HumanMessage, ToolMessage

from agent import main, queue_agent
from agent.tests.stubs import call, decision, stub

cli = importlib.import_module("agent.__main__")

TIMEOUT = TimeoutError("The model took too long.")


@pytest.fixture
def claim_models(monkeypatch):
    """Give each claim agent the next scripted model, in the order they start."""
    models = []
    monkeypatch.setattr(main, "model", lambda: models.pop(0))
    return models


def decides(claim_id):
    return stub(decision("decline", 0, claim_id), AIMessage(content="Declined."))


def fails():
    return stub(*[TIMEOUT] * 4)


def work(claim_id):
    return call("work_claim", claim_id=claim_id)


def todo_list(*items):
    return call(
        "write_todos",
        todos=[{"text": text, "status": status} for text, status in items],
    )


def results(model, tool="work_claim"):
    """The results of one tool that the queue agent received, in order."""
    return [
        message.text
        for message in model.received[-1]
        if isinstance(message, ToolMessage) and message.name == tool
    ]


def status(client, claim_id):
    return client.get(f"/api/claims/{claim_id}").json()["status"]


def latest_run(client):
    return client.get("/api/runs/latest").json()


def test_a_run_works_its_claims_and_keeps_its_to_do_list(client, claim_models, capsys):
    claim_models += [decides("CLM-1001"), decides("CLM-1008")]
    queue = stub(
        call("list_waiting_claims"),
        todo_list(("Work CLM-1001", "in_progress"), ("Work CLM-1008", "to_do")),
        work("CLM-1001"),
        todo_list(("Work CLM-1001", "done"), ("Work CLM-1008", "in_progress")),
        work("CLM-1008"),
        todo_list(("Work CLM-1001", "done"), ("Work CLM-1008", "done")),
        AIMessage(content="Worked 2 claims, both declined."),
    )
    summary = queue_agent.run_queue(2, queue)

    assert summary == "Worked 2 claims, both declined."
    run = latest_run(client)
    assert run["status"] == "finished"
    assert run["summary"] == summary
    assert run["max_claims"] == 2
    assert run["todos"] == [
        {"text": "Work CLM-1001", "status": "done"},
        {"text": "Work CLM-1008", "status": "done"},
    ]
    assert status(client, "CLM-1001") == "decided"
    assert status(client, "CLM-1008") == "decided"
    assert capsys.readouterr().out == (
        "CLM-1001: decline, payout $0.00.\nCLM-1008: decline, payout $0.00.\n"
    )

    system, task = queue.received[0][:2]
    parts = client.get("/api/instructions").json()
    assert system.text == next(p["text"] for p in parts if p["name"] == "queue")
    assert task.text == "Work the waiting claims. This run is capped at 2 claims."
    [listing] = results(queue, "list_waiting_claims")
    assert listing.splitlines()[0] == (
        "CLM-1001 | trip_delay | submitted 2026-06-24 | claimed $420.00"
        " | Flight home canceled by the airline, rebooked the next morning"
    )
    assert len(listing.splitlines()) == 25


def test_the_to_do_list_fills_in_as_the_run_goes(client, claim_models, monkeypatch):
    claim_models.append(decides("CLM-1001"))
    seen = []
    work_claim = main.work

    def watch(claim_id, run_id, llm=None):
        seen.append(latest_run(client)["todos"])
        return work_claim(claim_id, run_id, llm)

    monkeypatch.setattr(main, "work", watch)
    queue = stub(
        todo_list(("Work CLM-1001", "in_progress")),
        work("CLM-1001"),
        AIMessage(content="Done."),
    )
    queue_agent.run_queue(1, queue)
    assert seen == [[{"text": "Work CLM-1001", "status": "in_progress"}]]


def test_a_run_never_works_more_than_its_cap(client, claim_models):
    claim_models += [decides("CLM-1001"), decides("CLM-1008")]
    queue = stub(
        work("CLM-1001"),
        work("CLM-1008"),
        work("CLM-1011"),
        AIMessage(content="Done."),
    )
    queue_agent.run_queue(2, queue)
    assert results(queue)[2] == (
        "This run is capped at 2 claims and has worked 2, so CLM-1011 stays waiting."
    )
    assert status(client, "CLM-1011") == "waiting"
    assert client.get("/api/claims/CLM-1011/steps").json() == []
    claims = client.get("/api/claims").json()
    assert sum(claim["status"] != "waiting" for claim in claims) == 2


def test_a_failed_claim_goes_back_in_the_queue_and_is_tried_again(client, claim_models):
    claim_models += [fails(), decides("CLM-1001")]
    queue = stub(work("CLM-1001"), work("CLM-1001"), AIMessage(content="Done."))
    queue_agent.run_queue(1, queue)
    first, second = results(queue)
    assert first.startswith("CLM-1001 failed: TimeoutError")
    assert first.endswith("Back in the queue for another try.")
    assert second == "CLM-1001: decline, payout $0.00."
    claim = client.get("/api/claims/CLM-1001").json()
    assert claim["status"] == "decided"
    assert claim["attempts"] == 2


def test_a_claim_that_fails_twice_is_left_for_a_handler_and_the_run_goes_on(
    client, claim_models
):
    claim_models += [fails(), fails(), decides("CLM-1008")]
    queue = stub(
        work("CLM-1001"),
        work("CLM-1001"),
        work("CLM-1001"),
        work("CLM-1008"),
        AIMessage(content="Done."),
    )
    queue_agent.run_queue(2, queue)
    lines = results(queue)
    assert lines[1].endswith("Left for a handler after 2 attempts.")
    assert lines[2] == (
        "CLM-1001 isn't waiting (it's left_for_handler), so there's nothing to work."
    )
    assert lines[3] == "CLM-1008: decline, payout $0.00."
    assert status(client, "CLM-1001") == "left_for_handler"
    assert latest_run(client)["status"] == "finished"


def test_the_agent_is_sent_back_to_a_claim_it_missed(client, claim_models, capsys):
    claim_models += [decides("CLM-1001"), decides("CLM-1008")]
    queue = stub(
        work("CLM-1001"),
        AIMessage(content="Done after one."),
        work("CLM-1008"),
        AIMessage(content="Done after two."),
    )
    assert queue_agent.run_queue(2, queue) == "Done after two."
    reminder = queue.received[2][-1]
    assert isinstance(reminder, HumanMessage)
    assert reminder.text == (
        "Check for missed claims: CLM-1008 still waiting within this run's cap"
        " of 2. Work them, then finish."
    )
    assert reminder.text in capsys.readouterr().out
    assert status(client, "CLM-1008") == "decided"


def test_the_agent_is_sent_back_to_a_claim_to_try_again(client, claim_models):
    claim_models += [fails(), decides("CLM-1001")]
    queue = stub(
        work("CLM-1001"),
        AIMessage(content="Done."),
        work("CLM-1001"),
        AIMessage(content="Done."),
    )
    queue_agent.run_queue(1, queue)
    assert (
        "Check for missed claims: CLM-1001 still waiting" in queue.received[2][-1].text
    )
    assert status(client, "CLM-1001") == "decided"


def test_a_new_run_releases_a_claim_a_stopped_run_left_in_progress(
    client, claim_models
):
    client.post("/api/claims/CLM-1005/start", json={"thread_id": "stopped-run"})
    claim_models.append(decides("CLM-1001"))
    queue_agent.run_queue(1, stub(work("CLM-1001"), AIMessage(content="Done.")))
    assert status(client, "CLM-1005") == "waiting"
    [problem] = client.get("/api/claims/CLM-1005/steps").json()
    assert problem["text"] == (
        "The run working this claim stopped before the claim was decided."
        " Back in the queue for another try."
    )


def test_a_queue_agent_that_fails_leaves_its_run_stopped(client):
    with pytest.raises(TimeoutError):
        queue_agent.run_queue(1, stub(*[TIMEOUT] * 4))
    run = latest_run(client)
    assert run["status"] == "stopped"
    assert run["summary"] == "The run stopped: TimeoutError: The model took too long."


def test_a_queue_agent_going_round_in_circles_is_stopped(client):
    queue = stub(*[call("list_waiting_claims") for _ in range(30)])
    queue_agent.run_queue(1, queue)
    assert len(queue.received) == 15
    assert latest_run(client)["status"] == "finished"
    claims = client.get("/api/claims").json()
    assert {claim["status"] for claim in claims} == {"waiting"}


def test_the_command_line_runs_the_queue(client, monkeypatch, capsys):
    caps = []
    monkeypatch.setattr(
        queue_agent, "run_queue", lambda cap: caps.append(cap) or "Done."
    )
    cli.main(["--cap", "5"])
    cli.main(["--max", "3"])
    cli.main([])
    cli.main(["--cap", "0"])
    assert caps == [5, 3, 25]
    assert capsys.readouterr().out == "Done.\nDone.\nDone.\nNo claims to work.\n"


def test_ctrl_c_stops_the_run_at_once(monkeypatch, capsys):
    def stopped(futures, timeout):
        raise KeyboardInterrupt

    def exit_now(code):
        raise SystemExit(code)

    flushed = []
    monkeypatch.setattr(cli, "main", lambda args: None)
    monkeypatch.setattr(cli, "wait", stopped)
    monkeypatch.setattr(cli.os, "_exit", exit_now)
    monkeypatch.setattr(main, "flush_traces", lambda: flushed.append(1))
    with pytest.raises(SystemExit) as stop:
        cli.start(["--cap", "1"])
    assert stop.value.code == 130
    assert flushed == [1]
    assert capsys.readouterr().out == (
        "Stopped. The next run carries on from where this one got to.\n"
    )


def test_the_command_line_sends_its_traces_when_it_ends(monkeypatch):
    flushed = []
    monkeypatch.setattr(cli, "main", lambda args: None)
    monkeypatch.setattr(main, "flush_traces", lambda: flushed.append(1))
    cli.start([])
    assert flushed == [1]


def test_an_error_in_the_run_reaches_the_command_line(monkeypatch):
    def fails(args):
        raise TimeoutError("The model took too long.")

    monkeypatch.setattr(cli, "main", fails)
    with pytest.raises(TimeoutError):
        cli.start([])
