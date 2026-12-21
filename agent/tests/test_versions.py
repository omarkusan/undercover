from agent import dispatcher, main
from agent.tests.stubs import decides, per_claim
from agent.tests.test_evaluations import COPIES, run_status, tiny_scripts
from backend.tests.test_versions import add_version

TRIED = "You decide travel insurance claims. Version 2."


def building(monkeypatch, model):
    """Give each claim agent the stub model, and keep the version it was built from."""
    built = []
    monkeypatch.setattr(
        main, "model", lambda config: built.append(config["number"]) or model
    )
    return built


def test_a_dispatch_uses_the_current_version_and_records_it(client, queue, monkeypatch):
    add_version(2, TRIED, model="google/gemini-3.5-flash-lite", kept=True)
    queue("CLM-1001")
    model = per_claim(CLM_1001=decides("CLM-1001"))
    built = building(monkeypatch, model)
    dispatcher.dispatch("dispatch-1", 1)
    dispatch = client.get("/api/dispatches/latest").json()
    assert dispatch["config_version"] == 2
    assert dispatch["model"] == "google/gemini-3.5-flash-lite"
    assert built == [2]
    assert model.received[0][0].text.startswith(TRIED)


def test_an_evaluation_on_the_scoreboard_uses_the_current_version(client, monkeypatch):
    add_version(2, TRIED, kept=None)
    built = building(monkeypatch, per_claim(**tiny_scripts()))
    dispatcher.evaluate("evaluation-1", 5, "evaluation", tiny=True)
    [listed] = client.get("/api/evaluations").json()
    assert listed["config_version"] == 1
    assert set(built) == {1}


def test_an_evaluation_of_a_version_under_test_uses_that_version(client, monkeypatch):
    add_version(2, TRIED, kept=None)
    model = per_claim(**tiny_scripts())
    built = building(monkeypatch, model)
    dispatcher.evaluate("evaluation-1", 5, "evaluation", tiny=True, version=2)
    [listed] = client.get("/api/evaluations").json()
    assert listed["config_version"] == 2
    assert built == [2] * len(COPIES)
    assert all(messages[0].text.startswith(TRIED) for messages in model.received)
    assert run_status("evaluation-1") == "finished"


def test_with_model_name_set_every_version_runs_on_that_model(
    client, queue, monkeypatch
):
    monkeypatch.setenv("MODEL_NAME", "openrouter/free")
    queue("CLM-1001")
    building(monkeypatch, per_claim(CLM_1001=decides("CLM-1001")))
    dispatcher.dispatch("dispatch-1", 1)
    dispatch = client.get("/api/dispatches/latest").json()
    assert (dispatch["model"], dispatch["reasoning_effort"]) == (
        "openrouter/free",
        "default",
    )
