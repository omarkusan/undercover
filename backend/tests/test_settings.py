import pytest

from backend import settings
from backend.tests.sign_in import as_handler, change_settings
from backend.tests.test_workflow import decide, pay, sign_off, start

LAB = {
    "approval_limit": 1000.0,
    "objectives": {"accuracy": 0.6, "grade": 1.0},
    "noise": {
        "accuracy": 0.1,
        "grade": 0.15,
        "cost_per_claim": 0.15,
        "seconds_per_claim": 0.15,
    },
    "tolerance": {
        "accuracy": 0.1,
        "grade": 0.15,
        "cost_per_claim": 1.0,
        "seconds_per_claim": 0.25,
    },
    "round_spending_limit": 0.5,
    "round_claim_agents": 25,
}


def test_the_settings_start_with_the_lab_s_values(client):
    found = client.get("/api/settings").json()
    assert found["values"] == LAB
    assert found["changes"] == dict.fromkeys(LAB)


def test_a_change_records_who_made_it_and_when(client):
    response = change_settings(client, round_spending_limit=0.75)
    assert response.status_code == 200
    found = response.json()
    assert found["values"]["round_spending_limit"] == 0.75
    change = found["changes"]["round_spending_limit"]
    assert change["changed_by"] == "Dana Whitfield"
    assert change["changed_at"]
    assert found["changes"]["approval_limit"] is None


def test_only_a_senior_handler_changes_a_setting(client):
    values = LAB | {"approval_limit": 5000.0}
    assert client.put("/api/settings", json=values).status_code == 401
    expired = as_handler(expires_in=-60)
    assert client.put("/api/settings", json=values, headers=expired).status_code == 401
    refused = change_settings(client, "marcus", approval_limit=5000.0)
    assert refused.status_code == 403
    assert refused.json()["detail"] == (
        "Only a handler who can sign off payouts over the limit can change a"
        " setting, and Marcus Oyelaran can't."
    )
    assert client.get("/api/settings").json()["values"] == LAB


@pytest.mark.parametrize(
    "changes",
    [
        {"round_claim_agents": 26},
        {"round_claim_agents": 0},
        {"approval_limit": 0},
        {"objectives": {"accuracy": 1.5, "grade": 1.0}},
        {"objectives": {"accuracy": 0.6}},
    ],
)
def test_a_setting_must_be_valid(client, changes):
    assert change_settings(client, **changes).status_code == 422
    assert client.get("/api/settings").json()["values"] == LAB


def test_a_new_approval_limit_applies_to_the_decisions_after_it(client, pick_ups):
    start(client, "CLM-1001")
    decide(client, payout=1250.0, claim_id="CLM-1001")
    change_settings(client, approval_limit=1500.0)
    start(client, "CLM-1003")
    straight_through = decide(client, payout=1250.0, claim_id="CLM-1003").json()
    assert straight_through["status"] == "in_progress"
    assert straight_through["approval_limit"] == 1500.0
    assert pay(client, 1250.0, claim_id="CLM-1003").json()["status"] == "decided"

    held = pay(client, 1250.0, claim_id="CLM-1001")
    assert held.status_code == 409
    assert (
        "A payment over $1,000.00 needs a handler's sign-off" in (held.json()["detail"])
    )
    refused = sign_off(client, "marcus", claim_id="CLM-1001")
    assert refused.json()["detail"] == (
        "Marcus Oyelaran can't sign off payouts over $1,000.00"
    )


def test_the_models_allowed_come_from_our_file(client, monkeypatch):
    monkeypatch.delenv("MODEL_NAME", raising=False)
    models = client.get("/api/settings").json()["models_allowed"]
    assert [model["model"] for model in models] == [
        "openai/gpt-6-luna",
        "google/gemini-3.5-flash-lite",
        "deepseek/deepseek-v4.1-flash",
    ]
    assert models[0]["reasoning_efforts"] == ["none", "low", "medium"]
    assert models[0]["price_per_million_tokens"] == {"input": 0.1, "output": 0.5}
    assert settings.allows("openai/gpt-6-luna", "medium")
    assert not settings.allows("openai/gpt-6-luna", "high")
    assert not settings.allows("openai/gpt-7", "low")


def test_with_a_model_name_set_it_is_the_only_model_allowed_and_free(
    client, monkeypatch
):
    monkeypatch.setenv("MODEL_NAME", "openrouter/free")
    assert client.get("/api/settings").json()["models_allowed"] == [
        {
            "model": "openrouter/free",
            "name": "openrouter/free",
            "reasoning_efforts": ["default"],
            "price_per_million_tokens": {"input": 0.0, "output": 0.0},
        }
    ]
    assert settings.allows("openrouter/free", "default")
    assert not settings.allows("openai/gpt-6-luna", "low")
