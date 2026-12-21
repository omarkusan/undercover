"""The UnderCover database, seeded from the business data in data/.

Supabase Postgres when DATABASE_URL is set, in a schema of its own; SQLite otherwise.
"""

import json
import os
from collections.abc import Iterator
from datetime import UTC, datetime
from functools import cache
from pathlib import Path
from typing import Any

from sqlalchemy import (
    JSON,
    Boolean,
    Column,
    Connection,
    Engine,
    Float,
    Integer,
    MetaData,
    NullPool,
    Table,
    Text,
    create_engine,
    func,
    insert,
    make_url,
    select,
)
from sqlalchemy.schema import CreateSchema, DropSchema

DATA = Path(__file__).resolve().parent.parent / "data"
INSTRUCTIONS = Path(__file__).resolve().parent / "instructions"
FIRST_MODEL = "openai/gpt-6-luna"
FIRST_REASONING_EFFORT = "low"
DEFAULT_PATH = Path(__file__).resolve().parent / "undercover.db"
SCHEMA = "undercover"
MAX_CONNECTIONS = 4
POOL_WAIT = 120

metadata = MetaData()

claims = Table(
    "claims",
    metadata,
    Column("claim_id", Text, primary_key=True),
    Column("record", JSON, nullable=False),
    Column("status", Text, nullable=False),
    Column("attempts", Integer, nullable=False, default=0),
    Column("thread_id", Text),
    Column("decision", Text),
    Column("payout", Float),
    Column("reasons", Text),
    Column("policy_section", Text),
    Column("decided_at", Text),
    Column("signed_off_by", Text),
    Column("signed_off_at", Text),
    Column("paid_amount", Float),
    Column("paid_at", Text),
    Column("evaluation_id", Text),
    Column("approval_limit", Float),
)
policies = Table(
    "policies",
    metadata,
    Column("policy_id", Text, primary_key=True),
    Column("record", JSON, nullable=False),
)
customers = Table(
    "customers",
    metadata,
    Column("customer_id", Text, primary_key=True),
    Column("record", JSON, nullable=False),
)
handlers = Table(
    "handlers",
    metadata,
    Column("handler_id", Text, primary_key=True),
    Column("email", Text, nullable=False, unique=True),
    Column("record", JSON, nullable=False),
)
steps = Table(
    "steps",
    metadata,
    Column("step_id", Integer, primary_key=True, autoincrement=True),
    Column("claim_id", Text, nullable=False),
    Column("thread_id", Text, nullable=False),
    Column("kind", Text, nullable=False),
    Column("text", Text, nullable=False),
    Column("created_at", Text, nullable=False),
)
model_calls = Table(
    "model_calls",
    metadata,
    Column("call_id", Integer, primary_key=True, autoincrement=True),
    Column("claim_id", Text, nullable=False),
    Column("run_id", Text),
    Column("thread_id", Text, nullable=False),
    Column("input_tokens", Integer, nullable=False),
    Column("output_tokens", Integer, nullable=False),
    Column("cost", Float, nullable=False),
    Column("created_at", Text, nullable=False),
)
work_times = Table(
    "work_times",
    metadata,
    Column("work_time_id", Integer, primary_key=True, autoincrement=True),
    Column("claim_id", Text, nullable=False),
    Column("run_id", Text),
    Column("thread_id", Text, nullable=False),
    Column("started_at", Text, nullable=False),
    Column("finished_at", Text, nullable=False),
    Column("seconds", Float, nullable=False),
)
runs = Table(
    "runs",
    metadata,
    Column("number", Integer, primary_key=True, autoincrement=True),
    Column("run_id", Text, nullable=False, unique=True),
    Column("kind", Text, nullable=False),
    Column("status", Text, nullable=False),
    Column("max_concurrency", Integer, nullable=False),
    Column("model", Text, nullable=False),
    Column("reasoning_effort", Text, nullable=False),
    Column("config_version", Integer, nullable=False),
    Column("claim_set", Text),
    Column("tiny", Boolean),
    # The round of improvement an evaluation belongs to, if any.
    Column("round_id", Text),
    Column("started_at", Text, nullable=False),
    Column("finished_at", Text),
)
run_claims = Table(
    "run_claims",
    metadata,
    Column("run_id", Text, primary_key=True),
    Column("position", Integer, primary_key=True),
    Column("claim_id", Text, nullable=False),
    Column("copied_from", Text),
    # The judge's grade on an evaluation's copy, or none if it couldn't grade it.
    Column("grade", Float),
    Column("letter", Text),
    Column("same_grounds", Float),
    Column("same_section", Float),
    Column("judge_cost", Float),
)

