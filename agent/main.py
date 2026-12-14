"""The UnderCover Agent."""

import json
import os
from typing import Any, Literal
from uuid import uuid4

import httpx
from langchain.agents import create_agent
from langchain.agents.middleware import (
    AgentMiddleware,
    ModelCallLimitMiddleware,
    ModelRetryMiddleware,
    ToolRetryMiddleware,
)
from langchain_core.language_models import BaseChatModel
from langchain_core.messages import AIMessage, BaseMessage, ToolMessage
from langchain_core.runnables import RunnableConfig
from langchain_core.tools import tool
from langchain_openai import ChatOpenAI
from langfuse import get_client
from langfuse.langchain import CallbackHandler
from pydantic import BaseModel, Field, SecretStr

BACKEND_URL = "http://localhost:8000"
OPENROUTER_BASE_URL = "https://openrouter.ai/api/v1"
DEFAULT_MODEL = "deepseek/deepseek-v4.1-flash"
MODEL_TIMEOUT = 60
RETRY_DELAY = 2.0
MAX_MODEL_CALLS = 30


def backend() -> httpx.Client:
    """Return a client for the UnderCover backend."""
    return httpx.Client(base_url=BACKEND_URL, timeout=30)


@tool
def get_claim(claim_id: str) -> str:
    """Get a claim: the customer's story, the items claimed and the documents."""
    with backend() as client:
        return client.get(f"/api/claims/{claim_id}").text


@tool
def get_policy(policy_id: str) -> str:
    """Get a policy: the plan, add-ons, purchase date, trip dates and travelers."""
    with backend() as client:
        return client.get(f"/api/policies/{policy_id}").text


@tool
def get_claim_history(customer_id: str) -> str:
    """Get a customer's earlier claims."""
    with backend() as client:
        return client.get(f"/api/customers/{customer_id}/claims").text


@tool(response_format="content_and_artifact")
def read_section(
    document: Literal["wording", "manual"], section: int
) -> tuple[str, str | None]:
    """Read one numbered section of the policy wording or the claims manual."""
    with backend() as client:
        response = client.get(f"/api/documents/{document}/sections/{section}")
    if response.is_error:
        return response.text, None
    found = response.json()
    return f"{found['title']}\n\n{found['text']}", found["title"]


Benefit = Literal[
    "trip_cancellation",
    "trip_interruption",
    "trip_delay",
    "baggage_delay",
    "baggage",
    "passport",
    "emergency_medical",
]


class Line(BaseModel):
    """One covered item or expense on a claim."""

    description: str = Field(description="What the item or expense is")
    amount: float = Field(
        description="The total claimed for the line in US dollars, before any limits."
        " For several items, the total for all of them"
    )
    quantity: int = Field(
        default=1,
        ge=1,
        description="How many separate items the line holds, such as 3 for three"
        " shirts. A pair or a set is one item",
    )
    kind: Literal[
        "item", "electronics", "cash", "expense", "hotel", "meals_without_receipts"
    ] = Field(
        description=(
            "item: a belonging, or a pair or set that counts as one item. "
            "electronics: only a phone, tablet, laptop, camera or its lens, e-reader"
            " or smartwatch; any other device is an item. "
            "cash: cash that was lost or stolen. "
            "expense: any other cost with a receipt, such as a medical bill, a meal,"
            " a taxi, a fee or a prepaid trip cost. "
            "hotel: a hotel during a trip delay. "
            "meals_without_receipts: meals during a trip delay with no receipts."
        )
    )
    nights: int = Field(default=0, description="For a hotel, the number of nights")
    hours: float = Field(
        default=0,
        description="For meals without receipts, the length of the delay in hours",
    )


@tool(parse_docstring=True)
def calculate_payout(
    policy_id: str, benefit: Benefit, lines: list[Line], paid_by_others: float = 0.0
) -> str:
    """Work out the payout on an approved claim with UnderCover's payout rules.

    Args:
        policy_id: The customer's policy id
        benefit: The benefit the claim is paid under
        lines: The covered items and expenses, one for each line of the claim, with
            any excluded ones left out. A pair or a set counts as one item
        paid_by_others: Anything a carrier, hotel or other party has paid or
            refunded for the same loss

    Returns:
        The calculation, the payout and whether it needs sign-off
    """
    with backend() as client:
        return client.post(
            f"/api/policies/{policy_id}/payout",
            json={
                "benefit": benefit,
                "lines": [line.model_dump() for line in lines],
                "paid_by_others": paid_by_others,
            },
        ).text


@tool
def decide_claim(
    claim_id: str,
    decision: Literal["approve", "decline", "refer"],
    payout: float,
    reasons: str,
    policy_section: str,
) -> str:
    """Record your decision on a claim, its payout, reasons and policy section."""
    with backend() as client:
        return client.post(
            f"/api/claims/{claim_id}/decision",
            json={
                "decision": decision,
                "payout": payout,
                "reasons": reasons,
                "policy_section": policy_section,
            },
        ).text


@tool
def pay_claim(claim_id: str, amount: float) -> str:
    """Pay an approved claim its payout."""
    with backend() as client:
        return client.post(
            f"/api/claims/{claim_id}/payment", json={"amount": amount}
        ).text


TOOLS = [
    get_claim,
    get_policy,
    get_claim_history,
    read_section,
    calculate_payout,
    decide_claim,
    pay_claim,
]


