"""The UnderCover backend."""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import UTC, datetime
from typing import Annotated, Any, Literal, Self

from fastapi import BackgroundTasks, Depends, FastAPI, HTTPException
from pydantic import AwareDatetime, BaseModel, Field, model_validator
from sqlalchemy import Connection, RowMapping, Table, func, insert, select, update

from backend import (
    agent_service,
    auth,
    db,
    documents,
    evaluations,
    judge,
    payout,
    scoring,
    settings,
    versions,
)

Database = Annotated[Connection, Depends(db.database, scope="function")]
MAX_CLAIM_AGENTS = settings.MAX_CLAIM_AGENTS
MAX_ATTEMPTS = 2
STATES = {
    "waiting": "waiting",
    "in_progress": "in progress",
    "waiting_for_sign_off": "waiting for sign-off",
    "decided": "decided",
    "left_for_handler": "left for a handler",
}

SUMMARY = (
    "claim_id",
    "customer_name",
    "claim_type",
    "summary",
    "submitted_on",
    "amount_claimed",
    "status",
    "decision",
    "payout",
    "paid_amount",
)
HANDLER = ("handler_id", "name", "role", "can_approve_over_limit")
SIGNED_IN = [Depends(auth.signed_in)]
RUN_CLAIM = (
    "claim_id",
    "customer_name",
    "status",
    "decision",
    "payout",
    "paid_amount",
)
# The judge's grade on each of an evaluation's copies.
GRADED = ("grade", "letter", "same_grounds", "same_section", "judge_cost")


@asynccontextmanager
async def lifespan(_: FastAPI) -> AsyncIterator[None]:
    db.setup()
    yield


app = FastAPI(title="UnderCover", lifespan=lifespan)


def found[Row](row: Row | None, name: str) -> Row:
    """Return the row, or answer 404 if there is none."""
    if row is None:
        raise HTTPException(404, f"{name} not found")
    return row


def claim_from(row: RowMapping) -> dict[str, Any]:
    """Merge a claim's record with where it stands."""
    fields = dict(row)
    return fields.pop("record") | fields


def find_claim(connection: Connection, claim_id: str) -> dict[str, Any]:
    """Return one claim in full."""
    row = connection.execute(db.queue.where(db.claims.c.claim_id == claim_id))
    return claim_from(found(row.mappings().first(), f"Claim {claim_id}"))


def find_record(connection: Connection, table: Table, key: str, name: str) -> Any:
    """Return the record of a policy, customer or handler, by its id."""
    [id_column] = table.primary_key.columns
    row = connection.execute(select(table.c.record).where(id_column == key))
    return found(row.scalar_one_or_none(), f"{name} {key}")


def find_run(connection: Connection, run_id: str) -> dict[str, Any]:
    """Return one dispatch or evaluation."""
    row = connection.execute(select(db.runs).where(db.runs.c.run_id == run_id))
    return dict(found(row.mappings().first(), f"Run {run_id}"))


def refuse(message: str) -> HTTPException:
    """An answer for an operation the claim's state doesn't allow."""
    return HTTPException(409, message)


def now() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


def money(amount: float) -> str:
    return f"${amount:,.2f}"


def update_claim(connection: Connection, claim_id: str, **values: Any) -> None:
    connection.execute(
        update(db.claims).where(db.claims.c.claim_id == claim_id).values(**values)
    )


def record_step(
    connection: Connection, claim_id: str, thread_id: str, kind: str, text: str
) -> dict[str, Any]:
    row = connection.execute(
        insert(db.steps)
        .values(
            claim_id=claim_id,
            thread_id=thread_id,
            kind=kind,
            text=text,
            created_at=now(),
        )
        .returning(db.steps)
    )
    return dict(row.mappings().one())


def record_payment(connection: Connection, claim_id: str, amount: float) -> None:
    """Pay a claim, which leaves nothing more to do on it."""
    update_claim(
        connection, claim_id, status="decided", paid_amount=amount, paid_at=now()
    )


def cents(amount: float) -> int:
    return round(amount * 100)


class Start(BaseModel):
    thread_id: str = Field(min_length=1)


class Step(BaseModel):
    thread_id: str = Field(min_length=1)
    kind: Literal["tool_call", "tool_result", "reading", "message"]
    text: str


