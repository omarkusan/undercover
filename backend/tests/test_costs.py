import pytest


def model_call(
    client, run_id: str | None = "dispatch-1", claim_id="CLM-1001", **values
):
    body = {
        "run_id": run_id,
        "thread_id": "thread-1",
        "input_tokens": 1200,
        "output_tokens": 85,
        "cost": 0.00042,
    }
    return client.post(f"/api/claims/{claim_id}/model-calls", json=body | values)


def work_time(client, run_id: str | None = "dispatch-1", claim_id="CLM-1001", **values):
    body = {
        "run_id": run_id,
        "thread_id": "thread-1",
        "started_at": "2026-11-30T09:00:00+00:00",
        "finished_at": "2026-11-30T09:00:42.500000+00:00",
    }
    return client.post(f"/api/claims/{claim_id}/work-times", json=body | values)


def test_a_model_call_is_recorded_with_its_run_tokens_and_cost(client):
    call = model_call(client).json()
    assert call["claim_id"] == "CLM-1001"
    assert call["run_id"] == "dispatch-1"
    assert call["thread_id"] == "thread-1"
    assert (call["input_tokens"], call["output_tokens"]) == (1200, 85)
    assert call["cost"] == 0.00042
    assert call["created_at"]


def test_a_model_call_with_no_run(client):
    assert model_call(client, run_id=None).json()["run_id"] is None


def test_a_work_time_is_recorded_with_its_run_and_seconds(client):
    work = work_time(client).json()
    assert work["run_id"] == "dispatch-1"
    assert work["started_at"] == "2026-11-30T09:00:00+00:00"
    assert work["finished_at"] == "2026-11-30T09:00:42.500000+00:00"
    assert work["seconds"] == 42.5
    assert work_time(client, run_id=None).json()["run_id"] is None


def test_an_unknown_claim(client):
    assert model_call(client, claim_id="CLM-9999").status_code == 404
    assert work_time(client, claim_id="CLM-9999").status_code == 404


@pytest.mark.parametrize(
    "values", [{"input_tokens": -1}, {"output_tokens": -1}, {"cost": -0.01}]
)
def test_tokens_and_cost_are_never_negative(client, values):
    assert model_call(client, **values).status_code == 422


def test_a_stretch_of_work_finishes_after_it_starts(client):
    response = work_time(client, finished_at="2026-11-30T08:59:59+00:00")
    assert response.status_code == 422
    naive = work_time(client, started_at="2026-11-30T09:00:00")
    assert naive.status_code == 422


def test_the_run_is_required_even_though_it_may_be_none(client):
    body = {"thread_id": "t", "input_tokens": 1, "output_tokens": 1, "cost": 0}
    response = client.post("/api/claims/CLM-1001/model-calls", json=body)
    assert response.status_code == 422
    schema = client.get("/openapi.json").json()["components"]["schemas"]
    for name in ("ModelCall", "WorkTime"):
        assert "run_id" in schema[name]["required"]
        assert {"type": "null"} in schema[name]["properties"]["run_id"]["anyOf"]
