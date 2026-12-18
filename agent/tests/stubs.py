"""Stub models for the agent's tests, which never call a real model."""

from langchain_core.language_models.fake_chat_models import GenericFakeChatModel
from langchain_core.messages import AIMessage, BaseMessage
from langchain_core.outputs import ChatGeneration, ChatResult
from pydantic import Field


class StubModel(GenericFakeChatModel):
    """A chat model that gives scripted replies, or raises scripted errors,
    and keeps what it was sent."""

    received: list[list[BaseMessage]] = Field(default_factory=list)

    def bind_tools(self, tools, **kwargs):
        return self

    def _generate(self, messages, *args, **kwargs):
        self.received.append(messages)
        reply = next(self.messages)
        if isinstance(reply, BaseException):
            raise reply
        message = AIMessage(content=reply) if isinstance(reply, str) else reply
        return ChatResult(generations=[ChatGeneration(message=message)])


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