class Release(BaseModel):
    thread_id: str = Field(min_length=1)
    problem: str = Field(min_length=1)


class NewRun(BaseModel):
    run_id: str = Field(min_length=1)
    max_concurrency: int = Field(ge=1, le=MAX_CLAIM_AGENTS)
    model: str = Field(min_length=1)
    reasoning_effort: str = Field(min_length=1)
    config_version: int = Field(ge=1)


class NewDispatch(NewRun):
    claim_ids: list[str]


class NewEvaluation(NewRun):
    claim_set: evaluations.ClaimSet
    tiny: bool


class DispatchStart(BaseModel):
    max_concurrency: int = Field(ge=1, le=MAX_CLAIM_AGENTS)


class EvaluationStart(DispatchStart):
    claim_set: evaluations.ClaimSet
    tiny: bool


class RunEnd(BaseModel):
    status: Literal["finished", "stopped"]


class ModelCall(BaseModel):
    run_id: str | None
    thread_id: str = Field(min_length=1)
    input_tokens: int = Field(ge=0)
    output_tokens: int = Field(ge=0)
    cost: float = Field(ge=0)


class WorkTime(BaseModel):
    run_id: str | None
    thread_id: str = Field(min_length=1)
    started_at: AwareDatetime
    finished_at: AwareDatetime

    @model_validator(mode="after")
    def finishes_after_it_starts(self) -> Self:
        if self.finished_at < self.started_at:
            raise ValueError("A stretch of work can't finish before it starts")
        return self


class Decision(BaseModel):
    decision: Literal["approve", "decline", "refer"]
    payout: float = Field(ge=0)
    reasons: str = Field(min_length=1)
    policy_section: str = Field(min_length=1)

    @model_validator(mode="after")
    def only_approvals_pay(self) -> Self:
        if self.decision != "approve" and self.payout != 0:
            raise ValueError("A declined or referred claim has a payout of $0.00")
        return self


class Payment(BaseModel):
    amount: float = Field(gt=0)


class PayoutClaim(BaseModel):
    benefit: payout.Benefit
    lines: list[payout.Line]
    paid_by_others: float = Field(ge=0)


def same_decision(claim: dict[str, Any], decision: Decision) -> bool:
    """Whether a decision repeats the one already recorded on the claim."""
    return claim["decision"] == decision.decision and cents(claim["payout"]) == cents(
        decision.payout
    )


def status_after(decision: Decision, limit: float) -> str:
    """An approval stays in progress until it's paid, after a sign-off if over the
    limit. A decline or a referral leaves nothing more to do."""
    if decision.decision != "approve":
        return "decided"
    if decision.payout > limit:
        return "waiting_for_sign_off"
    return "in_progress"


@app.get("/api/health", operation_id="health")
def health() -> dict[str, str]:
    """Check that the backend is running."""
    return {"status": "ok"}


@app.get("/api/claims", operation_id="list_claims")
def list_claims(connection: Database) -> list[dict[str, Any]]:
    """List the claims in the queue, oldest first, with where each one stands."""
    rows = connection.execute(
        db.queue.where(db.claims.c.evaluation_id.is_(None)).order_by(
            db.claims.c.record["submitted_on"].as_string(), db.claims.c.claim_id
        )
    ).mappings()
    return [{key: claim[key] for key in SUMMARY} for claim in map(claim_from, rows)]


@app.get("/api/claims/{claim_id}", operation_id="get_claim")
def get_claim(claim_id: str, connection: Database) -> dict[str, Any]:
    """Get a claim in full: the story, items, documents and the decision."""
    return find_claim(connection, claim_id)


@app.get("/api/policies/{policy_id}", operation_id="get_policy")
def get_policy(policy_id: str, connection: Database) -> dict[str, Any]:
    """Get a policy: the plan, add-ons, trip dates and travelers."""
    return find_record(connection, db.policies, policy_id, "Policy")


@app.post("/api/policies/{policy_id}/payout", operation_id="calculate_payout")
def calculate_payout(
    policy_id: str, claim: PayoutClaim, connection: Database
) -> payout.Payout:
    """Work out the payout on an approved claim with UnderCover's payout rules."""
    policy = get_policy(policy_id, connection)
    return payout.work_out_payout(
        policy,
        claim.benefit,
        claim.lines,
        claim.paid_by_others,
        settings.approval_limit(connection),
    )


