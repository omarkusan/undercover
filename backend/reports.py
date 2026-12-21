"""Reports on runs: a run's claims with their cost and time, and an evaluation's
copies scored against the handlers' decisions, with its measures."""

from datetime import UTC, datetime
from typing import Any

from fastapi import HTTPException
from sqlalchemy import Connection, RowMapping, Table, func, select

from backend import db, evaluations, scoring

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


def found[Row](row: Row | None, name: str) -> Row:
    """Return the row, or answer 404 if there is none."""
    if row is None:
        raise HTTPException(404, f"{name} not found")
    return row


def claim_from(row: RowMapping) -> dict[str, Any]:
    """Merge a claim's record with where it stands."""
    fields = dict(row)
    return fields.pop("record") | fields


def find_run(connection: Connection, run_id: str) -> dict[str, Any]:
    """Return one dispatch or evaluation."""
    row = connection.execute(select(db.runs).where(db.runs.c.run_id == run_id))
    return dict(found(row.mappings().first(), f"Run {run_id}"))


def now() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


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


def scored_claims(connection: Connection, run: dict[str, Any]) -> list[dict[str, Any]]:
    """An evaluation's copies, each beside the handler's decision on its claim and
    scored against it."""
    expected = evaluations.handlers_decisions(
        connection, run["run_id"], run["claim_set"]
    )
    claims = []
    fields = (*RUN_CLAIM, "summary", "reasons", "policy_section", *GRADED)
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
