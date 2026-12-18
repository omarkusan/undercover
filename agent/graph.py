"""The claim agent: a hand-written LangGraph graph, with its progress saved after every
step by LangGraph's Postgres checkpointer."""

import os
from dataclasses import dataclass
from functools import cache
from typing import Annotated, Any, TypedDict

from langchain_core.language_models import BaseChatModel
from langchain_core.messages import AIMessage, AnyMessage, SystemMessage
from langgraph.checkpoint.base import BaseCheckpointSaver
from langgraph.checkpoint.postgres import PostgresSaver
from langgraph.graph import END, START, StateGraph
from langgraph.graph.message import add_messages
from langgraph.graph.state import CompiledStateGraph
from langgraph.prebuilt import ToolNode
from langgraph.runtime import Runtime
from langgraph.types import RetryPolicy, interrupt
from psycopg import Connection
from psycopg.rows import DictRow, dict_row
from psycopg_pool import ConnectionPool

from agent import tools

RETRY_DELAY = 2.0
MAX_MODEL_CALLS = 30
SCHEMA = "undercover"
MAX_CONNECTIONS = 4
POOL_WAIT = 120

Pool = ConnectionPool[Connection[DictRow]]


class ClaimState(TypedDict):
    """What the graph keeps for one claim."""

    messages: Annotated[list[AnyMessage], add_messages]
    claim_id: str
    thread_id: str
    model_calls: int
    status: str
    decision: str | None
    payout: float | None
    signed_off_by: str | None


@dataclass
class ClaimContext:
    """What each run of the graph is given: the model, the claim instructions, and
    the dispatch or evaluation it works in, or none."""

    model: BaseChatModel
    instructions: str
    run_id: str | None


def start(state: ClaimState) -> dict[str, Any]:
    """Start the claim in the backend under this thread."""
    with tools.backend() as client:
        client.post(
            f"/api/claims/{state['claim_id']}/start",
            json={"thread_id": state["thread_id"]},
        ).raise_for_status()
    return {}


def agent(state: ClaimState, runtime: Runtime[ClaimContext]) -> dict[str, Any]:
    """Call the model with the claim instructions and the conversation so far, and
    record the call's tokens and cost with the run."""
    model = runtime.context.model.bind_tools(tools.TOOLS)
    system = SystemMessage(runtime.context.instructions)
    reply = model.invoke([system, *state["messages"]])
    record_call(state, runtime.context.run_id, reply)
    return {"messages": [reply], "model_calls": state["model_calls"] + 1}


def record_call(state: ClaimState, run_id: str | None, reply: AIMessage) -> None:
    """Record a reply's tokens and OpenRouter's usage.cost, as zero if it has none."""
    usage = reply.usage_metadata or {"input_tokens": 0, "output_tokens": 0}
    cost = reply.response_metadata.get("token_usage", {}).get("cost") or 0
    with tools.backend() as client:
        client.post(
            f"/api/claims/{state['claim_id']}/model-calls",
            json={
                "run_id": run_id,
                "thread_id": state["thread_id"],
                "input_tokens": usage["input_tokens"],
                "output_tokens": usage["output_tokens"],
                "cost": cost,
            },
        ).raise_for_status()


def check(state: ClaimState) -> dict[str, Any]:
    """Read the claim back from the backend: its status, decision and payout."""
    with tools.backend() as client:
        response = client.get(f"/api/claims/{state['claim_id']}")
    claim = response.raise_for_status().json()
    return {
        "status": claim["status"],
        "decision": claim["decision"],
        "payout": claim["payout"],
    }


def sign_off(state: ClaimState) -> dict[str, Any]:
    """Wait for a handler to sign off the payout. Resumed with the handler who did."""
    answer = interrupt({"claim_id": state["claim_id"], "payout": state["payout"]})
    return {"signed_off_by": answer["handler"]}


def pay(state: ClaimState) -> dict[str, Any]:
    """Pay the approved payout through the backend."""
    with tools.backend() as client:
        response = client.post(
            f"/api/claims/{state['claim_id']}/payment",
            json={"amount": state["payout"]},
        )
    return {"status": response.raise_for_status().json()["status"]}


def after_agent(state: ClaimState) -> str:
    """Run the tools the model asked for, within its model calls, or check the claim."""
    last = state["messages"][-1]
    asked_for_tools = isinstance(last, AIMessage) and last.tool_calls
    if asked_for_tools and state["model_calls"] < MAX_MODEL_CALLS:
        return "tools"
    return "check"


def after_check(state: ClaimState) -> str:
    """Wait when the backend says the claim needs a sign-off, and pay an approval
    that the backend has left in progress for its payment."""
    if state["status"] == "waiting_for_sign_off":
        return "sign_off"
    if state["decision"] == "approve" and state["status"] == "in_progress":
        return "pay"
    return END


def build(checkpointer: BaseCheckpointSaver[Any]) -> CompiledStateGraph[Any, Any]:
    """The claim graph, saving its progress with the checkpointer."""
    model_retry = RetryPolicy(
        max_attempts=4, initial_interval=RETRY_DELAY, jitter=False, retry_on=Exception
    )
    backend_retry = RetryPolicy(
        max_attempts=3, initial_interval=RETRY_DELAY, jitter=False
    )
    builder = StateGraph(ClaimState, context_schema=ClaimContext)
    builder.add_node("start", start, retry_policy=backend_retry)
    builder.add_node("agent", agent, retry_policy=model_retry)
    builder.add_node("tools", ToolNode(tools.TOOLS), retry_policy=backend_retry)
    builder.add_node("check", check, retry_policy=backend_retry)
    builder.add_node("sign_off", sign_off)
    builder.add_node("pay", pay, retry_policy=backend_retry)

    builder.add_edge(START, "start")
    builder.add_edge("start", "agent")
    builder.add_conditional_edges("agent", after_agent, ["tools", "check"])
    builder.add_edge("tools", "agent")
    builder.add_conditional_edges("check", after_check, ["sign_off", "pay", END])
    builder.add_edge("sign_off", "pay")
    builder.add_edge("pay", END)
    return builder.compile(checkpointer=checkpointer)


@cache
def pool(url: str) -> Pool:
    """At most 4 connections to Supabase, with the lab's settings, in our schema,
    shared by every claim agent in the process.

    Each connection is checked before it's handed out, so one Supabase has
    closed is replaced rather than failing a claim. A claim agent waits up to 2
    minutes for a free connection rather than fail.
    """
    return Pool(
        url,
        min_size=1,
        max_size=MAX_CONNECTIONS,
        open=True,
        check=Pool.check_connection,
        timeout=POOL_WAIT,
        kwargs={
            "autocommit": True,
            "prepare_threshold": 0,
            "row_factory": dict_row,
            "options": f"-c search_path={SCHEMA}",
        },
    )


@cache
def set_up(url: str) -> None:
    """Set up the checkpointer's tables, once per process."""
    PostgresSaver(pool(url)).setup()


def checkpointer() -> BaseCheckpointSaver[Any]:
    """LangGraph's Postgres checkpointer, a new one for each claim run on the
    process's shared pool, since each holds a lock around its reads and writes."""
    url = os.environ["DATABASE_URL"]
    set_up(url)
    return PostgresSaver(pool(url))