@app.get("/api/customers/{customer_id}/claims", operation_id="get_claim_history")
def get_claim_history(customer_id: str, connection: Database) -> list[dict[str, Any]]:
    """Get a customer's earlier claims."""
    customer = find_record(connection, db.customers, customer_id, "Customer")
    return customer["previous_claims"]


@app.get("/api/me", operation_id="get_me")
def get_me(handler: auth.SignedIn) -> dict[str, Any]:
    """Get the signed-in handler: their name, role and what they may sign off."""
    return {key: handler[key] for key in (*HANDLER, "email")}


@app.get("/api/handlers", operation_id="list_handlers")
def list_handlers(connection: Database) -> list[dict[str, Any]]:
    """List the claims handlers."""
    rows = connection.execute(
        select(db.handlers.c.record).order_by(db.handlers.c.handler_id)
    ).scalars()
    return [{key: handler[key] for key in HANDLER} for handler in rows]


@app.get("/api/settings", operation_id="get_settings")
def get_settings(connection: Database) -> dict[str, Any]:
    """Get the settings, who last changed each one, and the models allowed."""
    return {
        "values": settings.current(connection).model_dump(),
        "changes": settings.last_changes(connection),
        "models_allowed": settings.models_allowed(),
    }


@app.put("/api/settings", operation_id="change_settings")
def change_settings(
    new: settings.Settings,
    handler: Annotated[dict[str, Any], Depends(auth.senior("change a setting"))],
    connection: Database,
) -> dict[str, Any]:
    """Change the settings, recording who changed each one and when."""
    settings.change(connection, new, handler["handler_id"])
    return get_settings(connection)


@app.get("/api/configuration/versions", operation_id="list_versions")
def list_versions(connection: Database) -> list[dict[str, Any]]:
    """List the claim agent's configuration versions, newest first, with their diffs."""
    return versions.configurations(connection, {})


@app.get("/api/configuration/versions/{number}/agent", operation_id="get_agent_version")
def get_agent_version(number: int, connection: Database) -> dict[str, Any]:
    """Get a version as the claim agent receives it, with its model and no scores."""
    return versions.for_the_agent(connection, number)


@app.get("/api/configuration/current/agent", operation_id="get_current_version")
def get_current_version(connection: Database) -> dict[str, Any]:
    """Get the current version as the claim agent receives it, with no scores."""
    return versions.for_the_agent(connection, versions.current_number(connection))


@app.get("/api/recipes", operation_id="list_recipes")
def list_recipes(connection: Database) -> list[dict[str, Any]]:
    """List the versions of the improver's recipe, newest first, with their diffs."""
    return versions.recipes(connection)


@app.get("/api/documents/{document}/sections/{section}", operation_id="get_section")
def get_section(document: documents.Document, section: int) -> dict[str, Any]:
    """Get one numbered section of the policy wording or the claims manual."""
    sections = documents.sections(document)
    if section not in sections:
        name = documents.DOCUMENTS[document][0]
        raise HTTPException(404, f"The {name.lower()} has no section {section}")
    heading, text = sections[section]
    return {
        "document": document,
        "section": section,
        "title": documents.title(document, section, heading),
        "text": text,
    }


@app.post("/api/claims/{claim_id}/start", operation_id="start_claim")
def start_claim(claim_id: str, start: Start, connection: Database) -> dict[str, Any]:
    """Start work on a claim, under the thread id of the agent's run."""
    claim = find_claim(connection, claim_id)
    if claim["status"] not in {"waiting", "in_progress", "left_for_handler"}:
        raise refuse(f"{claim_id} is {STATES[claim['status']]}, so it can't be started")
    if claim["decision"] is not None:
        raise refuse(f"{claim_id} already has a decision, so it can't be started")
    if claim["status"] == "in_progress" and claim["thread_id"] == start.thread_id:
        return claim
    update_claim(
        connection,
        claim_id,
        status="in_progress",
        thread_id=start.thread_id,
        attempts=db.claims.c.attempts + 1,
    )
    return find_claim(connection, claim_id)


