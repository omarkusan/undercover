"""The platform's settings, kept in the database and read from there by every part
of the product. Only a handler who can sign off payouts over the limit changes
them. The models the claim agent may use are set in data/models.json, or are the
one model in MODEL_NAME, and can't be changed here."""

import os
from datetime import UTC, datetime
from typing import Any

from pydantic import BaseModel, Field
from sqlalchemy import Connection, func, insert, select, update

from backend import db

MAX_CLAIM_AGENTS = 25
NO_REASONING_EFFORT = "default"


class Objectives(BaseModel):
    accuracy: float = Field(ge=0, le=1)
    grade: float = Field(ge=0, le=3)


class Margins(BaseModel):
    """How far each measure moves: accuracy and the grade as differences, cost
    and time as fractions of the old value."""

    accuracy: float = Field(ge=0, le=1)
    grade: float = Field(ge=0, le=3)
    cost_per_claim: float = Field(ge=0)
    seconds_per_claim: float = Field(ge=0)


class Settings(BaseModel):
    approval_limit: float = Field(gt=0)
    objectives: Objectives
    noise: Margins
    tolerance: Margins
    round_spending_limit: float = Field(gt=0)
    round_claim_agents: int = Field(ge=1, le=MAX_CLAIM_AGENTS)


def current(connection: Connection) -> Settings:
    """The settings as they stand."""
    rows = connection.execute(select(db.settings.c.name, db.settings.c.value))
    return Settings.model_validate({name: value for name, value in rows})


def approval_limit(connection: Connection) -> float:
    """The payout over which an approval needs a handler's sign-off."""
    return current(connection).approval_limit


def change(connection: Connection, new: Settings, handler_id: str) -> None:
    """Record each setting that differs from how it stands, with who and when."""
    old = current(connection).model_dump()
    changed_at = datetime.now(UTC).isoformat(timespec="seconds")
    for name, value in new.model_dump().items():
        if value == old[name]:
            continue
        connection.execute(
            update(db.settings).where(db.settings.c.name == name).values(value=value)
        )
        connection.execute(
            insert(db.setting_changes).values(
                name=name,
                old_value=old[name],
                new_value=value,
                handler_id=handler_id,
                changed_at=changed_at,
            )
        )


def last_changes(connection: Connection) -> dict[str, dict[str, str] | None]:
    """Who last changed each setting and when, or None for one never changed."""
    changes = db.setting_changes.c
    latest = (
        select(changes.name, func.max(changes.change_id).label("change_id"))
        .group_by(changes.name)
        .subquery()
    )
    rows = connection.execute(
        select(changes.name, changes.changed_at, db.handlers.c.record)
        .join(latest, latest.c.change_id == changes.change_id)
        .join(db.handlers, db.handlers.c.handler_id == changes.handler_id)
    )
    found = {
        name: {"changed_by": record["name"], "changed_at": changed_at}
        for name, changed_at, record in rows
    }
    return {name: found.get(name) for name in Settings.model_fields}


def models_allowed() -> list[dict[str, Any]]:
    """The models the claim agent may use, with their reasoning efforts and prices
    in dollars per million tokens. With MODEL_NAME set, only that one, free."""
    name = os.getenv("MODEL_NAME")
    if not name:
        return db.read("models.json")
    return [
        {
            "model": name,
            "name": name,
            "reasoning_efforts": [NO_REASONING_EFFORT],
            "price_per_million_tokens": {"input": 0.0, "output": 0.0},
        }
    ]


def allows(model: str, reasoning_effort: str) -> bool:
    """Whether the claim agent may use a model at a reasoning effort."""
    return any(
        allowed["model"] == model and reasoning_effort in allowed["reasoning_efforts"]
        for allowed in models_allowed()
    )
