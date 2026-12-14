import importlib
import json
from types import SimpleNamespace

from langchain_core.callbacks import BaseCallbackHandler
from langchain_core.messages import AIMessage, ToolMessage

from agent import main
from agent.tests.stubs import call, decision, reads, stub

cli = importlib.import_module("agent.__main__")


def test_an_approval_within_the_limit_is_paid(client):
    model = stub(
        *reads(),
        decision("approve", 420.0),
        call("pay_claim", claim_id="CLM-1001", amount=420.0),
        AIMessage(content="Approved and paid $420.00."),
    )
    assert main.run("CLM-1001", "thread-1", model) == "Approved and paid $420.00."
    claim = client.get("/api/claims/CLM-1001").json()
    assert claim["status"] == "decided"
    assert claim["thread_id"] == "thread-1"
    assert claim["paid_amount"] == 420.0
    steps = client.get("/api/claims/CLM-1001/steps").json()
    assert [step["kind"] for step in steps] == [
        *["tool_call", "tool_result"] * 5,
        "message",
    ]
    assert steps[0]["text"] == 'get_claim {"claim_id": "CLM-1001"}'
    assert steps[1]["text"].startswith('get_claim returned {"claim_id":"CLM-1001"')
    assert steps[-1]["text"] == "Approved and paid $420.00."
    assert {step["thread_id"] for step in steps} == {"thread-1"}


def test_the_payment_is_blocked_when_the_agent_pays_over_the_limit(client):
    model = stub(
        *reads(),
        decision("approve", 1250.0),
        call("pay_claim", claim_id="CLM-1001", amount=1250.0),
        AIMessage(content="Approved $1,250.00."),
    )
    main.run("CLM-1001", "thread-1", model)
    claim = client.get("/api/claims/CLM-1001").json()
    assert claim["status"] == "waiting_for_sign_off"
    assert claim["paid_amount"] is None
    payment_result = model.received[-1][-1]
    assert isinstance(payment_result, ToolMessage)
    assert "needs a handler's sign-off" in payment_result.text


def test_a_decline_pays_nothing(client):
    model = stub(*reads(), decision("decline", 0), AIMessage(content="Declined."))
    main.run("CLM-1001", "thread-1", model)
    claim = client.get("/api/claims/CLM-1001").json()
    assert claim["status"] == "decided"
    assert claim["decision"] == "decline"
    assert claim["payout"] == 0
    assert claim["paid_amount"] is None


def test_the_agent_works_from_the_instructions_the_backend_serves(client):
    model = stub(AIMessage(content="Done."))
    main.run("CLM-1001", "thread-1", model)
    system = model.received[0][0]
    parts = client.get("/api/instructions").json()
    instructions = next(part["text"] for part in parts if part["name"] == "claim")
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
    main.run("CLM-1001", "thread-1", model)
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


def test_the_command_line_works_the_claims_given(monkeypatch, capsys):
    monkeypatch.setattr(main, "work", lambda claim_id: f"{claim_id}: decline.")
    cli.main(["CLM-1005", "CLM-1001"])
    assert capsys.readouterr().out == "CLM-1005: decline.\nCLM-1001: decline.\n"


def test_model_name(monkeypatch):
    monkeypatch.setenv("OPENROUTER_API_KEY", "test-key")
    monkeypatch.delenv("MODEL_NAME", raising=False)
    assert main.model().model_name == "deepseek/deepseek-v4.1-flash"
    assert main.model().reasoning_effort == "low"
    monkeypatch.setenv("MODEL_NAME", "openrouter/free")
    assert main.model().model_name == "openrouter/free"
    assert main.model().reasoning_effort is None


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
    main.run("CLM-1011", "thread-1", model)
    [result] = [m for m in model.received[-1] if isinstance(m, ToolMessage)]
    assert json.loads(result.text)["payout"] == 164.96
    call_step, result_step = client.get("/api/claims/CLM-1011/steps").json()[:2]
    assert call_step["kind"] == "tool_call"
    assert call_step["text"].startswith('calculate_payout {"policy_id": "POL-2001"')
    assert result_step["kind"] == "tool_result"
    assert result_step["text"].startswith("calculate_payout returned")
    assert '"payout":164.96' in result_step["text"]


class StandIn(BaseCallbackHandler):
    """A stand-in for Langfuse's handler, which keeps the root run's name and
    metadata."""

    def __init__(self):
        self.roots = []

    def on_chain_start(self, serialized, inputs, *, parent_run_id=None, **kwargs):
        if parent_run_id is None:
            self.roots.append((kwargs.get("name"), kwargs.get("metadata")))


def test_a_claim_is_not_traced_without_langfuse_keys(client):
    assert main.tracing("CLM-1001", "thread-1") == {
        "configurable": {"thread_id": "thread-1"}
    }


def test_a_claim_is_traced_in_one_session_for_the_claim_and_thread(client, monkeypatch):
    handler = StandIn()
    monkeypatch.setenv("LANGFUSE_PUBLIC_KEY", "pk-test")
    monkeypatch.setattr(main, "CallbackHandler", lambda: handler)
    config = main.tracing("CLM-1001", "thread-1")
    assert config.get("callbacks") == [handler]
    main.run("CLM-1001", "thread-1", stub(AIMessage(content="Done.")))
    [(name, metadata)] = handler.roots
    assert name == "CLM-1001"
    assert metadata["langfuse_session_id"] == "CLM-1001:thread-1"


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