@app.post("/api/claims/{claim_id}/release", operation_id="release_claim")
def release_claim(
    claim_id: str, release: Release, connection: Database
) -> dict[str, Any]:
    """Release a claim the agent couldn't finish: back to the queue, or to a handler."""
    claim = find_claim(connection, claim_id)
    if claim["status"] != "in_progress":
        raise refuse(
            f"{claim_id} is {STATES[claim['status']]}, so there is nothing to release"
        )
    if claim["decision"] is not None:
        raise refuse(f"{claim_id} already has a decision, so it can't be released")
    if claim["attempts"] < MAX_ATTEMPTS:
        status, outcome = "waiting", "Back in the queue for another try."
    else:
        status = "left_for_handler"
        outcome = f"Left for a handler after {claim['attempts']} attempts."
    update_claim(connection, claim_id, status=status)
    problem = release.problem.strip().rstrip(".")
    record_step(
        connection, claim_id, release.thread_id, "problem", f"{problem}. {outcome}"
    )
    return find_claim(connection, claim_id)


@app.post("/api/claims/{claim_id}/steps", operation_id="add_step")
def add_step(claim_id: str, step: Step, connection: Database) -> dict[str, Any]:
    """Record a step the agent took on a claim."""
    find_claim(connection, claim_id)
    return record_step(connection, claim_id, step.thread_id, step.kind, step.text)


@app.get("/api/claims/{claim_id}/steps", operation_id="list_steps")
def list_steps(claim_id: str, connection: Database) -> list[dict[str, Any]]:
    """List the agent's steps on a claim, in order."""
    find_claim(connection, claim_id)
    rows = connection.execute(
        select(db.steps)
        .where(db.steps.c.claim_id == claim_id)
        .order_by(db.steps.c.step_id)
    )
    return [dict(row) for row in rows.mappings()]


@app.post("/api/claims/{claim_id}/model-calls", operation_id="record_model_call")
def record_model_call(
    claim_id: str, call: ModelCall, connection: Database
) -> dict[str, Any]:
    """Record the tokens and cost of one model call on a claim, with its run or none."""
    find_claim(connection, claim_id)
    row = connection.execute(
        insert(db.model_calls)
        .values(claim_id=claim_id, created_at=now(), **call.model_dump())
        .returning(db.model_calls)
    )
    return dict(row.mappings().one())


@app.post("/api/claims/{claim_id}/work-times", operation_id="record_work_time")
def record_work_time(
    claim_id: str, work: WorkTime, connection: Database
) -> dict[str, Any]:
    """Record a stretch of the agent's work on a claim, with its run or none."""
    find_claim(connection, claim_id)
    row = connection.execute(
        insert(db.work_times)
        .values(
            claim_id=claim_id,
            run_id=work.run_id,
            thread_id=work.thread_id,
            started_at=work.started_at.isoformat(),
            finished_at=work.finished_at.isoformat(),
            seconds=(work.finished_at - work.started_at).total_seconds(),
        )
        .returning(db.work_times)
    )
    return dict(row.mappings().one())


@app.post("/api/claims/{claim_id}/decision", operation_id="decide_claim")
def decide_claim(
    claim_id: str, decision: Decision, connection: Database
) -> dict[str, Any]:
    """Record the decision on a claim in progress: approve, decline or refer."""
    claim = find_claim(connection, claim_id)
    if claim["decision"] is not None:
        if same_decision(claim, decision):
            return claim
        raise refuse(
            f"{claim_id} has already been decided ({claim['decision']}, payout "
            f"{money(claim['payout'])}), so it can't be decided again"
        )
    if claim["status"] != "in_progress":
        raise refuse(f"{claim_id} is {STATES[claim['status']]}, so it can't be decided")
    limit = settings.approval_limit(connection)
    update_claim(
        connection,
        claim_id,
        status=status_after(decision, limit),
        approval_limit=limit,
        decision=decision.decision,
        payout=decision.payout,
        reasons=decision.reasons,
        policy_section=decision.policy_section,
        decided_at=now(),
    )
    return find_claim(connection, claim_id)