# The claim agent's configuration in versions: its instructions, model and
# reasoning effort. A version is kept, rolled back, or still being tried (None).
config_versions = Table(
    "config_versions",
    metadata,
    Column("number", Integer, primary_key=True),
    Column("instructions", Text, nullable=False),
    Column("model", Text, nullable=False),
    Column("reasoning_effort", Text, nullable=False),
    Column("reason", Text, nullable=False),
    Column("proposed_by", Text, nullable=False),
    Column("approved_by", Text),
    Column("created_at", Text, nullable=False),
    Column("round_id", Text),
    Column("kept", Boolean),
    # The version a proposal changed, which its diff is from.
    Column("based_on", Integer),
)
recipe_versions = Table(
    "recipe_versions",
    metadata,
    Column("number", Integer, primary_key=True),
    Column("recipe", Text, nullable=False),
    Column("reason", Text, nullable=False),
    Column("proposed_by", Text, nullable=False),
    Column("approved_by", Text),
    Column("created_at", Text, nullable=False),
    Column("round_id", Text),
)
settings = Table(
    "settings",
    metadata,
    Column("name", Text, primary_key=True),
    Column("value", JSON, nullable=False),
)
setting_changes = Table(
    "setting_changes",
    metadata,
    Column("change_id", Integer, primary_key=True, autoincrement=True),
    Column("name", Text, nullable=False),
    Column("old_value", JSON, nullable=False),
    Column("new_value", JSON, nullable=False),
    Column("handler_id", Text, nullable=False),
    Column("changed_at", Text, nullable=False),
)

# Rounds of improvement. A round is running, waiting for a handler, finished or
# stopped, and its stage says where it has got to. It keeps a copy of the
# settings as they stood when it started.
rounds = Table(
    "rounds",
    metadata,
    Column("number", Integer, primary_key=True, autoincrement=True),
    Column("round_id", Text, nullable=False, unique=True),
    Column("thread_id", Text, nullable=False),
    Column("status", Text, nullable=False),
    Column("stage", Text, nullable=False),
    Column("progress", Integer),
    Column("recipe_version", Integer, nullable=False),
    Column("settings", JSON, nullable=False),
    Column("started_by", Text, nullable=False),
    Column("current_version", Integer, nullable=False),
    Column("version_tried", Integer),
    Column("held_out_before", JSON),
    Column("held_out_after", JSON),
    Column("kept", Boolean),
    Column("why", Text),
    # The proposal waiting for a handler, as the improver made it.
    Column("proposal", JSON),
    Column("started_at", Text, nullable=False),
    Column("finished_at", Text),
)
round_decisions = Table(
    "round_decisions",
    metadata,
    Column("decision_id", Integer, primary_key=True, autoincrement=True),
    Column("round_id", Text, nullable=False),
    Column("kind", Text, nullable=False),
    Column("decision", Text, nullable=False),
    Column("reason", Text, nullable=False),
    Column("handler_id", Text, nullable=False),
    Column("decided_at", Text, nullable=False),
)
improver_calls = Table(
    "improver_calls",
    metadata,
    Column("call_id", Integer, primary_key=True, autoincrement=True),
    Column("round_id", Text, nullable=False),
    Column("input_tokens", Integer, nullable=False),
    Column("output_tokens", Integer, nullable=False),
    Column("cost", Float, nullable=False),
    Column("called_at", Text, nullable=False),
)

# The answer key, which only seeding and the evaluations read. No claim
# operation reads these tables, and the agent never sees them.
held_out_claims = Table(
    "held_out_claims",
    metadata,
    Column("claim_id", Text, primary_key=True),
    Column("record", JSON, nullable=False),
)
handler_decisions = Table(
    "handler_decisions",
    metadata,
    Column("claim_set", Text, primary_key=True),
    Column("claim_id", Text, primary_key=True),
    Column("decision", Text, nullable=False),
    Column("payout", Float, nullable=False),
    Column("reason", Text, nullable=False),
    Column("reference", Text, nullable=False),
    Column("tiny", Boolean, nullable=False),
)

customer_name = customers.c.record["name"].as_string().label("customer_name")
queue = select(claims, customer_name).join(
    customers, customers.c.customer_id == claims.c.record["customer_id"].as_string()
)


def read(name: str) -> Any:
    """Read one of the JSON files in data/."""
    return json.loads((DATA / name).read_text(encoding="utf-8"))


def path() -> Path:
    """Return the SQLite database file, from UNDERCOVER_DB if set."""
    return Path(os.getenv("UNDERCOVER_DB", str(DEFAULT_PATH)))


@cache
def postgres(url: str) -> Engine:
    """An engine for Supabase: psycopg, our schema, and at most 4 connections,
    waiting up to 2 minutes for a free one rather than fail."""
    return create_engine(
        make_url(url)
        .set(drivername="postgresql+psycopg")
        .update_query_dict({"options": f"-c search_path={SCHEMA}"}),
        pool_size=MAX_CONNECTIONS,
        max_overflow=0,
        pool_timeout=POOL_WAIT,
        pool_pre_ping=True,
    )


@cache
def sqlite(file: Path) -> Engine:
    """An engine for SQLite, with a connection for each request."""
    return create_engine(
        f"sqlite:///{file}",
        poolclass=NullPool,
        connect_args={"check_same_thread": False},
    )


