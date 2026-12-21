"""The improver, as in labs/week2day5.ipynb: a second agent that improves the
claim agent's configuration by following its recipe. A handler approves or
rejects each of its proposals on the Improvement page, and the backend keeps or
rolls back each version it tries by our rule."""

import contextvars
import json
import os
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from typing import Any, cast
from uuid import uuid4

from langchain.agents import AgentState, create_agent
from langchain.agents.middleware import (
    AgentMiddleware,
    HumanInTheLoopMiddleware,
    ModelCallLimitMiddleware,
    ModelRequest,
    ModelResponse,
)
from langchain.tools import ToolRuntime, tool
from langchain_core.language_models import BaseChatModel
from langchain_core.messages import AIMessage, HumanMessage
from langchain_core.runnables import RunnableConfig
from langchain_openai import ChatOpenAI
from langfuse import propagate_attributes
from langfuse.langchain import CallbackHandler
from langgraph.graph.state import CompiledStateGraph
from langgraph.runtime import Runtime
from langgraph.types import Command
from pydantic import SecretStr

from agent import dispatcher, graph, main
from agent import improver_api as api

MODEL = "openai/gpt-6-luna"
REASONING_EFFORT = "medium"
MODEL_TIMEOUT = 300
MAX_MODEL_CALLS = 30
RUNS = 3
TASK = "Please carry out one round of your recipe."
GOALS = """You improve the configuration of UnderCover's claim agent, an AI agent that \
decides travel insurance claims. The configuration is the claim agent's \
instructions, its model and its reasoning effort.

The claim agent works from its instructions, which end with the contents of the \
policy wording and the claims manual; the claim, the customer's policy and the \
customer's earlier claims; and its tools, which search the wording and the manual, \
read a section in full and work out a payout.

Your goal is a version that our rule keeps: one that meets the business objectives \
on the held-out claims, improves at least one measure by more than its noise and \
makes none worse by more than its tolerance. You see the held-out set's scores but \
never its claims, so a change has to help on claims you haven't seen. A change \
states rules that hold for every claim, and never names a claim, a customer or a \
policy.

A handler approves or rejects each of your proposals. A rejection comes with the \
handler's reason, which tells you what to change before you propose again. The \
objectives, the noise and tolerance, the spending limit, the models allowed, the \
approval limit, the evaluation sets and the judge are ours, and no proposal changes \
them.

Follow your recipe, one step at a time.

# Your recipe

"""


class RoundStoppedError(Exception):
    """A handler, or a restart, stopped the round while the improver worked."""


@dataclass
class RoundContext:
    round_id: str


@tool
def read_results(runtime: ToolRuntime[RoundContext]) -> str:
    """Read the current version of the claim agent's configuration, its scores,
    its mistakes and weakest explanations on the evaluation set, the earlier
    rounds, the objectives, what's left of the round's spending limit and the
    models allowed."""
    return json.dumps(api.view(runtime.context.round_id), indent=2)


@tool(parse_docstring=True)
def propose_change(
    instructions: str,
    model: str,
    reasoning_effort: str,
    reason: str,
    runtime: ToolRuntime[RoundContext],
) -> str:
    """Propose a new version of the claim agent's configuration. A handler
    reviews it before it's saved.

    Args:
        instructions: The claim agent's complete instructions
        model: One of the models allowed
        reasoning_effort: A reasoning effort allowed for that model
        reason: Why this change should improve the scores
    """
    round_ = api.get_round(runtime.context.round_id)
    return (
        f"Approved and saved as version {round_['version_tried']}. Version"
        f" {round_['current_version']} stays the current version unless our rule"
        " keeps the new one. Run the evaluation next."
    )


@tool
def run_evaluation(runtime: ToolRuntime[RoundContext]) -> str:
    """Run the version being tried once on the evaluation set and twice on the
    held-out set, then keep it or roll it back by our rule."""
    round_id = runtime.context.round_id
    round_ = api.get_round(round_id)
    if round_["version_tried"] is None or round_["kept"] is not None:
        return "There's no new version to evaluate. Propose a change first."
    approval = api.request_evaluations(round_id)
    if not approval["approved"]:
        return (
            f"{approval['message']}, so version {round_['version_tried']} is rolled"
            f" back and version {round_['current_version']} stays the current version."
        )
    run_evaluations(round_id, approval["evaluations"], "evaluations")
    verdict = api.verdict(round_id)
    scores = {
        name: verdict[name]
        for name in ("held_out_before", "held_out_after", "evaluation_after")
    }
    return (
        f"{'Kept' if verdict['kept'] else 'Rolled back'} version {verdict['version']}:"
        f" {verdict['why']}. Version {verdict['current_version']} is now the current"
        f" version.\n{json.dumps(scores, indent=2)}"
    )


