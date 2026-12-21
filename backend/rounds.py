"""Rounds of improvement: the operations the dashboard and the agent's service use.

A handler starts, stops, approves and rejects through the dashboard, and the
backend passes each on to the agent's service, which runs the improver. The
service records each stage, proposal and decision here, asks here for the
round's evaluations and for the verdict, and the backend applies our rule.
"""

from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import Connection, insert, select, update

from backend import agent_service, auth, db, improvement, settings, versions
from backend.reports import evaluation_report, found, now

Database = Annotated[Connection, Depends(db.database, scope="function")]
OPEN = ("running", "waiting")
WAITING_STAGE = {"change": "change_waiting", "recipe": "recipe_waiting"}

router = APIRouter()


class NewRound(BaseModel):
    round_id: str = Field(min_length=1)
    thread_id: str = Field(min_length=1)
    handler_id: str = Field(min_length=1)


class Stage(BaseModel):
    stage: Literal["first_evaluations", "improver", "evaluations"]
    progress: int = Field(ge=0, le=3)


class ChangeProposal(BaseModel):
    kind: Literal["change"]
    instructions: str = Field(min_length=1)
    model: str = Field(min_length=1)
    reasoning_effort: str = Field(min_length=1)
    reason: str = Field(min_length=1)


class RecipeProposal(BaseModel):
    kind: Literal["recipe"]
    recipe: str = Field(min_length=1)
    reason: str = Field(min_length=1)


Proposal = Annotated[ChangeProposal | RecipeProposal, Field(discriminator="kind")]


class RoundDecision(BaseModel):
    decision: Literal["approve", "reject"]
    reason: str
    handler_id: str = Field(min_length=1)


class Rejection(BaseModel):
    reason: str = Field(min_length=1)


class RoundEnd(BaseModel):
    status: Literal["finished", "stopped"]
    why: str = Field(min_length=1)


class ImproverCall(BaseModel):
    input_tokens: int = Field(ge=0)
    output_tokens: int = Field(ge=0)
    cost: float = Field(ge=0)


def refuse(message: str) -> HTTPException:
    return HTTPException(409, message)


def find_round(connection: Connection, round_id: str) -> dict[str, Any]:
    row = connection.execute(select(db.rounds).where(db.rounds.c.round_id == round_id))
    return dict(found(row.mappings().first(), f"Round {round_id}"))


def open_round(connection: Connection, round_id: str) -> dict[str, Any]:
    """A round that hasn't ended. A round can't record anything once it has."""
    round_ = find_round(connection, round_id)
    if round_["status"] not in OPEN:
        raise refuse(f"{round_id} has {round_['status']}, so it can't record anything")
    return round_


def any_open(connection: Connection) -> dict[str, Any] | None:
    row = connection.execute(
        select(db.rounds).where(db.rounds.c.status.in_(OPEN))
    ).mappings()
    first = row.first()
    return None if first is None else dict(first)


def update_round(connection: Connection, round_id: str, **values: Any) -> None:
    connection.execute(
        update(db.rounds).where(db.rounds.c.round_id == round_id).values(**values)
    )


def decide(
    connection: Connection, round_: dict[str, Any], kept: bool, why: str
) -> None:
    """Record the verdict on the version a round tried."""
    connection.execute(
        update(db.config_versions)
        .where(db.config_versions.c.number == round_["version_tried"])
        .values(kept=kept)
    )
    update_round(connection, round_["round_id"], kept=kept, why=why)


def end(connection: Connection, round_: dict[str, Any], status: str, why: str) -> None:
    """End a round, saying why if it has no verdict. A version it tried without a
    verdict is rolled back, so the current version stays as it was."""
    if round_["version_tried"] and round_["kept"] is None:
        decide(connection, round_, kept=False, why=why)
    elif round_["why"] is None:
        update_round(connection, round_["round_id"], why=why)
    update_round(
        connection,
        round_["round_id"],
        status=status,
        stage=status,
        progress=None,
        proposal=None,
        finished_at=now(),
    )