@app.post("/api/claims/{claim_id}/payment", operation_id="pay_claim")
def pay_claim(claim_id: str, payment: Payment, connection: Database) -> dict[str, Any]:
    """Pay an approved claim its payout, up to the limit a handler must sign off."""
    claim = find_claim(connection, claim_id)
    if claim["decision"] != "approve":
        raise refuse(f"{claim_id} isn't approved, so it can't be paid")
    if claim["paid_amount"] is not None:
        if cents(payment.amount) == cents(claim["paid_amount"]):
            return claim
        raise refuse(f"{claim_id} has already been paid {money(claim['paid_amount'])}")
    if cents(payment.amount) != cents(claim["payout"]):
        raise refuse(
            f"The payment must be the approved payout of {money(claim['payout'])}"
        )
    limit = claim["approval_limit"]
    if claim["payout"] > limit and claim["signed_off_by"] is None:
        raise refuse(
            f"A payment over {money(limit)} needs a handler's sign-off, "
            f"which releases it. {claim_id} is waiting for sign-off, "
            "and nothing has been paid."
        )
    record_payment(connection, claim_id, payment.amount)
    return find_claim(connection, claim_id)


@app.post("/api/claims/{claim_id}/sign-off", operation_id="sign_off_claim")
def sign_off_claim(
    claim_id: str,
    handler: auth.SignedIn,
    connection: Database,
    later: BackgroundTasks,
) -> dict[str, Any]:
    """Sign off an approved payout over the limit as the signed-in handler."""
    claim = find_claim(connection, claim_id)
    if claim["evaluation_id"] is not None:
        raise refuse(
            f"{claim_id} is a copy in an evaluation, so nobody can sign it off"
        )
    if claim["status"] != "waiting_for_sign_off":
        raise refuse(
            f"{claim_id} is {STATES[claim['status']]}, so there is nothing to sign off"
        )
    if not handler["can_approve_over_limit"]:
        raise HTTPException(
            403,
            f"{handler['name']} can't sign off payouts over "
            f"{money(claim['approval_limit'])}",
        )
    update_claim(
        connection,
        claim_id,
        status="in_progress",
        signed_off_by=handler["handler_id"],
        signed_off_at=now(),
    )
    connection.commit()
    later.add_task(agent_service.pick_up, claim_id)
    return find_claim(connection, claim_id)


def seconds_between(started_at: str, finished_at: str | None) -> float:
    """The seconds from a start until a finish, or until now if there's none yet."""
    finished = datetime.fromisoformat(finished_at or now())
    return (finished - datetime.fromisoformat(started_at)).total_seconds()


def sums_by_claim(
    connection: Connection, table: Table, run_id: str, *columns: Any
) -> dict[str, Any]:
    """Sum the model calls or work times of each claim in a run."""
    rows = connection.execute(
        select(table.c.claim_id, *columns)
        .where(table.c.run_id == run_id)
        .group_by(table.c.claim_id)
    )
    return {row[0]: row[1:] for row in rows}


def run_claims(
    connection: Connection, run_id: str, fields: tuple[str, ...] = RUN_CLAIM
) -> list[dict[str, Any]]:
    """A run's claims in order, each with its cost, its first start and its time in
    this run alone."""
    costs = sums_by_claim(
        connection, db.model_calls, run_id, func.sum(db.model_calls.c.cost)
    )
    times = sums_by_claim(
        connection,
        db.work_times,
        run_id,
        func.min(db.work_times.c.started_at),
        func.sum(db.work_times.c.seconds),
    )
    rows = connection.execute(
        db.queue.join(db.run_claims, db.run_claims.c.claim_id == db.claims.c.claim_id)
        .add_columns(*(db.run_claims.c[name] for name in GRADED))
        .where(db.run_claims.c.run_id == run_id)
        .order_by(db.run_claims.c.position)
    ).mappings()
    claims = []
    for claim in map(claim_from, rows):
        started_at, seconds = times.get(claim["claim_id"], (None, 0.0))
        claims.append(
            {key: claim[key] for key in fields}
            | {
                "started_at": started_at,
                "seconds": seconds,
                "cost": costs.get(claim["claim_id"], (0.0,))[0],
            }
        )
    return claims


