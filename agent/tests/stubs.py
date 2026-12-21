"""Stub models for the agent's tests, which never call a real model, and a
stand-in for Langfuse."""

from collections.abc import Iterator
from contextlib import contextmanager
from typing import Any

from langchain_core.callbacks import BaseCallbackHandler
from langchain_core.language_models.fake_chat_models import GenericFakeChatModel
from langchain_core.messages import AIMessage, BaseMessage, ToolMessage
from langchain_core.outputs import ChatGeneration, ChatResult
from pydantic import Field

from agent import main


class StubModel(GenericFakeChatModel):
    """A chat model that gives scripted replies, or raises scripted errors,
    and keeps what it was sent."""

    received: list[list[BaseMessage]] = Field(default_factory=list)

    def bind_tools(self, tools, **kwargs):
        return self

    def next_reply(self, messages):
        return next(self.messages)

    def _generate(self, messages, *args, **kwargs):
        self.received.append(messages)
        reply = self.next_reply(messages)
        if isinstance(reply, BaseException):
            raise reply
        message = AIMessage(content=reply) if isinstance(reply, str) else reply
        return ChatResult(generations=[ChatGeneration(message=message)])


class PerClaimModel(StubModel):
    """A stub model for claim agents working at once: each claim gets its own
    scripted replies, found by the claim named in the agent's task."""

    scripts: dict[str, Iterator[Any]] = Field(default_factory=dict)

    def next_reply(self, messages):
        claim_id = messages[1].text.removeprefix("Decide claim ").rstrip(".")
        return next(self.scripts[claim_id])


class DeclinesEveryClaim(StubModel):
    """A stub claim agent that declines whichever claim it's given, straight away."""

    def next_reply(self, messages):
        if isinstance(messages[-1], ToolMessage):
            return AIMessage(content="Decided.")
        claim_id = messages[1].text.removeprefix("Decide claim ").rstrip(".")
        return decision("decline", 0.0, claim_id)


def per_claim(**scripts):
    """Scripted replies for each claim, by its id with _ for -: CLM_1001=[...]."""
    return PerClaimModel(
        messages=iter([]),
        scripts={
            claim_id.replace("_", "-"): iter(replies)
            for claim_id, replies in scripts.items()
        },
    )


def decides(claim_id, decision_="decline", payout=0.0):
    """The replies of a claim agent that decides the claim straight away."""
    return [decision(decision_, payout, claim_id), AIMessage(content="Decided.")]


def call(name, **args):
    return AIMessage(
        content="", tool_calls=[{"name": name, "args": args, "id": f"call-{name}"}]
    )


def decision(decision, payout, claim_id="CLM-1001"):
    return call(
        "decide_claim",
        claim_id=claim_id,
        decision=decision,
        payout=payout,
        reasons="The flight was canceled and the receipts cover the costs.",
        policy_section="Section 3, Trip Delay",
    )


def reads():
    return [
        call("get_claim", claim_id="CLM-1001"),
        call("get_policy", policy_id="POL-2001"),
        call("get_claim_history", customer_id="CUS-3001"),
    ]


def stub(*replies):
    return StubModel(messages=iter(replies))


def priced(message, input_tokens, output_tokens, cost):
    """A reply carrying its tokens, and its cost as OpenRouter reports it."""
    message.usage_metadata = {
        "input_tokens": input_tokens,
        "output_tokens": output_tokens,
        "total_tokens": input_tokens + output_tokens,
    }
    message.response_metadata = {"token_usage": {"cost": cost}}
    return message


class StandIn(BaseCallbackHandler):
    """A stand-in for Langfuse's handler, which keeps the name and metadata of
    the first run it sees, and the session and tags set while it starts."""

    def __init__(self, sessions):
        self.sessions = sessions
        self.roots = []

    def on_chain_start(self, serialized, inputs, *, run_id, **kwargs):
        if not self.roots:
            self.roots.append(
                (kwargs.get("name"), kwargs.get("metadata"), dict(self.sessions))
            )


def record_sessions(monkeypatch):
    """Record the session and tags Langfuse is told to put on every span."""
    sessions = {}

    @contextmanager
    def propagate_attributes(session_id, trace_name, tags):
        sessions.update(session_id=session_id, trace_name=trace_name, tags=tags)
        yield
        sessions.clear()

    monkeypatch.setattr(main, "propagate_attributes", propagate_attributes)
    return sessions


def traced(monkeypatch):
    """A stand-in Langfuse handler for each claim run, as with Langfuse's keys."""
    sessions = record_sessions(monkeypatch)
    handlers = []
    monkeypatch.setenv("LANGFUSE_PUBLIC_KEY", "pk-test")
    monkeypatch.setattr(
        main,
        "CallbackHandler",
        lambda: handlers.append(StandIn(sessions)) or handlers[-1],
    )
    return handlers