def stop_running_rounds(connection: Connection) -> list[str]:
    """Stop every round in the middle of a stretch of work, since the service that
    worked it has gone. A round waiting for a handler is left as it is."""
    rows = connection.execute(
        select(db.rounds).where(db.rounds.c.status == "running")
    ).mappings()
    stopped = [dict(row) for row in rows]
    for round_ in stopped:
        end(connection, round_, "stopped", "the agent's service stopped partway")
    return [round_["round_id"] for round_ in stopped]


def refuses_claims(connection: Connection, round_id: str) -> str | None:
    """Why a round's evaluations can start no new claim, if they can't: the round
    has stopped, or it has spent its limit."""
    round_ = find_round(connection, round_id)
    if round_["status"] == "stopped":
        return f"{round_id} has stopped, so no new claim starts in its evaluations"
    if improvement.left(connection, round_) <= 0:
        limit = round_["settings"]["round_spending_limit"]
        return (
            f"{round_id} has spent its limit of ${limit:,.2f}, so no new claim "
            "starts in its evaluations"
        )
    return None


def report(connection: Connection, round_: dict[str, Any]) -> dict[str, Any]:
    """A round as the dashboard shows it: the version it tried with the
    improver's reason, who approved or rejected what and when, the proposal
    waiting and what it has spent."""
    names = versions.handler_names(connection)
    tried = round_["version_tried"]
    version = tried and versions.find(connection, db.config_versions, tried)
    decisions = connection.execute(
        select(db.round_decisions)
        .where(db.round_decisions.c.round_id == round_["round_id"])
        .order_by(db.round_decisions.c.decision_id)
    ).mappings()
    return round_ | {
        "started_by": names.get(round_["started_by"], round_["started_by"]),
        "tried": version
        and {
            "model": version["model"],
            "reasoning_effort": version["reasoning_effort"],
            "reason": version["reason"],
        },
        "proposal": proposal_view(connection, round_),
        "decisions": [
            dict(decision) | {"handler": names.get(decision["handler_id"])}
            for decision in decisions
        ],
        "spent": improvement.spent(connection, round_["round_id"]),
        "spending_limit": round_["settings"]["round_spending_limit"],
    }


def proposal_view(
    connection: Connection, round_: dict[str, Any]
) -> dict[str, Any] | None:
    """The proposal waiting for a handler, with what it changes."""
    proposal = round_["proposal"]
    if proposal is None:
        return None
    if proposal["kind"] == "change":
        current = versions.find(
            connection, db.config_versions, versions.current_number(connection)
        )
        return proposal | {
            "before": {
                "number": current["number"],
                "model": current["model"],
                "reasoning_effort": current["reasoning_effort"],
            },
            "allowed": settings.allows(proposal["model"], proposal["reasoning_effort"]),
            "diff": versions.diff(current["instructions"], proposal["instructions"]),
        }
    recipe = versions.find(connection, db.recipe_versions, round_["recipe_version"])
    return proposal | {
        "before": {"number": recipe["number"]},
        "diff": versions.diff(recipe["recipe"], proposal["recipe"]),
    }


@router.get("/api/rounds", operation_id="list_rounds")
def list_rounds(connection: Database) -> list[dict[str, Any]]:
    """List the rounds of improvement, newest first, with their decisions and cost."""
    rows = connection.execute(
        select(db.rounds).order_by(db.rounds.c.number.desc())
    ).mappings()
    return [report(connection, dict(row)) for row in rows]