def summary(claims: list[dict[str, Any]]) -> dict[str, Any]:
    """What a run came to, from the records: its decisions, the payouts waiting for a
    sign-off, and the claims left for a handler or still in progress."""
    decisions = [claim["decision"] for claim in claims]

    def ids(status: str) -> list[str]:
        return [claim["claim_id"] for claim in claims if claim["status"] == status]

    return {
        "approved": decisions.count("approve"),
        "declined": decisions.count("decline"),
        "referred": decisions.count("refer"),
        "waiting_for_sign_off": [
            {"claim_id": claim["claim_id"], "payout": claim["payout"]}
            for claim in claims
            if claim["status"] == "waiting_for_sign_off"
        ],
        "left_for_handler": ids("left_for_handler"),
        "in_progress": ids("in_progress"),
    }


def run_report(connection: Connection, run: dict[str, Any]) -> dict[str, Any]:
    """A run with its claims and totals, and its summary once it has ended."""
    claims = run_claims(connection, run["run_id"])
    return run | {
        "claims": claims,
        "seconds": seconds_between(run["started_at"], run["finished_at"]),
        "agent_seconds": sum(claim["seconds"] for claim in claims),
        "cost": sum(claim["cost"] for claim in claims),
        "summary": None if run["status"] == "running" else summary(claims),
    }


def record_run(connection: Connection, kind: str, new: NewRun, **values: Any) -> int:
    """Record a dispatch or evaluation as running, and return its number."""
    if connection.execute(
        select(db.runs.c.run_id).where(db.runs.c.run_id == new.run_id)
    ).first():
        raise refuse(f"Run {new.run_id} has already started")
    versions.find(connection, db.config_versions, new.config_version)
    row = connection.execute(
        insert(db.runs)
        .values(
            run_id=new.run_id,
            kind=kind,
            status="running",
            max_concurrency=new.max_concurrency,
            model=new.model,
            reasoning_effort=new.reasoning_effort,
            config_version=new.config_version,
            started_at=now(),
            **values,
        )
        .returning(db.runs.c.number)
    )
    return row.scalar_one()


@app.post("/api/dispatches", operation_id="create_dispatch")
def create_dispatch(new: NewDispatch, connection: Database) -> dict[str, Any]:
    """Record a dispatch, its settings and the claims it works, in order."""
    record_run(connection, "dispatch", new)
    if new.claim_ids:
        connection.execute(
            insert(db.run_claims),
            [
                {"run_id": new.run_id, "position": position, "claim_id": claim_id}
                for position, claim_id in enumerate(new.claim_ids)
            ],
        )
    return run_report(connection, find_run(connection, new.run_id))


@app.post(
    "/api/dispatches/start",
    operation_id="start_dispatch",
    status_code=202,
    dependencies=SIGNED_IN,
)
def start_dispatch(start: DispatchStart) -> dict[str, Any]:
    """Ask the agent's service to start a dispatch with up to N claim agents at once."""
    return agent_service.start(
        "dispatch", "/dispatches", {"max_concurrency": start.max_concurrency}
    )


@app.get("/api/dispatches/latest", operation_id="get_latest_dispatch")
def get_latest_dispatch(connection: Database) -> dict[str, Any] | None:
    """Get the latest dispatch with its claims and totals, or null before the first."""
    row = connection.execute(
        select(db.runs)
        .where(db.runs.c.kind == "dispatch")
        .order_by(db.runs.c.number.desc())
        .limit(1)
    ).mappings()
    latest = row.first()
    return None if latest is None else run_report(connection, dict(latest))


@app.post("/api/evaluations", operation_id="create_evaluation")
def create_evaluation(new: NewEvaluation, connection: Database) -> dict[str, Any]:
    """Record an evaluation and make its copies of the set's claims, by their ids."""
    number = record_run(
        connection, "evaluation", new, claim_set=new.claim_set, tiny=new.tiny
    )
    claim_ids = evaluations.copy_claims(
        connection, new.run_id, number, new.claim_set, new.tiny
    )
    return {"run_id": new.run_id, "claim_ids": claim_ids}


@app.post(
    "/api/evaluations/start",
    operation_id="start_evaluation",
    status_code=202,
    dependencies=SIGNED_IN,
)
def start_evaluation(start: EvaluationStart) -> dict[str, Any]:
    """Ask the agent's service to start an evaluation of a set, or of its tiny five."""
    return agent_service.start("evaluation", "/evaluations", start.model_dump())


