from datetime import UTC, datetime, timedelta

import pytest

CLAIMS = ["CLM-1001", "CLM-1002", "CLM-1005"]


def create(client, run_id="dispatch-1", claim_ids=CLAIMS, **values):
    body = {
        "run_id": run_id,
        "max_concurrency": 3,
        "model": "openai/gpt-6-luna",
        "reasoning_effort": "low",
        "config_version": 1,
        "claim_ids": claim_ids,
    }
    return client.post("/api/dispatches", json=body | values)


def finish(client, status="finished", run_id="dispatch-1"):
    return client.post(f"/api/runs/{run_id}/finish", json={"status": status})


def latest(client):
    return client.get("/api/dispatches/latest").json()


def start(client, claim_id, thread_id="thread-1"):
    client.post(f"/api/claims/{claim_id}/start", json={"thread_id": thread_id})


def decide(client, claim_id, decision, payout):
    client.post(
        f"/api/claims/{claim_id}/decision",
        json={
            "decision": decision,
            "payout": payout,
            "reasons": "Worked by the dispatch.",
            "policy_section": "Section 3",
        },
    )


def spend(client, claim_id, run_id, cost, seconds):
    """Record a model call, and a stretch of work from 09:00 lasting seconds."""
    started = datetime(2026, 12, 1, 9, 0, tzinfo=UTC)
    client.post(
        f"/api/claims/{claim_id}/model-calls",
        json={
            "run_id": run_id,
            "thread_id": "thread-1",
            "input_tokens": 1000,
            "output_tokens": 100,
            "cost": cost,
        },
    )
    client.post(
        f"/api/claims/{claim_id}/work-times",
        json={
            "run_id": run_id,
            "thread_id": "thread-1",
            "started_at": started.isoformat(),
            "finished_at": (started + timedelta(seconds=seconds)).isoformat(),
        },
    )


def test_there_is_no_dispatch_before_the_first(client):
    assert client.get("/api/dispatches/latest").json() is None


def test_a_dispatch_is_recorded_with_its_settings_and_claims_in_order(client):
    dispatch = create(client).json()
    assert dispatch["run_id"] == "dispatch-1"
    assert dispatch["kind"] == "dispatch"
    assert dispatch["status"] == "running"
    assert dispatch["max_concurrency"] == 3
    assert (dispatch["model"], dispatch["reasoning_effort"]) == (
        "openai/gpt-6-luna",
        "low",
    )
    assert [claim["claim_id"] for claim in dispatch["claims"]] == CLAIMS
    assert dispatch["summary"] is None
    shown = latest(client)
    assert shown == dispatch | {"seconds": shown["seconds"]}


def test_a_run_id_is_used_once(client):
    create(client)
    response = create(client)
    assert response.status_code == 409
    assert response.json()["detail"] == "Run dispatch-1 has already started"


@pytest.mark.parametrize(
    "values",
    [
        {"max_concurrency": 0},
        {"max_concurrency": 26},
        {"reasoning_effort": ""},
        {"model": ""},
        {"config_version": 0},
    ],
)
def test_a_dispatch_needs_valid_settings(client, values):
    assert create(client, **values).status_code == 422


def test_a_dispatch_with_no_claims(client):
    assert create(client, claim_ids=[]).json()["claims"] == []


def test_the_latest_dispatch_is_the_last_created(client):
    create(client, "dispatch-1")
    create(client, "dispatch-2", max_concurrency=25)
    assert latest(client)["run_id"] == "dispatch-2"
    assert latest(client)["max_concurrency"] == 25


def test_finish_ends_a_running_run_once(client):
    create(client)
    run = finish(client).json()
    assert run["status"] == "finished"
    assert run["finished_at"] is not None
    response = finish(client, "stopped")
    assert response.status_code == 409
    assert response.json()["detail"] == "Run dispatch-1 has already ended"
    assert finish(client, "paused").status_code == 422
    assert finish(client, run_id="dispatch-9").status_code == 404


def test_stop_running_runs_stops_only_those_still_running(client):
    create(client, "dispatch-1")
    finish(client, run_id="dispatch-1")
    create(client, "dispatch-2")
    create(client, "dispatch-3")
    assert client.post("/api/runs/stop-running").json() == [
        "dispatch-2",
        "dispatch-3",
    ]
    assert latest(client)["status"] == "stopped"
    assert client.post("/api/runs/stop-running").json() == []
    assert finish(client, run_id="dispatch-1").status_code == 409


def test_each_claim_shows_its_state_cost_and_time_in_this_dispatch_only(client):
    create(client)
    start(client, "CLM-1001")
    decide(client, "CLM-1001", "decline", 0)
    spend(client, "CLM-1001", "dispatch-1", 0.002, 40)
    spend(client, "CLM-1001", "dispatch-1", 0.001, 20)
    spend(client, "CLM-1001", "dispatch-0", 0.5, 300)
    spend(client, "CLM-1001", None, 0.25, 100)
    spend(client, "CLM-1002", "dispatch-1", 0.003, 30)

    first, second, third = latest(client)["claims"]
    assert first["status"] == "decided"
    assert first["decision"] == "decline"
    assert first["customer_name"] == "Maya Patel"
    assert first["cost"] == pytest.approx(0.003)
    assert first["seconds"] == 60
    assert first["started_at"] == "2026-12-01T09:00:00+00:00"
    assert second["status"] == "waiting"
    assert second["cost"] == pytest.approx(0.003)
    assert second["seconds"] == 30
    assert (third["cost"], third["seconds"], third["started_at"]) == (0, 0, None)
    totals = latest(client)
    assert totals["cost"] == pytest.approx(0.006)
    assert totals["agent_seconds"] == 90
    assert totals["seconds"] >= 0


def test_the_summary_is_built_from_the_records_when_the_dispatch_ends(client):
    claims = ["CLM-1001", "CLM-1002", "CLM-1005", "CLM-1008", "CLM-1011", "CLM-1013"]
    create(client, claim_ids=claims)
    for claim_id in claims[:5]:
        start(client, claim_id)
    decide(client, "CLM-1001", "approve", 420.0)
    client.post("/api/claims/CLM-1001/payment", json={"amount": 420.0})
    decide(client, "CLM-1002", "approve", 1150.0)
    decide(client, "CLM-1005", "decline", 0)
    decide(client, "CLM-1008", "refer", 0)
    for attempt in ("thread-1", "thread-2"):
        start(client, "CLM-1013", attempt)
        client.post(
            "/api/claims/CLM-1013/release",
            json={"thread_id": attempt, "problem": "The model failed."},
        )
    assert latest(client)["summary"] is None

    finish(client)
    assert latest(client)["summary"] == {
        "approved": 2,
        "declined": 1,
        "referred": 1,
        "waiting_for_sign_off": [{"claim_id": "CLM-1002", "payout": 1150.0}],
        "left_for_handler": ["CLM-1013"],
        "in_progress": ["CLM-1011"],
    }


def test_a_dispatch_records_its_version_and_needs_one_that_exists(client):
    assert create(client).json()["config_version"] == 1
    response = create(client, "dispatch-2", config_version=2)
    assert response.status_code == 404
    assert response.json()["detail"] == "Version 2 not found"