@router.get("/api/rounds/{round_id}", operation_id="get_round")
def get_round(round_id: str, connection: Database) -> dict[str, Any]:
    """Get a round as it's listed, with its evaluations and their measures."""
    round_ = find_round(connection, round_id)
    runs = connection.execute(
        select(db.runs).where(db.runs.c.round_id == round_id).order_by(db.runs.c.number)
    ).mappings()
    return report(connection, round_) | {
        "evaluations": [
            {key: value for key, value in report.items() if key != "claims"}
            | {"claim_count": len(report["claims"])}
            for report in (evaluation_report(connection, dict(run)) for run in runs)
        ],
    }


@router.post("/api/rounds/start", operation_id="start_round", status_code=202)
def start_round(
    handler: Annotated[dict[str, Any], Depends(auth.senior("start a round"))],
    connection: Database,
) -> dict[str, Any]:
    """Ask the agent's service to start a round of improvement, if none is open."""
    if open_ := any_open(connection):
        raise refuse(
            f"Round {open_['number']} is still open. Another round can start when it"
            " finishes or is stopped."
        )
    return agent_service.start(
        "round", "/rounds", {"handler_id": handler["handler_id"]}
    )


@router.post("/api/rounds/{round_id}/stop", operation_id="stop_round")
def stop_round(
    round_id: str,
    _: Annotated[dict[str, Any], Depends(auth.senior("stop a round"))],
    connection: Database,
) -> dict[str, Any]:
    """Stop a round: mark it stopped, then tell the agent's service."""
    round_ = open_round(connection, round_id)
    end(connection, round_, "stopped", "the round was stopped before its verdict")
    connection.commit()
    agent_service.stop_round(round_id)
    return find_round(connection, round_id)


def waiting(connection: Connection, round_id: str) -> dict[str, Any]:
    round_ = open_round(connection, round_id)
    if round_["proposal"] is None:
        raise refuse(f"{round_id} has no proposal waiting for a handler")
    return round_


@router.post("/api/rounds/{round_id}/approve", operation_id="approve_proposal")
def approve_proposal(
    round_id: str,
    handler: Annotated[dict[str, Any], Depends(auth.senior("approve a proposal"))],
    connection: Database,
) -> dict[str, Any]:
    """Approve the proposal waiting, through the agent's service, which resumes."""
    waiting(connection, round_id)
    return agent_service.send(
        f"/rounds/{round_id}/decision",
        {"decision": "approve", "reason": "", "handler_id": handler["handler_id"]},
        "the approval can't be recorded",
    )


@router.post("/api/rounds/{round_id}/reject", operation_id="reject_proposal")
def reject_proposal(
    round_id: str,
    rejection: Rejection,
    handler: Annotated[dict[str, Any], Depends(auth.senior("reject a proposal"))],
    connection: Database,
) -> dict[str, Any]:
    """Reject the proposal waiting with a reason, which the improver receives."""
    waiting(connection, round_id)
    return agent_service.send(
        f"/rounds/{round_id}/decision",
        {
            "decision": "reject",
            "reason": rejection.reason,
            "handler_id": handler["handler_id"],
        },
        "the rejection can't be recorded",
    )


@router.post("/api/rounds", operation_id="create_round")
def create_round(new: NewRound, connection: Database) -> dict[str, Any]:
    """Record a round with a copy of the settings, and what it needs first."""
    if open_ := any_open(connection):
        raise refuse(f"Round {open_['number']} is still open")
    current = versions.current_number(connection)
    recipe = (
        connection.execute(
            select(db.recipe_versions).order_by(db.recipe_versions.c.number.desc())
        )
        .mappings()
        .first()
    )
    recipe = found(recipe, "A recipe")
    missing = improvement.missing_runs(connection, current)
    connection.execute(
        insert(db.rounds).values(
            round_id=new.round_id,
            thread_id=new.thread_id,
            status="running",
            stage="first_evaluations" if missing else "improver",
            progress=0 if missing else None,
            recipe_version=recipe["number"],
            settings=settings.current(connection).model_dump(),
            started_by=new.handler_id,
            current_version=current,
            started_at=now(),
        )
    )
    return find_round(connection, new.round_id) | {
        "missing": missing,
        "recipe": recipe["recipe"],
    }


