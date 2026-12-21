from backend.tests.sign_in import change_settings


def line(description, amount, kind="item", quantity=1):
    return {
        "description": description,
        "amount": amount,
        "quantity": quantity,
        "kind": kind,
        "nights": 0,
        "hours": 0,
    }


def calculate(client, benefit, lines, paid_by_others=0.0, policy_id="POL-2001"):
    return client.post(
        f"/api/policies/{policy_id}/payout",
        json={"benefit": benefit, "lines": lines, "paid_by_others": paid_by_others},
    )


def test_a_payout_is_the_lines_less_what_others_paid_and_the_deductible(client):
    lines = [
        line("Hard-shell suitcase", 239.99),
        line("Three T-shirts", 74.97, quantity=3),
    ]
    response = calculate(client, "baggage", lines, paid_by_others=100.0)
    assert response.status_code == 200
    assert response.json() == {
        "calculation": [
            {"step": "Hard-shell suitcase", "amount": 239.99},
            {"step": "Three T-shirts", "amount": 74.97},
            {"step": "Less what others have paid or refunded", "amount": -100.0},
            {"step": "Less the deductible", "amount": -50.0},
        ],
        "payout": 164.96,
        "needs_sign_off": False,
    }


def test_an_item_is_limited_to_the_per_item_limit(client):
    result = calculate(client, "baggage", [line("Leather jacket", 400.0)]).json()
    assert result["calculation"][0] == {
        "step": "Leather jacket, limited to $300.00",
        "amount": 300.0,
    }
    assert result["payout"] == 250.0


def test_a_payout_over_the_limit_needs_a_sign_off(client):
    bill = [line("Hospital bill", 1200.0, kind="expense")]
    over = calculate(client, "emergency_medical", bill).json()
    assert over["payout"] == 1150.0
    assert over["needs_sign_off"] is True
    bill = [line("Hospital bill", 1050.0, kind="expense")]
    within = calculate(client, "emergency_medical", bill).json()
    assert within["payout"] == 1000.0
    assert within["needs_sign_off"] is False


def test_the_sign_off_follows_the_limit_in_our_settings(client):
    assert change_settings(client, approval_limit=2000.0).status_code == 200
    bill = [line("Hospital bill", 1200.0, kind="expense")]
    result = calculate(client, "emergency_medical", bill).json()
    assert result["payout"] == 1150.0
    assert result["needs_sign_off"] is False


def test_the_limit_starts_from_our_company_record(client):
    assert client.get("/api/settings").json()["values"]["approval_limit"] == 1000.0


def test_a_trip_cancellation_is_capped_at_the_trip_cost(client):
    lines = [line("Prepaid tour", 4000.0, kind="expense")]
    result = calculate(client, "trip_cancellation", lines).json()
    assert result["payout"] == 3100.0
    assert result["calculation"][-1]["step"] == (
        "Less the amount over the maximum of $3,100"
    )


def test_cash_hotels_and_meals_have_limits_of_their_own(client):
    lines = [
        line("Cash", 80.0, kind="cash"),
        line("More cash", 60.0, kind="cash"),
        line("Phone", 900.0, kind="electronics"),
        {**line("Hotel", 900.0, kind="hotel"), "nights": 2},
        {**line("Meals", 100.0, kind="meals_without_receipts"), "hours": 30},
    ]
    result = calculate(client, "trip_delay", lines).json()
    assert [entry["amount"] for entry in result["calculation"]] == [
        300.0,
        700.0,
        70.0,
        100.0,
        -370.0,
    ]
    assert result["payout"] == 800.0


def test_paid_by_others_above_the_claim_leaves_nothing_to_pay(client):
    result = calculate(
        client, "trip_delay", [line("Taxi", 40.0, kind="expense")], 60.0
    ).json()
    assert result["calculation"][-1] == {
        "step": "Nothing is left to pay",
        "amount": 20.0,
    }
    assert result["payout"] == 0.0


def test_an_unknown_policy_is_not_found(client):
    response = calculate(client, "baggage", [], policy_id="POL-9999")
    assert response.status_code == 404
    assert response.json()["detail"] == "Policy POL-9999 not found"


def test_an_unknown_benefit_or_kind_or_a_missing_quantity_is_invalid(client):
    assert calculate(client, "lottery", []).status_code == 422
    assert calculate(client, "baggage", [line("Sock", 5.0, "sock")]).status_code == 422
    without_quantity = line("Suitcase", 239.99)
    del without_quantity["quantity"]
    assert calculate(client, "baggage", [without_quantity]).status_code == 422
