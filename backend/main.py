"""The UnderCover backend."""

import logging
import os
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import UTC, datetime
from pathlib import Path
from typing import Annotated, Any, Literal, Self

import httpx
from fastapi import BackgroundTasks, Depends, FastAPI, HTTPException
from pydantic import AwareDatetime, BaseModel, Field, model_validator
from sqlalchemy import Connection, RowMapping, Table, insert, select, update

from backend import db, documents, payout

Database = Annotated[Connection, Depends(db.database, scope="function")]
INSTRUCTIONS = Path(__file__).resolve().parent / "instructions"
AGENT_PARTS = [("queue", "Running the queue"), ("claim", "Working a claim")]
MAX_ATTEMPTS = 2
AGENT_URL = "http://127.0.0.1:8002"
PICK_UP_TIMEOUT = 5
logger = logging.getLogger(__name__)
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
    """Return one run, with its to-do list."""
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


def agent_service() -> httpx.Client:
    """Return a client for the agent's service, at UNDERCOVER_AGENT if set."""
    url = os.getenv("UNDERCOVER_AGENT", AGENT_URL)
    return httpx.Client(base_url=url, timeout=PICK_UP_TIMEOUT)


def tell_the_agent(claim_id: str) -> None:
    """Tell the agent's service a claim was signed off, so it picks the claim back
    up. The sign-off stands if the service can't be reached."""
    try:
        with agent_service() as client:
            client.post(f"/claims/{claim_id}/pick-up").raise_for_status()
    except httpx.HTTPError as error:
        logger.warning("The agent's service didn't pick up %s: %s", claim_id, error)


class Start(BaseModel):
    thread_id: str = Field(min_length=1)


class Step(BaseModel):
    thread_id: str = Field(min_length=1)
    kind: Literal["tool_call", "tool_result", "reading", "message"]
    text: str


class Release(BaseModel):
    thread_id: str = Field(min_length=1)
    problem: str = Field(min_length=1)


class RunStart(BaseModel):
    run_id: str = Field(min_length=1)
    max_claims: int = Field(ge=1)


class Todo(BaseModel):
    text: str = Field(min_length=1)
    status: Literal["to_do", "in_progress", "done", "left_for_handler"]


class Todos(BaseModel):
    todos: list[Todo]


class RunEnd(BaseModel):
    status: Literal["finished", "stopped"]
    summary: str = Field(min_length=1)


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


class SignOff(BaseModel):
    handler_id: str


class PayoutClaim(BaseModel):
    benefit: payout.Benefit
    lines: list[payout.Line]
    paid_by_others: float = Field(ge=0)


def same_decision(claim: dict[str, Any], decision: Decision) -> bool:
    """Whether a decision repeats the one already recorded on the claim."""
    return claim["decision"] == decision.decision and cents(claim["payout"]) == cents(
        decision.payout
    )


def status_after(decision: Decision) -> str:
    """An approval stays in progress until it's paid, after a sign-off if over the
    limit. A decline or a referral leaves nothing more to do."""
    if decision.decision != "approve":
        return "decided"
    if decision.payout > payout.APPROVAL_LIMIT:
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
        db.queue.order_by(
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
        policy, claim.benefit, claim.lines, claim.paid_by_others
    )


@app.get("/api/customers/{customer_id}/claims", operation_id="get_claim_history")
def get_claim_history(customer_id: str, connection: Database) -> list[dict[str, Any]]:
    """Get a customer's earlier claims."""
    customer = find_record(connection, db.customers, customer_id, "Customer")
    return customer["previous_claims"]


@app.get("/api/handlers", operation_id="list_handlers")
def list_handlers(connection: Database) -> list[dict[str, Any]]:
    """List the claims handlers."""
    rows = connection.execute(
        select(db.handlers.c.record).order_by(db.handlers.c.handler_id)
    ).scalars()
    return [{key: handler[key] for key in HANDLER} for handler in rows]


@app.get("/api/instructions", operation_id="get_instructions")
def get_instructions() -> list[dict[str, str]]:
    """Get the instructions for each part of the agent, exactly as it receives them."""
    parts = []
    for name, title in AGENT_PARTS:
        text = (INSTRUCTIONS / f"{name}.md").read_text(encoding="utf-8")
        if name == "claim":
            text += documents.contents()
        parts.append({"name": name, "title": title, "text": text})
    return parts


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
    update_claim(
        connection,
        claim_id,
        status=status_after(decision),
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
    limit = payout.APPROVAL_LIMIT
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
    claim_id: str, sign_off: SignOff, connection: Database, later: BackgroundTasks
) -> dict[str, Any]:
    """Sign off an approved payout over the limit, so the agent picks it up and pays."""
    claim = find_claim(connection, claim_id)
    handler = find_record(connection, db.handlers, sign_off.handler_id, "Handler")
    if claim["status"] != "waiting_for_sign_off":
        raise refuse(
            f"{claim_id} is {STATES[claim['status']]}, so there is nothing to sign off"
        )
    if not handler["can_approve_over_limit"]:
        raise refuse(
            f"{handler['name']} can't sign off payouts over "
            f"{money(payout.APPROVAL_LIMIT)}"
        )
    update_claim(
        connection,
        claim_id,
        status="in_progress",
        signed_off_by=sign_off.handler_id,
        signed_off_at=now(),
    )
    connection.commit()
    later.add_task(tell_the_agent, claim_id)
    return find_claim(connection, claim_id)


@app.post("/api/runs", operation_id="start_run")
def start_run(start: RunStart, connection: Database) -> dict[str, Any]:
    """Start a run of the queue, capped at a number of claims."""
    if connection.execute(
        select(db.runs.c.run_id).where(db.runs.c.run_id == start.run_id)
    ).first():
        raise refuse(f"Run {start.run_id} has already started")
    connection.execute(
        insert(db.runs).values(
            run_id=start.run_id,
            started_at=now(),
            max_claims=start.max_claims,
            status="running",
            todos=[],
        )
    )
    return find_run(connection, start.run_id)


@app.get("/api/runs/latest", operation_id="get_latest_run")
def get_latest_run(connection: Database) -> dict[str, Any] | None:
    """Get the latest run of the queue with its to-do list, or null before the first."""
    latest = connection.execute(
        select(db.runs).order_by(db.runs.c.number.desc()).limit(1)
    ).mappings()
    row = latest.first()
    return None if row is None else dict(row)


@app.put("/api/runs/{run_id}/todos", operation_id="update_todos")
def update_todos(run_id: str, todos: Todos, connection: Database) -> dict[str, Any]:
    """Replace the to-do list of a run that is still running."""
    if find_run(connection, run_id)["status"] != "running":
        raise refuse(f"Run {run_id} has ended, so its to-do list can't change")
    items = [todo.model_dump() for todo in todos.todos]
    connection.execute(
        update(db.runs).where(db.runs.c.run_id == run_id).values(todos=items)
    )
    return find_run(connection, run_id)


@app.post("/api/runs/{run_id}/finish", operation_id="finish_run")
def finish_run(run_id: str, end: RunEnd, connection: Database) -> dict[str, Any]:
    """End a run, finished or stopped, with a summary for the handlers."""
    if find_run(connection, run_id)["status"] != "running":
        raise refuse(f"Run {run_id} has already ended")
    connection.execute(
        update(db.runs)
        .where(db.runs.c.run_id == run_id)
        .values(status=end.status, summary=end.summary, finished_at=now())
    )
    return find_run(connection, run_id)