@tool(parse_docstring=True)
def propose_recipe(recipe: str, reason: str, runtime: ToolRuntime[RoundContext]) -> str:
    """Propose a new version of your recipe for improving the claim agent. A
    handler reviews it before it's saved.

    Args:
        recipe: The complete new recipe
        reason: What this round showed, and why the new recipe should lead to
            better changes
    """
    return f"Approved and saved as recipe version {api.newest_recipe()}."


TOOLS = [read_results, propose_change, run_evaluation, propose_recipe]


class RoundCalls(AgentMiddleware[AgentState[Any], RoundContext]):
    """Turn off parallel tool calls, so a reply never holds two proposals, and
    record each model call's tokens and cost with the round. Stop once the round
    has stopped."""

    def wrap_model_call(
        self,
        request: ModelRequest[RoundContext],
        handler: Callable[[ModelRequest[RoundContext]], ModelResponse],
    ) -> ModelResponse:
        settings = request.model_settings | {"parallel_tool_calls": False}
        return handler(request.override(model_settings=settings))

    def after_model(
        self, state: AgentState[Any], runtime: Runtime[RoundContext]
    ) -> dict[str, Any] | None:
        reply = cast(AIMessage, state["messages"][-1])
        usage = reply.usage_metadata or {"input_tokens": 0, "output_tokens": 0}
        cost = reply.response_metadata.get("token_usage", {}).get("cost") or 0
        round_id = runtime.context.round_id
        recorded = api.record_call(
            round_id, usage["input_tokens"], usage["output_tokens"], cost
        )
        if recorded["status"] != "running":
            raise RoundStoppedError(round_id)
        return None


def model() -> BaseChatModel:
    """GPT-6 Luna at medium reasoning effort, or the model named in MODEL_NAME."""
    name, effort = main.model_settings(
        {"model": MODEL, "reasoning_effort": REASONING_EFFORT}
    )
    return ChatOpenAI(
        model=name,
        base_url=main.OPENROUTER_BASE_URL,
        api_key=SecretStr(os.environ["OPENROUTER_API_KEY"]),
        reasoning_effort=None if effort == main.NO_REASONING_EFFORT else effort,
        timeout=MODEL_TIMEOUT,
        max_retries=2,
    )


def build(recipe: str) -> CompiledStateGraph[Any, Any]:
    """The improver following a recipe, with its model calls capped for the round
    and a pause for a handler before either proposal is saved."""
    approval = HumanInTheLoopMiddleware(
        interrupt_on={
            "propose_change": {"allowed_decisions": ["approve", "reject"]},
            "propose_recipe": {"allowed_decisions": ["approve", "reject"]},
        }
    )
    # After a model call, the middleware run last to first, so RoundCalls records
    # the call before the pause for a handler.
    middleware: list[AgentMiddleware[Any, Any, Any]] = [
        approval,
        ModelCallLimitMiddleware(thread_limit=MAX_MODEL_CALLS),
        RoundCalls(),
    ]
    return create_agent(
        model=model(),
        tools=TOOLS,
        system_prompt=GOALS + recipe,
        middleware=middleware,
        context_schema=RoundContext,
        checkpointer=graph.checkpointer(),
        name="improver",
    )


def tracing(round_: dict[str, Any]) -> RunnableConfig:
    """The improver's config on its round's thread, traced in Langfuse if it has
    keys, in one session for the round."""
    config: RunnableConfig = {"configurable": {"thread_id": round_["thread_id"]}}
    if os.getenv("LANGFUSE_PUBLIC_KEY"):
        config["callbacks"] = [CallbackHandler()]
        config["run_name"] = f"Improver round {round_['number']}"
        config["metadata"] = {"langfuse_session_id": round_["round_id"]}
    return config


def evaluate(round_id: str, run_id: str, evaluation: dict[str, Any]) -> None:
    main.round_tag.set(round_id)
    dispatcher.evaluate_for_round(
        run_id,
        evaluation["max_concurrency"],
        evaluation["claim_set"],
        evaluation["version"],
        round_id,
    )


