import importlib
import json
from types import SimpleNamespace

import pytest
from langchain_core.messages import AIMessage, ToolMessage
from langchain_core.runnables import RunnableConfig, RunnableLambda

from agent import graph, main, tools
from agent.tests.conftest import recorded_run
from agent.tests.stubs import call, decision, reads, stub, traced

cli = importlib.import_module("agent.__main__")


def nodes_run(saver, thread_id="thread-1"):
    """The nodes the claim's graph ran, in order, from its saved progress."""
    config: RunnableConfig = {"configurable": {"thread_id": thread_id}}
    history = graph.build(saver).get_state_history(config)
    return [node for snapshot in reversed(list(history)) for node in snapshot.next]


def test_an_approval_within_the_limit_is_paid_by_the_pay_step(client, saved_progress):
    model = stub(
        *reads(),
        decision("approve", 420.0),
        AIMessage(content="Approved $420.00."),
    )
    assert main.run("CLM-1001", "thread-1", None, model) == "Approved $420.00."
    claim = client.get("/api/claims/CLM-1001").json()
    assert claim["status"] == "decided"
    assert claim["thread_id"] == "thread-1"
    assert claim["paid_amount"] == 420.0
    assert nodes_run(saved_progress)[-2:] == ["check", "pay"]
    steps = client.get("/api/claims/CLM-1001/steps").json()
    assert [step["kind"] for step in steps] == [
        *["tool_call", "tool_result"] * 4,
        "message",
    ]
    assert steps[0]["text"] == 'get_claim {"claim_id": "CLM-1001"}'
    assert steps[1]["text"].startswith('get_claim returned {"claim_id":"CLM-1001"')
    assert steps[-1]["text"] == "Approved $420.00."
    assert {step["thread_id"] for step in steps} == {"thread-1"}


def test_the_claim_agent_cannot_pay(client):
    assert "pay_claim" not in {tool.name for tool in tools.TOOLS}
    model = stub(
        call("pay_claim", claim_id="CLM-1001", amount=420.0),
        AIMessage(content="I can't pay."),
    )
    main.run("CLM-1001", "thread-1", None, model)
    [result] = [m for m in model.received[-1] if isinstance(m, ToolMessage)]
    assert result.text.startswith("Error: pay_claim is not a valid tool")
    assert client.get("/api/claims/CLM-1001").json()["paid_amount"] is None


def test_an_approval_over_the_limit_waits_for_a_sign_off_unpaid(client):
    model = stub(*reads(), decision("approve", 1250.0), AIMessage(content="Held."))
    main.run("CLM-1001", "thread-1", None, model)
    claim = client.get("/api/claims/CLM-1001").json()
    assert claim["status"] == "waiting_for_sign_off"
    assert claim["paid_amount"] is None


def test_a_decline_pays_nothing_and_never_reaches_the_pay_step(client, saved_progress):
    model = stub(*reads(), decision("decline", 0), AIMessage(content="Declined."))
    main.run("CLM-1001", "thread-1", None, model)
    claim = client.get("/api/claims/CLM-1001").json()
    assert claim["status"] == "decided"
    assert claim["decision"] == "decline"
    assert claim["payout"] == 0
    assert claim["paid_amount"] is None
    assert "pay" not in nodes_run(saved_progress)
    assert nodes_run(saved_progress)[-1] == "check"


def test_the_graph_has_the_nodes_of_the_claim_agent(saved_progress):
    nodes = set(graph.build(saved_progress).get_graph().nodes)
    assert nodes == {
        "__start__",
        "start",
        "agent",
        "tools",
        "check",
        "sign_off",
        "pay",
        "__end__",
    }


def test_the_agent_works_from_the_instructions_the_backend_serves(client):
    model = stub(AIMessage(content="Done."))
    main.run("CLM-1001", "thread-1", None, model)
    system = model.received[0][0]
    current = client.get("/api/configuration/current/agent").json()
    instructions = current["instructions"]
    assert system.type == "system"
    assert system.text == instructions
    assert "You are the UnderCover Agent." in instructions
    assert "- Section 9: Repeat claims" in instructions


def test_a_section_the_agent_reads_is_recorded_as_a_reading(client):
    model = stub(
        call("read_section", document="manual", section=9),
        call("read_section", document="manual", section=99),
        AIMessage(content="Read."),
    )
    main.run("CLM-1001", "thread-1", None, model)
    readings = [
        step
        for step in client.get("/api/claims/CLM-1001/steps").json()
        if step["kind"] == "reading"
    ]
    assert len(readings) == 1
    title, text = readings[0]["text"].split("\n\n", 1)
    assert title == "Claims manual, section 9: Repeat claims"
    assert "third claim within any 12 month period" in text
    sent = [message.text for message in model.received[-1] if message.type == "tool"]
    assert sent[0] == readings[0]["text"]
    assert "has no section 99" in sent[1]


def test_a_model_reply_with_text_and_tool_calls_is_two_steps():
    message = AIMessage(
        content="Let me read the claim.",
        tool_calls=[{"name": "get_claim", "args": {"claim_id": "C"}, "id": "1"}],
    )
    assert main.describe(message) == [
        ("message", "Let me read the claim."),
        ("tool_call", 'get_claim {"claim_id": "C"}'),
    ]


