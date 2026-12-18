"""The queue agent: works the waiting claims, handing each to a fresh claim agent."""

from dataclasses import dataclass, field
from typing import Any, Literal, TypedDict
from uuid import uuid4

from langchain.agents import AgentState, create_agent
from langchain.agents.middleware import (
    AgentMiddleware,
    ModelCallLimitMiddleware,
    ModelRetryMiddleware,
    hook_config,
)
from langchain.tools import ToolRuntime
from langchain_core.language_models import BaseChatModel
from langchain_core.messages import AIMessage, BaseMessage, HumanMessage, ToolMessage
from langchain_core.tools import tool
from langgraph.runtime import Runtime

from agent import graph, main, tools

STOPPED = "The run working this claim stopped before the claim was decided."
STOPPED_RUN = (
    "This run stopped before it finished. The next run carried on with its claims."
)


@dataclass
class QueueRun:
    """What the queue agent's tools and middleware share about the run."""

    run_id: str
    max_claims: int
    worked: set[str] = field(default_factory=set)


class Todo(TypedDict):
    text: str
    status: Literal["to_do", "in_progress", "done", "left_for_handler"]


def waiting() -> list[dict[str, Any]]:
    """The waiting claims, in queue order."""
    with tools.backend() as client:
        claims = client.get("/api/claims").raise_for_status().json()
    return [claim for claim in claims if claim["status"] == "waiting"]


@tool
def list_waiting_claims() -> str:
    """List the waiting claims in queue order, oldest first."""
    return "\n".join(
        f"{claim['claim_id']} | {claim['claim_type']} | submitted"
        f" {claim['submitted_on']} | claimed {main.money(claim['amount_claimed'])}"
        f" | {claim['summary']}"
        for claim in waiting()
    ) or ("No claims are waiting.")


@tool
def write_todos(todos: list[Todo], runtime: ToolRuntime[QueueRun]) -> str:
    """Write your to-do list for this run, replacing the whole list."""
    with tools.backend() as client:
        response = client.put(
            f"/api/runs/{runtime.context.run_id}/todos", json={"todos": todos}
        )
    return response.text if response.is_error else "Saved your to-do list."


@tool
def work_claim(claim_id: str, runtime: ToolRuntime[QueueRun]) -> str:
    """Hand a waiting claim to a fresh claim agent, and get one line on how it ended."""
    run = runtime.context
    with tools.backend() as client:
        response = client.get(f"/api/claims/{claim_id}")
    if response.is_error:
        return response.text
    status = response.json()["status"]
    if status != "waiting":
        return f"{claim_id} isn't waiting (it's {status}), so there's nothing to work."
    if claim_id not in run.worked and len(run.worked) >= run.max_claims:
        return (
            f"This run is capped at {run.max_claims} claims and has worked"
            f" {len(run.worked)}, so {claim_id} stays waiting."
        )
    run.worked.add(claim_id)
    return main.work(claim_id, run.run_id)


def missed_claims(run: QueueRun) -> list[str]:
    """Waiting claims the run should still work: retries, then any within its cap."""
    ids = [claim["claim_id"] for claim in waiting()]
    retries = [claim_id for claim_id in ids if claim_id in run.worked]
    room = max(run.max_claims - len(run.worked), 0)
    return retries + [claim_id for claim_id in ids if claim_id not in run.worked][:room]


class CheckForMissedClaims(AgentMiddleware[AgentState[Any], QueueRun, Any]):
    """When the queue agent is about to finish, send it back to any claim it missed."""

    @hook_config(can_jump_to=["model"])
    def after_model(
        self, state: AgentState[Any], runtime: Runtime[QueueRun]
    ) -> dict[str, Any] | None:
        last = state["messages"][-1]
        if not isinstance(last, AIMessage) or last.tool_calls:
            return None
        missed = missed_claims(runtime.context)
        if not missed:
            return None
        reminder = (
            f"Check for missed claims: {', '.join(missed)} still waiting within this"
            f" run's cap of {runtime.context.max_claims}. Work them, then finish."
        )
        return {"messages": [HumanMessage(reminder)], "jump_to": "model"}