def run_evaluations(
    round_id: str, evaluations: list[dict[str, Any]], stage: str
) -> None:
    """Run a round's evaluations one after another, as runs 1, 2 or 3 of 3. Each
    runs in a fresh context, so its claims' traces stand apart from the improver's
    and are tagged with the round."""
    for position, evaluation in enumerate(evaluations, RUNS - len(evaluations) + 1):
        api.record_stage(round_id, stage, position)
        run_id = f"evaluation-{uuid4().hex[:8]}"
        contextvars.Context().run(evaluate, round_id, run_id, evaluation)


def first_evaluations(round_id: str) -> bool:
    """Run the current version's missing evaluations, and return whether it now
    has its scores. If it doesn't, the round finishes, saying why."""
    approval = api.request_evaluations(round_id)
    if not approval["approved"]:
        api.finish_round(round_id, "finished", approval["message"])
        return False
    run_evaluations(round_id, approval["evaluations"], "first_evaluations")
    runs = api.get_round(round_id)["evaluations"]
    if any(run["status"] != "finished" for run in runs):
        api.finish_round(
            round_id,
            "finished",
            "the current version's first evaluations were stopped, so it has no"
            " scores to improve on",
        )
        return False
    return True


def allowed(change: dict[str, Any]) -> bool:
    return any(
        model["model"] == change["model"]
        and change["reasoning_effort"] in model["reasoning_efforts"]
        for model in api.models_allowed()
    )


def refusal(round_id: str, request: dict[str, Any]) -> str | None:
    """Record a proposal for a handler, or say why it can't reach one: a change
    outside the models allowed, or a second change in a round."""
    round_ = api.get_round(round_id)
    if round_["status"] != "running":
        raise RoundStoppedError(round_id)
    args = request["args"]
    if request["name"] == "propose_recipe":
        api.record_proposal(round_id, {"kind": "recipe", **args})
        return None
    if not allowed(args):
        names = [
            f"{model['model']} at {', '.join(model['reasoning_efforts'])}"
            for model in api.models_allowed()
        ]
        return (
            f"{args['model']} at {args['reasoning_effort']} isn't one of the models"
            f" allowed, so no handler saw this proposal. The models allowed are"
            f" {'; '.join(names)}."
        )
    if round_["version_tried"]:
        return (
            f"This round has already tried version {round_['version_tried']}, and a"
            " round tries one change. Carry on with your recipe."
        )
    api.record_proposal(round_id, {"kind": "change", **args})
    return None


def improve(round_: dict[str, Any], start: Any) -> None:
    """Run the improver until a proposal waits for a handler, or it finishes. A
    proposal no handler should see goes straight back to it as a rejection."""
    round_id = round_["round_id"]
    improver = build(api.recipe(round_["recipe_version"]))
    config = tracing(round_)
    context = RoundContext(round_id)
    with propagate_attributes(
        session_id=round_id, trace_name=f"Improver round {round_['number']}"
    ):
        result = improver.invoke(start, config, context=context, durability="sync")
        while "__interrupt__" in result:
            request = result["__interrupt__"][0].value["action_requests"][0]
            message = refusal(round_id, request)
            if message is None:
                return
            answer = {"decisions": [{"type": "reject", "message": message}]}
            result = improver.invoke(
                Command(resume=answer), config, context=context, durability="sync"
            )
    api.finish_round(round_id, "finished", "the improver finished before a verdict")


@contextmanager
def ending(round_id: str) -> Iterator[None]:
    """End the round as stopped if its work fails, unless it was stopped already."""
    try:
        yield
    except (
        Exception
    ) as error:  # a round must never stay running with nothing working it
        if api.get_round(round_id)["status"] not in {"running", "waiting"}:
            print(f"{round_id} was stopped.", flush=True)
            return
        print(f"{round_id} stopped: {type(error).__name__}: {error}", flush=True)
        api.finish_round(round_id, "stopped", f"{type(error).__name__}: {error}")
    finally:
        main.flush_traces()


def begin(created: dict[str, Any]) -> None:
    """A round's first stretch of work: the current version's missing evaluations,
    then the improver, until it waits for a handler or finishes."""
    round_id = created["round_id"]
    with ending(round_id):
        if created["missing"] and not first_evaluations(round_id):
            return
        api.record_stage(round_id, "improver", 0)
        improve(created, {"messages": [HumanMessage(TASK)]})


def resume(round_id: str, decision: str, reason: str) -> None:
    """A stretch of work after a handler's decision, which the improver receives as
    it carries on from its saved checkpoint."""
    with ending(round_id):
        answer = (
            {"type": "approve"}
            if decision == "approve"
            else {"type": "reject", "message": reason}
        )
        improve(api.get_round(round_id), Command(resume={"decisions": [answer]}))