@router.post("/api/rounds/{round_id}/stage", operation_id="record_round_stage")
def record_round_stage(
    round_id: str, stage: Stage, connection: Database
) -> dict[str, Any]:
    """Record where a round has got to, such as its evaluations, 2 of 3."""
    open_round(connection, round_id)
    update_round(
        connection,
        round_id,
        status="running",
        stage=stage.stage,
        progress=stage.progress or None,
    )
    return find_round(connection, round_id)


@router.post("/api/rounds/{round_id}/proposal", operation_id="record_proposal")
def record_proposal(
    round_id: str, proposal: Proposal, connection: Database
) -> dict[str, Any]:
    """Record the improver's proposal, which waits for a handler."""
    round_ = open_round(connection, round_id)
    if round_["proposal"] is not None:
        raise refuse(f"{round_id} already has a proposal waiting")
    update_round(
        connection,
        round_id,
        status="waiting",
        stage=WAITING_STAGE[proposal.kind],
        progress=None,
        proposal=proposal.model_dump(),
    )
    return find_round(connection, round_id)


def create_version(
    connection: Connection, round_: dict[str, Any], handler_id: str
) -> None:
    """Save an approved change as a new version, which is tried and isn't current
    until our rule keeps it."""
    proposal = round_["proposal"]
    if not settings.allows(proposal["model"], proposal["reasoning_effort"]):
        raise refuse(
            f"{proposal['model']} at {proposal['reasoning_effort']} isn't one of the"
            " models allowed"
        )
    number = versions.next_number(connection, db.config_versions)
    connection.execute(
        insert(db.config_versions).values(
            number=number,
            instructions=proposal["instructions"],
            model=proposal["model"],
            reasoning_effort=proposal["reasoning_effort"],
            reason=proposal["reason"],
            proposed_by="the improver",
            approved_by=handler_id,
            created_at=now(),
            round_id=round_["round_id"],
            kept=None,
            based_on=versions.current_number(connection),
        )
    )
    update_round(connection, round_["round_id"], version_tried=number)


def create_recipe(
    connection: Connection, round_: dict[str, Any], handler_id: str
) -> None:
    """Save an approved recipe as the newest, which the next round follows."""
    proposal = round_["proposal"]
    connection.execute(
        insert(db.recipe_versions).values(
            number=versions.next_number(connection, db.recipe_versions),
            recipe=proposal["recipe"],
            reason=proposal["reason"],
            proposed_by="the improver",
            approved_by=handler_id,
            created_at=now(),
            round_id=round_["round_id"],
        )
    )


@router.post("/api/rounds/{round_id}/decision", operation_id="record_round_decision")
def record_round_decision(
    round_id: str, decision: RoundDecision, connection: Database
) -> dict[str, Any]:
    """Record a handler's approval or rejection. An approved change becomes a new
    version to try, and an approved recipe the newest recipe."""
    round_ = waiting(connection, round_id)
    kind = round_["proposal"]["kind"]
    if decision.decision == "approve":
        (create_version if kind == "change" else create_recipe)(
            connection, round_, decision.handler_id
        )
    connection.execute(
        insert(db.round_decisions).values(
            round_id=round_id,
            kind=kind,
            decision=decision.decision,
            reason=decision.reason,
            handler_id=decision.handler_id,
            decided_at=now(),
        )
    )
    update_round(
        connection, round_id, status="running", stage="improver", proposal=None
    )
    return find_round(connection, round_id)


@router.post(
    "/api/rounds/{round_id}/improver-calls", operation_id="record_improver_call"
)
def record_improver_call(
    round_id: str, call: ImproverCall, connection: Database
) -> dict[str, Any]:
    """Record one of the improver's model calls, and return the round's status."""
    # A call that was under way when the round stopped still cost money.
    round_ = find_round(connection, round_id)
    connection.execute(
        insert(db.improver_calls).values(
            round_id=round_id, **call.model_dump(), called_at=now()
        )
    )
    return {
        "status": round_["status"],
        "spent": improvement.spent(connection, round_id),
    }


