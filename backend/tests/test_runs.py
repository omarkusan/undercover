def start(client, run_id="run-1", max_claims=5):
    return client.post("/api/runs", json={"run_id": run_id, "max_claims": max_claims})


def todos(client, items, run_id="run-1"):
    return client.put(f"/api/runs/{run_id}/todos", json={"todos": items})


def finish(client, status="finished", summary="Worked 5 claims.", run_id="run-1"):
    return client.post(
        f"/api/runs/{run_id}/finish", json={"status": status, "summary": summary}
    )


ITEMS = [
    {"text": "Work CLM-1001: trip delay, $420.00", "status": "done"},
    {"text": "Work CLM-1008: trip cancellation, $2,440.00", "status": "in_progress"},
    {"text": "Check for missed claims", "status": "to_do"},
    {"text": "Work CLM-1011: baggage, $1,950.00", "status": "left_for_handler"},
]


def test_there_is_no_run_before_the_first(client):
    assert client.get("/api/runs/latest").json() is None


def test_a_run_starts_with_an_empty_to_do_list(client):
    run = start(client).json()
    assert run["run_id"] == "run-1"
    assert run["max_claims"] == 5
    assert run["status"] == "running"
    assert run["todos"] == []
    assert run["summary"] is None
    assert client.get("/api/runs/latest").json() == run


def test_the_latest_run_is_the_last_started(client):
    start(client, "run-1")
    start(client, "run-2", max_claims=2)
    assert client.get("/api/runs/latest").json()["run_id"] == "run-2"


def test_a_run_id_is_used_once(client):
    start(client)
    assert start(client).status_code == 409


def test_a_run_needs_a_cap_of_at_least_one(client):
    assert start(client, max_claims=0).status_code == 422


def test_the_to_do_list_is_replaced_and_stored(client):
    start(client)
    todos(client, [{"text": "Work CLM-1001", "status": "to_do"}])
    assert todos(client, ITEMS).json()["todos"] == ITEMS
    assert client.get("/api/runs/latest").json()["todos"] == ITEMS


def test_a_to_do_needs_a_known_status(client):
    start(client)
    response = todos(client, [{"text": "Work CLM-1001", "status": "maybe"}])
    assert response.status_code == 422


def test_a_finished_run_keeps_its_summary_and_list(client):
    start(client)
    todos(client, ITEMS)
    run = finish(client).json()
    assert run["status"] == "finished"
    assert run["summary"] == "Worked 5 claims."
    assert run["finished_at"] is not None
    response = todos(client, [])
    assert response.status_code == 409
    assert response.json()["detail"] == (
        "Run run-1 has ended, so its to-do list can't change"
    )
    assert finish(client).status_code == 409
    assert client.get("/api/runs/latest").json()["todos"] == ITEMS


def test_a_run_can_be_recorded_as_stopped(client):
    start(client)
    run = finish(client, "stopped", "The run stopped: TimeoutError").json()
    assert run["status"] == "stopped"
    assert finish(client, "paused", "No.", run_id="run-1").status_code == 422


def test_an_unknown_run(client):
    assert todos(client, [], run_id="run-9").status_code == 404
    assert finish(client, run_id="run-9").status_code == 404


def test_the_instructions_are_for_the_queue_then_the_claim(client):
    parts = client.get("/api/instructions").json()
    assert [(part["name"], part["title"]) for part in parts] == [
        ("queue", "Running the queue"),
        ("claim", "Working a claim"),
    ]
    assert parts[0]["text"].startswith("# The UnderCover Agent: running the queue")
    assert "- Section" not in parts[0]["text"]
