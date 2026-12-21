"""The UnderCover Agent: works one claim on the claim graph, from the start or from
where it got to."""

import json
import os
import threading
from contextvars import ContextVar
from datetime import UTC, datetime
from typing import Any
from uuid import uuid4

import httpx
from langchain_core.exceptions import ModelRateLimitError, ModelTimeoutError
from langchain_core.language_models import BaseChatModel
from langchain_core.messages import AIMessage, BaseMessage, HumanMessage, ToolMessage
from langchain_core.runnables import RunnableConfig
from langchain_openai import ChatOpenAI
from langfuse import get_client, propagate_attributes
from langfuse.langchain import CallbackHandler
from langgraph.types import Command, StateSnapshot
from pydantic import SecretStr

from agent import graph, tools

OPENROUTER_BASE_URL = "https://openrouter.ai/api/v1"
MODEL_TIMEOUT = 60
NO_REASONING_EFFORT = "default"

# The round of improvement whose evaluation is being worked, for the claims' tags.
round_tag: ContextVar[str | None] = ContextVar("round_tag", default=None)

# The claims this process is working, so no claim is worked twice at once.
working: set[str] = set()
working_lock = threading.Lock()


def version(run_id: str | None) -> dict[str, Any]:
    """The version of the claim agent's configuration that a run uses, as the
    backend serves it to the claim agent, or the current version with no run."""
    path = f"/api/runs/{run_id}/agent" if run_id else "/api/configuration/current/agent"
    with tools.backend() as client:
        return client.get(path).raise_for_status().json()


def model_settings(config: dict[str, Any]) -> tuple[str, str]:
    """The model's name and reasoning effort that a version runs on, for runs to
    record. With MODEL_NAME set, every version runs on that model, with no
    reasoning effort set, which is recorded as default."""
    name = os.getenv("MODEL_NAME")
    if name:
        return name, NO_REASONING_EFFORT
    return config["model"], config["reasoning_effort"]


def model(config: dict[str, Any]) -> ChatOpenAI:
    """Return the model a version runs on, or the model named in MODEL_NAME."""
    name, effort = model_settings(config)
    return ChatOpenAI(
        model=name,
        base_url=OPENROUTER_BASE_URL,
        api_key=SecretStr(os.environ["OPENROUTER_API_KEY"]),
        reasoning_effort=None if effort == NO_REASONING_EFFORT else effort,
        timeout=MODEL_TIMEOUT,
        max_retries=0,
    )


def now() -> datetime:
    return datetime.now(UTC)


def tags(run_id: str | None) -> list[str]:
    """The claim's tags in Langfuse: the id of its dispatch or evaluation, and of
    the round the evaluation belongs to."""
    return [tag for tag in (run_id, round_tag.get()) if tag]


def tracing(claim_id: str, thread_id: str, run_id: str | None) -> RunnableConfig:
    """The config for one claim on one thread, traced in Langfuse if it has keys,
    and tagged with its run."""
    config: RunnableConfig = {"configurable": {"thread_id": thread_id}}
    if os.getenv("LANGFUSE_PUBLIC_KEY"):
        config["callbacks"] = [CallbackHandler()]
        config["run_name"] = claim_id
        config["metadata"] = {"langfuse_tags": tags(run_id)}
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


def record_work_time(
    claim_id: str, thread_id: str, run_id: str | None, started_at: datetime
) -> None:
    """Record a stretch of work on the claim, from started_at until now."""
    with tools.backend() as client:
        client.post(
            f"/api/claims/{claim_id}/work-times",
            json={
                "run_id": run_id,
                "thread_id": thread_id,
                "started_at": started_at.isoformat(),
                "finished_at": now().isoformat(),
            },
        ).raise_for_status()


def stream(
    claim_id: str,
    thread_id: str,
    start: Any,
    run_id: str | None,
    llm: BaseChatModel | None,
) -> str:
    """Stream the claim's graph on its thread, reporting each message as a step,
    and return the agent's last reply. The stretch of work is recorded with its
    run when the stream ends, however it ends, so a wait for a sign-off is never
    counted."""
    claim_graph = graph.build(graph.checkpointer())
    config = version(run_id)
    context = graph.ClaimContext(
        model=llm or model(config), instructions=config["instructions"], run_id=run_id
    )
    reply = ""
    # The session and tags are set on every span, so they hold inside the
    # dispatcher too. Langfuse reads them from metadata only at the root.
    session = propagate_attributes(
        session_id=f"{claim_id}:{thread_id}",
        trace_name=claim_id,
        tags=tags(run_id),
    )
    started_at = now()
    try:
        with tools.backend() as client, session:
            for update in claim_graph.stream(
                start,
                tracing(claim_id, thread_id, run_id),
                context=context,
                stream_mode="updates",
                durability="sync",
            ):
                for output in update.values():
                    if not isinstance(output, dict):
                        continue  # the interrupt while the claim waits for a sign-off
                    for message in output.get("messages", []):
                        report(client, claim_id, thread_id, message)
                        reply = message.text
    finally:
        record_work_time(claim_id, thread_id, run_id, started_at)
    return reply