def test_the_command_line_works_the_claims_given_in_no_run(monkeypatch, capsys):
    monkeypatch.setattr(
        main, "work", lambda claim_id, run_id: f"{claim_id}: decline, run {run_id}."
    )
    cli.main(["CLM-1005", "CLM-1001"])
    assert capsys.readouterr().out == (
        "CLM-1005: decline, run None.\nCLM-1001: decline, run None.\n"
    )


def test_the_command_line_asks_for_a_claim(monkeypatch, capsys):
    worked = []
    monkeypatch.setattr(main, "work", lambda claim_id, run_id: worked.append(claim_id))
    with pytest.raises(SystemExit) as exit_:
        cli.main([])
    assert exit_.value.code == 2
    assert "name a claim to work, such as npm run agent -- CLM-1001." in (
        capsys.readouterr().err
    )
    assert worked == []


def test_the_model_comes_from_the_version_unless_model_name_is_set(monkeypatch):
    monkeypatch.setenv("OPENROUTER_API_KEY", "test-key")
    monkeypatch.delenv("MODEL_NAME", raising=False)
    luna = {"model": "openai/gpt-6-luna", "reasoning_effort": "low"}
    assert main.model(luna).model_name == "openai/gpt-6-luna"
    assert main.model(luna).reasoning_effort == "low"
    assert main.model_settings(luna) == ("openai/gpt-6-luna", "low")
    none = {"model": "openai/gpt-6-luna", "reasoning_effort": "none"}
    assert main.model(none).reasoning_effort == "none"
    gemini = {"model": "google/gemini-3.5-flash-lite", "reasoning_effort": "minimal"}
    assert main.model(gemini).model_name == "google/gemini-3.5-flash-lite"
    assert main.model(gemini).reasoning_effort == "minimal"
    monkeypatch.setenv("MODEL_NAME", "openrouter/free")
    assert main.model(luna).model_name == "openrouter/free"
    assert main.model(luna).reasoning_effort is None
    assert main.model_settings(luna) == ("openrouter/free", "default")


def test_the_payout_tool_works_out_the_payout_through_the_backend(client):
    lines = [
        {"description": "Hard-shell suitcase", "amount": 239.99, "kind": "item"},
        {
            "description": "Three T-shirts",
            "amount": 74.97,
            "quantity": 3,
            "kind": "item",
        },
    ]
    model = stub(
        call(
            "calculate_payout",
            policy_id="POL-2001",
            benefit="baggage",
            lines=lines,
            paid_by_others=100.0,
        ),
        AIMessage(content="Worked out."),
    )
    main.run("CLM-1011", "thread-1", None, model)
    [result] = [m for m in model.received[-1] if isinstance(m, ToolMessage)]
    assert json.loads(result.text)["payout"] == 164.96
    call_step, result_step = client.get("/api/claims/CLM-1011/steps").json()[:2]
    assert call_step["kind"] == "tool_call"
    assert call_step["text"].startswith('calculate_payout {"policy_id": "POL-2001"')
    assert result_step["kind"] == "tool_result"
    assert result_step["text"].startswith("calculate_payout returned")
    assert '"payout":164.96' in result_step["text"]


def test_a_claim_is_not_traced_without_langfuse_keys(client):
    assert main.tracing("CLM-1001", "thread-1", "dispatch-1") == {
        "configurable": {"thread_id": "thread-1"}
    }


def test_a_claim_is_traced_in_one_session_for_the_claim_and_thread(client, monkeypatch):
    handlers = traced(monkeypatch)
    main.run("CLM-1001", "thread-1", None, stub(AIMessage(content="Done.")))
    [(name, metadata, session)] = handlers[0].roots
    assert name == "CLM-1001"
    assert metadata["langfuse_tags"] == []
    assert session == {
        "session_id": "CLM-1001:thread-1",
        "trace_name": "CLM-1001",
        "tags": [],
    }


def test_a_claim_worked_inside_another_run_keeps_its_session_and_tag(
    client, monkeypatch
):
    handlers = traced(monkeypatch)
    recorded_run(client)
    outer = RunnableLambda(
        lambda _: main.run(
            "CLM-1001", "thread-1", "dispatch-1", stub(AIMessage(content="Done."))
        )
    )
    outer.invoke(None)
    [(name, metadata, session)] = handlers[0].roots
    assert name == "CLM-1001"
    assert metadata["langfuse_tags"] == ["dispatch-1"]
    assert session == {
        "session_id": "CLM-1001:thread-1",
        "trace_name": "CLM-1001",
        "tags": ["dispatch-1"],
    }


def test_traces_are_sent_only_with_langfuse_keys(monkeypatch):
    flushed = []
    monkeypatch.setattr(
        main, "get_client", lambda: SimpleNamespace(flush=lambda: flushed.append(1))
    )
    main.flush_traces()
    assert flushed == []
    monkeypatch.setenv("LANGFUSE_PUBLIC_KEY", "pk-test")
    main.flush_traces()
    assert flushed == [1]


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
        cli.start(["CLM-1001"])
    assert stop.value.code == 130
    assert flushed == [1]
    assert capsys.readouterr().out == (
        "Stopped. The claim carries on from where it got to when it's next worked.\n"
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