def close_stopped_run() -> None:
    """Close the last run as stopped if it never finished."""
    with tools.backend() as client:
        latest = client.get("/api/runs/latest").raise_for_status().json()
    if latest and latest["status"] == "running":
        finish(latest["run_id"], "stopped", STOPPED_RUN)


def carry_on_stopped_claims(run_id: str) -> list[str]:
    """Carry on with each claim in progress that has saved progress, and return
    their lines. Release any claim in progress without it."""
    with tools.backend() as client:
        claims = client.get("/api/claims").raise_for_status().json()
    lines = []
    for summary in claims:
        if summary["status"] != "in_progress":
            continue
        claim = main.get_claim(summary["claim_id"])
        if main.has_saved_progress(claim):
            lines.append(main.work(claim["claim_id"], run_id))
            print(lines[-1], flush=True)
            continue
        with tools.backend() as client:
            client.post(
                f"/api/claims/{claim['claim_id']}/release",
                json={"thread_id": run_id, "problem": STOPPED},
            ).raise_for_status()
    return lines


def retry_model() -> ModelRetryMiddleware:
    """Try a failed model call again up to 3 times, then raise the error."""
    return ModelRetryMiddleware(
        max_retries=3, initial_delay=graph.RETRY_DELAY, on_failure="error"
    )


def task(max_claims: int, carried_on: list[str]) -> str:
    """The queue agent's task, naming any claims the run carried on with."""
    text = f"Work the waiting claims. This run is capped at {max_claims} claims."
    if not carried_on:
        return text
    lines = "\n".join(carried_on)
    return (
        f"{text}\n\nBefore you started, this run carried on with claims that an"
        f" earlier run left unfinished. Mention them in your summary:\n{lines}"
    )


def show(message: BaseMessage) -> None:
    """Print each claim's line and each reminder as the run goes."""
    if isinstance(message, HumanMessage) or (
        isinstance(message, ToolMessage) and message.name == "work_claim"
    ):
        print(message.text, flush=True)


def finish(run_id: str, status: str, summary: str) -> None:
    with tools.backend() as client:
        client.post(
            f"/api/runs/{run_id}/finish", json={"status": status, "summary": summary}
        ).raise_for_status()


def run_queue(max_claims: int, llm: BaseChatModel | None = None) -> str:
    """Work up to max_claims waiting claims in one run, and return its summary."""
    run = QueueRun(run_id=str(uuid4()), max_claims=max_claims)
    close_stopped_run()
    with tools.backend() as client:
        parts = client.get("/api/instructions").raise_for_status().json()
        client.post(
            "/api/runs", json={"run_id": run.run_id, "max_claims": max_claims}
        ).raise_for_status()
    carried_on = carry_on_stopped_claims(run.run_id)
    middleware: list[AgentMiddleware[Any, Any, Any]] = [
        retry_model(),
        ModelCallLimitMiddleware(run_limit=5 * max_claims + 10, exit_behavior="end"),
        CheckForMissedClaims(),
    ]
    agent = create_agent(
        llm or main.model(),
        tools=[list_waiting_claims, write_todos, work_claim],
        system_prompt=next(part["text"] for part in parts if part["name"] == "queue"),
        middleware=middleware,
        context_schema=QueueRun,
    )
    summary = ""
    try:
        for update in agent.stream(
            {"messages": [{"role": "user", "content": task(max_claims, carried_on)}]},
            context=run,
            stream_mode="updates",
        ):
            for node in update.values():
                for message in (node or {}).get("messages", []):
                    show(message)
                    summary = message.text
    except Exception as error:  # the run is recorded as stopped, then the error raised
        finish(
            run.run_id, "stopped", f"The run stopped: {type(error).__name__}: {error}"
        )
        raise
    summary = summary or "The run finished without a summary."
    finish(run.run_id, "finished", summary)
    return summary
