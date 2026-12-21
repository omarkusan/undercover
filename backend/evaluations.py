"""Evaluations: copies of a labelled set's claims for the claim agent to work.

With seeding, this is the only code that reads the answer key: the held-out
claims and the handlers' decisions. No claim operation reads them.
"""

from typing import Any, Literal

from sqlalchemy import Connection, insert, select

from backend import db

ClaimSet = Literal["evaluation", "held_out"]


def picked(connection: Connection, claim_set: ClaimSet, tiny: bool) -> list[str]:
    """The claims of a set, or only its five tiny ones, in order."""
    decisions = db.handler_decisions.c
    query = select(decisions.claim_id).where(decisions.claim_set == claim_set)
    if tiny:
        query = query.where(decisions.tiny.is_(True))
    return list(connection.execute(query.order_by(decisions.claim_id)).scalars())


def originals(
    connection: Connection, claim_set: ClaimSet, claim_ids: list[str]
) -> dict[str, Any]:
    """Each claim's record as it first arrived: the queue's own claims as they were
    seeded, whatever the queue has done since, or the held-out claims."""
    table = db.claims if claim_set == "evaluation" else db.held_out_claims
    rows = connection.execute(
        select(table.c.claim_id, table.c.record).where(table.c.claim_id.in_(claim_ids))
    )
    return {claim_id: record for claim_id, record in rows}


def copy_claims(
    connection: Connection,
    run_id: str,
    number: int,
    claim_set: ClaimSet,
    tiny: bool,
) -> list[str]:
    """Copy each claim of the set into the claims table under a new id, such as
    CLM-1001-E3, marked with the evaluation and waiting with no attempts. Return
    the copies' ids."""
    claim_ids = picked(connection, claim_set, tiny)
    records = originals(connection, claim_set, claim_ids)
    copies = {claim_id: f"{claim_id}-E{number}" for claim_id in claim_ids}
    connection.execute(
        insert(db.claims),
        [
            {
                "claim_id": copy_id,
                "record": records[claim_id] | {"claim_id": copy_id},
                "status": "waiting",
                "evaluation_id": run_id,
            }
            for claim_id, copy_id in copies.items()
        ],
    )
    connection.execute(
        insert(db.run_claims),
        [
            {
                "run_id": run_id,
                "position": position,
                "claim_id": copy_id,
                "copied_from": claim_id,
            }
            for position, (claim_id, copy_id) in enumerate(copies.items())
        ],
    )
    return list(copies.values())


def for_the_judge(
    connection: Connection, run_id: str, claim_set: ClaimSet
) -> dict[str, tuple[dict[str, Any], dict[str, Any]]]:
    """Each copy in an evaluation, by its id, as the judge grades it: the handler's
    decision, reason and reference on its claim, beside the agent's decision,
    reasons and section. Only the judge receives the handlers' reasons."""
    decisions = db.handler_decisions.c
    copies = db.run_claims.c
    claims = db.claims.c
    rows = connection.execute(
        select(
            copies.claim_id,
            decisions.decision.label("handler_decision"),
            decisions.reason,
            decisions.reference,
            claims.decision,
            claims.reasons,
            claims.policy_section,
        )
        .join(
            db.handler_decisions,
            (decisions.claim_id == copies.copied_from)
            & (decisions.claim_set == claim_set),
        )
        .join(db.claims, claims.claim_id == copies.claim_id)
        .where(copies.run_id == run_id)
    ).mappings()
    return {
        row["claim_id"]: (
            {
                "decision": row["handler_decision"],
                "reason": row["reason"],
                "reference": row["reference"],
            },
            {
                "decision": row["decision"],
                "reasons": row["reasons"],
                "policy_section": row["policy_section"],
            },
        )
        for row in rows
    }


def handlers_reasons(connection: Connection, run_id: str) -> dict[str, dict[str, Any]]:
    """The handler's decision, payout, reason and reference on the claim each copy
    in an evaluation was made from, by the copy's id, for the improver's view. Only
    the evaluation set's: the held-out set's reasons never leave the backend."""
    decisions = db.handler_decisions.c
    copies = db.run_claims.c
    rows = connection.execute(
        select(
            copies.claim_id,
            decisions.decision,
            decisions.payout,
            decisions.reason,
            decisions.reference,
        )
        .join(
            db.handler_decisions,
            (decisions.claim_id == copies.copied_from)
            & (decisions.claim_set == "evaluation"),
        )
        .where(copies.run_id == run_id)
    ).mappings()
    return {
        row["claim_id"]: {
            "decision": row["decision"],
            "payout": row["payout"],
            "reason": row["reason"],
            "reference": row["reference"],
        }
        for row in rows
    }


def handlers_decisions(
    connection: Connection, run_id: str, claim_set: ClaimSet
) -> dict[str, dict[str, Any]]:
    """The handler's decision and payout on the claim each copy in an evaluation
    was made from, by the copy's id."""
    decisions = db.handler_decisions.c
    copies = db.run_claims.c
    rows = connection.execute(
        select(
            copies.claim_id, copies.copied_from, decisions.decision, decisions.payout
        )
        .join(
            db.handler_decisions,
            (decisions.claim_id == copies.copied_from)
            & (decisions.claim_set == claim_set),
        )
        .where(copies.run_id == run_id)
    ).mappings()
    return {
        row["claim_id"]: {
            "copied_from": row["copied_from"],
            "decision": row["decision"],
            "payout": row["payout"],
        }
        for row in rows
    }