def run(
    claim_id: str,
    thread_id: str,
    run_id: str | None,
    llm: BaseChatModel | None = None,
) -> str:
    """Run the claim graph on one claim from the start, on a new thread."""
    start = {
        "messages": [HumanMessage(f"Decide claim {claim_id}.")],
        "claim_id": claim_id,
        "thread_id": thread_id,
        "model_calls": 0,
    }
    return stream(claim_id, thread_id, start, run_id, llm)


def carry_on(
    claim_id: str, run_id: str | None, llm: BaseChatModel | None = None
) -> str:
    """Carry a claim on from its last saved step, on its own thread."""
    claim = get_claim(claim_id)
    return resume(claim, saved_state(claim), run_id, llm)


def resume(
    claim: dict[str, Any],
    state: StateSnapshot,
    run_id: str | None,
    llm: BaseChatModel | None,
) -> str:
    """Stream the claim's graph on from its saved state. A claim waiting for its
    sign-off is resumed with the handler who signed it off."""
    start = None
    if state.interrupts:
        start = Command(resume={"handler": claim["signed_off_by"]})
    return stream(claim["claim_id"], claim["thread_id"], start, run_id, llm)


def saved_state(claim: dict[str, Any]) -> StateSnapshot:
    """The claim graph's saved progress on the claim's thread."""
    config: RunnableConfig = {"configurable": {"thread_id": claim["thread_id"]}}
    return graph.build(graph.checkpointer()).get_state(config)


def has_saved_progress(claim: dict[str, Any]) -> bool:
    """Whether the claim's thread has saved progress to carry on from."""
    return bool(saved_state(claim).next)


def get_claim(claim_id: str) -> dict[str, Any]:
    with tools.backend() as client:
        return client.get(f"/api/claims/{claim_id}").raise_for_status().json()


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
    return f"{line}, {payment(claim)}"


def payment(claim: dict[str, Any]) -> str:
    """Where an approval's payment stands."""
    if claim["paid_amount"] is not None:
        return "paid."
    if claim["status"] == "waiting_for_sign_off" and claim["evaluation_id"]:
        return "held for sign-off, which finishes a copy in an evaluation."
    if claim["status"] == "waiting_for_sign_off":
        return "waiting for a handler's sign-off."
    return "not paid yet. The next dispatch carries it on."


def work(claim_id: str, run_id: str | None, llm: BaseChatModel | None = None) -> str:
    """Work one claim in a run, or in none, unless this process is already working
    it. Return one line on how it ended."""
    with working_lock:
        if claim_id in working:
            return f"{claim_id} is already being worked, so it's left to that."
        working.add(claim_id)
    try:
        return work_claim(claim_id, run_id, llm)
    finally:
        working.discard(claim_id)


def work_claim(claim_id: str, run_id: str | None, llm: BaseChatModel | None) -> str:
    """Carry a claim on if it has saved progress, or start it on a new thread.
    Release it if it fails before it's decided, unless the model was rate limited
    or timed out: then the error goes to the dispatcher, which carries it on.
    Clear the saved progress of an evaluation's copy held for sign-off."""
    claim = get_claim(claim_id)
    state = saved_state(claim) if claim["status"] == "in_progress" else None
    thread_id = claim["thread_id"] if state and state.next else str(uuid4())
    problem = "The claim agent finished without deciding the claim."
    try:
        if state and state.next:
            resume(claim, state, run_id, llm)
        else:
            run(claim_id, thread_id, run_id, llm)
    except (ModelRateLimitError, ModelTimeoutError):
        raise
    except Exception as error:  # one bad claim must never stop the run
        problem = f"{type(error).__name__}: {error}"
    claim = get_claim(claim_id)
    if claim["status"] == "in_progress" and claim["decision"] is None:
        with tools.backend() as client:
            claim = (
                client.post(
                    f"/api/claims/{claim_id}/release",
                    json={"thread_id": thread_id, "problem": problem},
                )
                .raise_for_status()
                .json()
            )
    if claim["evaluation_id"] and claim["status"] == "waiting_for_sign_off":
        # Nobody can sign off a copy, so its held approval finishes it.
        graph.checkpointer().delete_thread(claim["thread_id"])
    return outcome(claim, problem.rstrip(".") + ".")