def engine() -> Engine:
    """The engine for Supabase if DATABASE_URL is set, or SQLite."""
    url = os.getenv("DATABASE_URL")
    return postgres(url) if url else sqlite(path())


def where() -> str:
    """Where the records are, without the connection string and its password."""
    if os.getenv("DATABASE_URL"):
        return f"Supabase, schema {SCHEMA}"
    return str(path())


def database() -> Iterator[Connection]:
    """Give a request its own connection, committed when the request succeeds."""
    with engine().connect() as connection:
        yield connection
        connection.commit()


def records(rows: list[dict[str, Any]], key: str) -> list[dict[str, Any]]:
    """Pair each record's id with the record."""
    return [{key: row[key], "record": row} for row in rows]


def without_status(claims_file: str) -> list[dict[str, Any]]:
    """The claims in a file as they arrived, without the status they were filed with."""
    return [
        {key: value for key, value in claim.items() if key != "status"}
        for claim in read(claims_file)
    ]


def decisions(claim_set: str, decisions_file: str) -> list[dict[str, Any]]:
    """The handlers' decisions on one of the labelled sets."""
    return [
        {
            "claim_set": claim_set,
            "claim_id": decision["claim_id"],
            "decision": decision["decision"],
            "payout": decision["payout"],
            "reason": decision["reason"],
            "reference": decision["reference"],
            "tiny": decision["tiny"],
        }
        for decision in read(decisions_file)
    ]


def starting_settings() -> dict[str, Any]:
    """The settings as they start: the approval limit from data/company.json and
    the improvement settings from data/improvement.json."""
    limit = read("company.json")["payout_approval_limit"]
    return {"approval_limit": limit} | read("improvement.json")


def first_versions(connection: Connection) -> None:
    """Version 1 of the configuration and of the recipe."""
    seeded_at = datetime.now(UTC).isoformat(timespec="seconds")
    first = {
        "number": 1,
        "proposed_by": "the claims team",
        "approved_by": None,
        "created_at": seeded_at,
    }
    connection.execute(
        insert(config_versions).values(
            **first,
            instructions=(INSTRUCTIONS / "claim.md").read_text(encoding="utf-8"),
            model=FIRST_MODEL,
            reasoning_effort=FIRST_REASONING_EFFORT,
            reason="The claim agent as it was built.",
            kept=True,
        )
    )
    connection.execute(
        insert(recipe_versions).values(
            **first,
            recipe=(INSTRUCTIONS / "recipe.md").read_text(encoding="utf-8"),
            reason="The first recipe, from our team's experiment.",
        )
    )


def seed(connection: Connection) -> None:
    """Load the queue, policies, customers and handlers, with every claim waiting,
    and the answer key: the held-out claims and the handlers' decisions."""
    connection.execute(
        insert(claims),
        [
            row | {"status": "waiting"}
            for row in records(without_status("claims.json"), "claim_id")
        ],
    )
    connection.execute(insert(policies), records(read("policies.json"), "policy_id"))
    connection.execute(
        insert(customers), records(read("customers.json"), "customer_id")
    )
    connection.execute(
        insert(handlers),
        [
            row | {"email": row["record"]["email"]}
            for row in records(read("handlers.json"), "handler_id")
        ],
    )
    connection.execute(
        insert(settings),
        [{"name": name, "value": value} for name, value in starting_settings().items()],
    )
    first_versions(connection)
    connection.execute(
        insert(held_out_claims),
        records(without_status("evals/held_out_claims.json"), "claim_id"),
    )
    connection.execute(
        insert(handler_decisions),
        decisions("evaluation", "evals/decisions.json")
        + decisions("held_out", "evals/held_out_decisions.json"),
    )


def setup() -> None:
    """Create the schema and the tables, and seed them if the database is empty."""
    with engine().begin() as connection:
        if connection.dialect.name == "postgresql":
            connection.execute(CreateSchema(SCHEMA, if_not_exists=True))
        metadata.create_all(connection)
        if connection.execute(select(claims.c.claim_id).limit(1)).first() is None:
            seed(connection)


def count(connection: Connection, table: Table) -> int:
    return connection.execute(select(func.count()).select_from(table)).scalar_one()


def reset() -> str:
    """Delete everything and seed it again, and say what was seeded."""
    if os.getenv("DATABASE_URL"):
        with engine().begin() as connection:
            connection.execute(DropSchema(SCHEMA, cascade=True, if_exists=True))
    else:
        path().unlink(missing_ok=True)
    setup()
    with engine().connect() as connection:
        seeded = {
            table.name: count(connection, table) for table in metadata.sorted_tables
        }
    return (
        f"Seeded {seeded['claims']} claims, {seeded['policies']} policies, "
        f"{seeded['customers']} customers and {seeded['handlers']} handlers, "
        f"with {seeded['held_out_claims']} held-out claims and "
        f"{seeded['handler_decisions']} handlers' decisions, into {where()}"
    )


if __name__ == "__main__":
    print(reset())