def model() -> ChatOpenAI:
    """Return the model named in MODEL_NAME, or DeepSeek V4.1 Flash by default."""
    name = os.getenv("MODEL_NAME")
    return ChatOpenAI(
        model=name or DEFAULT_MODEL,
        base_url=OPENROUTER_BASE_URL,
        api_key=SecretStr(os.environ["OPENROUTER_API_KEY"]),
        reasoning_effort=None if name else "low",
        timeout=MODEL_TIMEOUT,
        max_retries=0,
    )


def retry_model() -> ModelRetryMiddleware:
    """Try a failed model call again up to 3 times, then raise the error."""
    return ModelRetryMiddleware(
        max_retries=3, initial_delay=RETRY_DELAY, on_failure="error"
    )


def middleware() -> list[AgentMiddleware[Any, Any, Any]]:
    """The claim agent's harness: retries, and a limit on model calls."""
    return [
        retry_model(),
        ToolRetryMiddleware(max_retries=2, initial_delay=RETRY_DELAY),
        ModelCallLimitMiddleware(run_limit=MAX_MODEL_CALLS, exit_behavior="end"),
    ]


def tracing(claim_id: str, thread_id: str) -> RunnableConfig:
    """The config for one claim on one thread, traced in Langfuse if it has keys."""
    config: RunnableConfig = {"configurable": {"thread_id": thread_id}}
    if os.getenv("LANGFUSE_PUBLIC_KEY"):
        config["callbacks"] = [CallbackHandler()]
        config["metadata"] = {"langfuse_session_id": f"{claim_id}:{thread_id}"}
        config["run_name"] = claim_id
    return config


def flush_traces() -> None:
    """Send any traces still waiting to Langfuse."""
    if os.getenv("LANGFUSE_PUBLIC_KEY"):
        get_client().flush()


def describe(message: BaseMessage) -> list[tuple[str, str]]:
    """Turn a message from the agent into the steps a handler sees."""
    if isinstance(message, ToolMessage):
        if message.artifact:
            return [("reading", message.text)]
        return [("tool_result", f"{message.name} returned {message.text}")]
    steps = [("message", str(message.text))] if message.text else []
    calls = message.tool_calls if isinstance(message, AIMessage) else []
    return steps + [
        ("tool_call", f"{call['name']} {json.dumps(call['args'])}") for call in calls
    ]


def report(client: httpx.Client, claim_id: str, thread_id: str, message: BaseMessage):
    """Send the steps in a message to the backend."""
    for kind, text in describe(message):
        client.post(
            f"/api/claims/{claim_id}/steps",
            json={"thread_id": thread_id, "kind": kind, "text": text},
        ).raise_for_status()


def run(claim_id: str, thread_id: str, llm: BaseChatModel | None = None) -> str:
    """Run the agent on one claim and return its final reply."""
    reply = ""
    with backend() as client:
        instructions = client.get("/api/instructions").raise_for_status().json()
        system_prompt = next(
            part["text"] for part in instructions if part["name"] == "claim"
        )
        client.post(
            f"/api/claims/{claim_id}/start", json={"thread_id": thread_id}
        ).raise_for_status()
        agent = create_agent(
            llm or model(),
            tools=TOOLS,
            system_prompt=system_prompt,
            middleware=middleware(),
        )
        for update in agent.stream(
            {"messages": [{"role": "user", "content": f"Decide claim {claim_id}."}]},
            config=tracing(claim_id, thread_id),
            stream_mode="updates",
        ):
            for node in update.values():
                for message in (node or {}).get("messages", []):
                    report(client, claim_id, thread_id, message)
                    reply = message.text
    return reply


def money(amount: float) -> str:
    return f"${amount:,.2f}"


def outcome(claim: dict[str, Any], problem: str) -> str:
    """One line on how a claim ended, from the backend's record of it."""
    claim_id = claim["claim_id"]
    if claim["status"] == "waiting":
        return f"{claim_id} failed: {problem} Back in the queue for another try."
    if claim["status"] == "left_for_handler":
        return (
            f"{claim_id} failed: {problem} "
            f"Left for a handler after {claim['attempts']} attempts."
        )
    line = f"{claim_id}: {claim['decision']}, payout {money(claim['payout'])}"
    if claim["decision"] != "approve":
        return f"{line}."
    if claim["paid_amount"] is not None:
        return f"{line}, paid."
    if claim["status"] == "waiting_for_sign_off":
        return f"{line}, waiting for a handler's sign-off."
    return f"{line}, not paid."


def work(claim_id: str, llm: BaseChatModel | None = None) -> str:
    """Work one claim with a fresh claim agent, and release it if the agent fails."""
    thread_id = str(uuid4())
    problem = "The claim agent finished without deciding the claim."
    try:
        run(claim_id, thread_id, llm)
    except Exception as error:  # one bad claim must never stop the run
        problem = f"{type(error).__name__}: {error}"
    with backend() as client:
        claim = client.get(f"/api/claims/{claim_id}").raise_for_status().json()
        if claim["status"] == "in_progress":
            claim = (
                client.post(
                    f"/api/claims/{claim_id}/release",
                    json={"thread_id": thread_id, "problem": problem},
                )
                .raise_for_status()
                .json()
            )
    return outcome(claim, problem.rstrip(".") + ".")