def scored_claims(connection: Connection, run: dict[str, Any]) -> list[dict[str, Any]]:
    """An evaluation's copies, each beside the handler's decision on its claim and
    scored against it."""
    expected = evaluations.handlers_decisions(
        connection, run["run_id"], run["claim_set"]
    )
    claims = []
    fields = (*RUN_CLAIM, "reasons", "policy_section", *GRADED)
    for claim in run_claims(connection, run["run_id"], fields):
        handler = expected[claim["claim_id"]]
        claims.append(
            claim
            | {
                "copied_from": handler["copied_from"],
                "handler_decision": handler["decision"],
                "handler_payout": handler["payout"],
            }
            | scoring.score(claim, handler)
        )
    return claims


def evaluation_report(connection: Connection, run: dict[str, Any]) -> dict[str, Any]:
    """An evaluation with its scored copies, its time and, once it has ended, its
    measures."""
    claims = scored_claims(connection, run)
    return run | {
        "claims": claims,
        "seconds": seconds_between(run["started_at"], run["finished_at"]),
        "measures": None if run["status"] == "running" else scoring.measures(claims),
    }


@app.get("/api/evaluations", operation_id="list_evaluations")
def list_evaluations(connection: Database) -> list[dict[str, Any]]:
    """List the evaluations, newest first, each with its settings and measures."""
    rows = connection.execute(
        select(db.runs)
        .where(db.runs.c.kind == "evaluation")
        .order_by(db.runs.c.number.desc())
    ).mappings()
    reports = [evaluation_report(connection, dict(row)) for row in rows]
    return [
        {key: value for key, value in report.items() if key != "claims"}
        | {"claim_count": len(report["claims"])}
        for report in reports
    ]


@app.get("/api/evaluations/{run_id}", operation_id="get_evaluation")
def get_evaluation(run_id: str, connection: Database) -> dict[str, Any]:
    """Get an evaluation with its measures and each copy beside the handler's."""
    run = connection.execute(
        select(db.runs).where(
            (db.runs.c.run_id == run_id) & (db.runs.c.kind == "evaluation")
        )
    ).mappings()
    return evaluation_report(
        connection, dict(found(run.first(), f"Evaluation {run_id}"))
    )


@app.get("/api/runs/{run_id}/agent", operation_id="get_run_version")
def get_run_version(run_id: str, connection: Database) -> dict[str, Any]:
    """Get the version a run uses, as the claim agent receives it, with no scores."""
    run = find_run(connection, run_id)
    return versions.for_the_agent(connection, run["config_version"])


@app.post("/api/runs/stop-running", operation_id="stop_running_runs")
def stop_running_runs(connection: Database) -> list[str]:
    """Mark every dispatch or evaluation still running as stopped, and list them."""
    running = connection.execute(
        select(db.runs.c.run_id).where(db.runs.c.status == "running")
    ).scalars()
    run_ids = list(running)
    connection.execute(
        update(db.runs)
        .where(db.runs.c.run_id.in_(run_ids))
        .values(status="stopped", finished_at=now())
    )
    return run_ids


def running(connection: Connection, run_id: str) -> dict[str, Any]:
    """Return a run that hasn't ended, or refuse."""
    run = find_run(connection, run_id)
    if run["status"] != "running":
        raise refuse(f"Run {run_id} has already ended")
    return run


@app.post("/api/runs/{run_id}/finish", operation_id="finish_run")
def finish_run(run_id: str, end: RunEnd) -> dict[str, Any]:
    """End a running dispatch or evaluation, grading an evaluation's copies first."""
    # The judge grades every copy at once, and no connection is held while it
    # works, for up to 10 seconds.
    with db.engine().connect() as connection:
        run = running(connection, run_id)
        to_grade = (
            evaluations.for_the_judge(connection, run_id, run["claim_set"])
            if run["kind"] == "evaluation"
            else {}
        )
    grades = judge.grade_all(to_grade)
    with db.engine().begin() as connection:
        running(connection, run_id)
        for claim_id, grade in grades.items():
            if grade is not None:
                connection.execute(
                    update(db.run_claims)
                    .where(
                        (db.run_claims.c.run_id == run_id)
                        & (db.run_claims.c.claim_id == claim_id)
                    )
                    .values(**grade)
                )
        connection.execute(
            update(db.runs)
            .where(db.runs.c.run_id == run_id)
            .values(status=end.status, finished_at=now())
        )
        return find_run(connection, run_id)