@router.get("/api/rounds/{round_id}/view", operation_id="get_improver_view")
def get_improver_view(round_id: str, connection: Database) -> dict[str, Any]:
    """Get what the improver sees, with nothing from the held-out set but scores."""
    return improvement.view(connection, open_round(connection, round_id))


@router.post(
    "/api/rounds/{round_id}/evaluations", operation_id="request_round_evaluations"
)
def request_round_evaluations(round_id: str, connection: Database) -> dict[str, Any]:
    """Approve the evaluations a round needs next, if it can afford them: the
    current version's missing ones first, then the version it tried, three times."""
    round_ = open_round(connection, round_id)
    trying = round_["version_tried"] if round_["kept"] is None else None
    number = trying or versions.current_number(connection)
    sets = (
        improvement.RUN_ORDER
        if trying
        else improvement.missing_runs(connection, number)
    )
    version = versions.find(connection, db.config_versions, number)
    current = versions.find(
        connection, db.config_versions, versions.current_number(connection)
    )
    estimate = sum(
        improvement.estimate(connection, claim_set, version["model"], current["model"])
        for claim_set in sets
    )
    left = improvement.left(connection, round_)
    if estimate > left:
        message = (
            f"Refused: the evaluations could cost about ${estimate:.2f} and "
            f"${max(left, 0):.2f} of the round's limit is left"
        )
        if trying:
            decide(connection, round_, False, "the round can't afford to evaluate it")
        return {"approved": False, "message": message, "evaluations": []}
    return {
        "approved": True,
        "message": f"Approved, at about ${estimate:.2f} of ${left:.2f} left",
        "evaluations": [
            {
                "claim_set": claim_set,
                "version": number,
                "max_concurrency": round_["settings"]["round_claim_agents"],
            }
            for claim_set in sets
        ],
    }


@router.post("/api/rounds/{round_id}/verdict", operation_id="decide_version")
def decide_version(round_id: str, connection: Database) -> dict[str, Any]:
    """Keep the version a round tried or roll it back, by our rule on its held-out
    runs against the current version's scores."""
    round_ = open_round(connection, round_id)
    number = round_["version_tried"]
    if not number or round_["kept"] is not None:
        raise refuse(f"{round_id} has no version waiting for its verdict")
    runs = [
        run
        for claim_set in improvement.SETS
        for run in improvement.round_runs(connection, number, claim_set, round_id)
    ]
    before = improvement.scores(connection, versions.current_number(connection))
    after = improvement.scores(connection, number)
    if len(runs) < len(improvement.RUN_ORDER) or any(
        run["status"] != "finished" for run in runs
    ):
        kept, why = False, "its evaluations were stopped"
    else:
        kept, why = improvement.keep_or_roll_back(
            after["held_out"], before["held_out"], round_["settings"]
        )
    decide(connection, round_, kept, why)
    update_round(
        connection,
        round_id,
        stage="verdict",
        progress=None,
        held_out_before=before["held_out"],
        held_out_after=after["held_out"],
    )
    return {
        "version": number,
        "kept": kept,
        "why": why,
        "current_version": versions.current_number(connection),
        "held_out_before": before["held_out"],
        "held_out_after": after["held_out"],
        "evaluation_after": after["evaluation"],
    }


@router.post("/api/rounds/{round_id}/finish", operation_id="finish_round")
def finish_round(
    round_id: str, ending: RoundEnd, connection: Database
) -> dict[str, Any]:
    """End a round. A version it tried without a verdict is rolled back."""
    round_ = open_round(connection, round_id)
    end(connection, round_, ending.status, ending.why)
    return find_round(connection, round_id)
