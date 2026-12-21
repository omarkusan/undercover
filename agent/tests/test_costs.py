from datetime import UTC, datetime, timedelta

from langchain_core.messages import AIMessage
from sqlalchemy import select

from agent import main
from agent.tests.conftest import recorded_run
from agent.tests.stubs import call, decision, priced, reads, stub
from backend import db
from backend.tests.sign_in import as_handler


def recorded(table):
    with db.engine().connect() as connection:
        rows = connection.execute(select(table).order_by(*table.primary_key))
        return [dict(row) for row in rows.mappings()]


class Clock:
    """A fake clock that moves on ten seconds each time it's read."""

    def __init__(self):
        self.at = datetime(2026, 11, 30, 9, 0, tzinfo=UTC)

    def __call__(self):
        self.at += timedelta(seconds=10)
        return self.at

    def wait(self, **how_long):
        self.at += timedelta(**how_long)


def test_each_model_call_is_recorded_with_its_tokens_cost_and_run(client):
    model = stub(
        priced(call("get_claim", claim_id="CLM-1001"), 1000, 50, 0.0011),
        priced(decision("decline", 0), 1400, 120, 0.0019),
        priced(AIMessage(content="Declined."), 1600, 30, 0.0015),
    )
    recorded_run(client)
    main.work("CLM-1001", "dispatch-1", model)
    calls = recorded(db.model_calls)
    assert [(c["input_tokens"], c["output_tokens"], c["cost"]) for c in calls] == [
        (1000, 50, 0.0011),
        (1400, 120, 0.0019),
        (1600, 30, 0.0015),
    ]
    thread_id = client.get("/api/claims/CLM-1001").json()["thread_id"]
    assert {(c["claim_id"], c["run_id"], c["thread_id"]) for c in calls} == {
        ("CLM-1001", "dispatch-1", thread_id)
    }


def test_a_reply_that_reports_no_usage_counts_as_zero(client):
    main.work("CLM-1001", None, stub(AIMessage(content="Not sure.")))
    [only] = recorded(db.model_calls)
    assert (only["run_id"], only["input_tokens"], only["cost"]) == (None, 0, 0)


def test_time_is_recorded_with_its_run_and_leaves_out_the_wait_for_a_sign_off(
    client, agent_service, monkeypatch
):
    clock = Clock()
    monkeypatch.setattr(main, "now", clock)
    model = stub(*reads(), decision("approve", 1250.0), AIMessage(content="Held."))
    recorded_run(client)
    main.work("CLM-1001", "dispatch-1", model)
    assert client.get("/api/claims/CLM-1001").json()["status"] == (
        "waiting_for_sign_off"
    )
    [held] = recorded(db.work_times)
    assert held["run_id"] == "dispatch-1"

    clock.wait(days=2)
    monkeypatch.setattr(main, "model", lambda _config: stub())
    client.post("/api/claims/CLM-1001/sign-off", headers=as_handler())
    assert client.get("/api/claims/CLM-1001").json()["paid_amount"] == 1250.0

    first, second = recorded(db.work_times)
    assert first == held
    assert second["run_id"] is None
    assert first["seconds"] == second["seconds"] == 10
    wait = datetime.fromisoformat(second["started_at"]) - datetime.fromisoformat(
        first["finished_at"]
    )
    assert wait > timedelta(days=2)


def test_a_failed_attempt_still_has_its_calls_and_time_recorded(client):
    model = stub(
        priced(call("get_claim", claim_id="CLM-1001"), 1000, 50, 0.001),
        priced(call("get_policy", policy_id="POL-2001"), 1200, 40, 0.002),
        *[TimeoutError("The model took too long.")] * 4,
    )
    recorded_run(client)
    line = main.work("CLM-1001", "dispatch-1", model)
    assert line.endswith("Back in the queue for another try.")
    calls = recorded(db.model_calls)
    assert [c["cost"] for c in calls] == [0.001, 0.002]
    assert {c["run_id"] for c in calls} == {"dispatch-1"}
    [stretch] = recorded(db.work_times)
    assert stretch["run_id"] == "dispatch-1"
    assert stretch["seconds"] >= 0
