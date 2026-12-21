from sqlalchemy import insert

from backend import db, versions

LAB_RECIPE_START = "1. Call read_results to see how the current version is doing"


def add_version(
    number, instructions, model="openai/gpt-6-luna", kept=None, based_on=None
):
    with db.engine().begin() as connection:
        connection.execute(
            insert(db.config_versions).values(
                number=number,
                instructions=instructions,
                model=model,
                reasoning_effort="low",
                reason="A rule for each mistake.",
                proposed_by="the improver",
                approved_by="HND-01",
                created_at="2026-12-20T10:00:00+00:00",
                round_id="round-1",
                kept=kept,
                based_on=based_on or number - 1,
            )
        )


def test_seeding_makes_version_1_of_the_configuration_and_the_recipe(client):
    [first] = client.get("/api/configuration/versions").json()
    assert first["number"] == 1
    assert first["current"] is True
    assert (first["model"], first["reasoning_effort"]) == ("openai/gpt-6-luna", "low")
    assert first["instructions"] == (db.INSTRUCTIONS / "claim.md").read_text()
    assert first["proposed_by"] == "the claims team"
    assert first["approved_by"] is None
    assert first["scores"] == {"evaluation": None, "held_out": None}
    assert first["before"] is None
    assert first["diff"] == []
    [recipe] = client.get("/api/recipes").json()
    assert recipe["number"] == 1
    assert recipe["current"] is True
    assert recipe["recipe"].startswith(LAB_RECIPE_START)
    assert "call propose_recipe" in recipe["recipe"]


def test_the_current_version_is_the_newest_kept(client):
    add_version(2, "Try this.", kept=False)
    add_version(3, "Try that.", kept=True)
    add_version(4, "Being tried.", kept=None)
    listed = client.get("/api/configuration/versions").json()
    assert [(v["number"], v["current"]) for v in listed] == [
        (4, False),
        (3, True),
        (2, False),
        (1, False),
    ]
    assert client.get("/api/configuration/current/agent").json()["number"] == 3
    assert listed[1]["approved_by"] == "Dana Whitfield"
    assert listed[1]["before"] == {
        "number": 2,
        "model": "openai/gpt-6-luna",
        "reasoning_effort": "low",
    }


def test_the_claim_agent_s_version_holds_no_scores(client):
    version = client.get("/api/configuration/versions/1/agent").json()
    assert set(version) == {"number", "model", "reasoning_effort", "instructions"}
    current = client.get("/api/configuration/current/agent").json()
    assert current == version
    response = client.get("/api/configuration/versions/9/agent")
    assert response.status_code == 404
    assert response.json()["detail"] == "Version 9 not found"


def test_a_diff_shows_the_changed_lines_with_some_around_them():
    old = "\n".join(f"line {n}" for n in range(1, 21))
    new = old.replace("line 10", "line ten") + "\nline 21"
    lines = versions.diff(old, new)
    assert lines[0] == {"kind": "gap", "lines": 6}
    changed = [line for line in lines if line["kind"] in {"added", "removed"}]
    assert changed == [
        {"kind": "removed", "old": 10, "new": None, "text": "line 10"},
        {"kind": "added", "old": None, "new": 10, "text": "line ten"},
        {"kind": "added", "old": None, "new": 21, "text": "line 21"},
    ]
    assert {"kind": "gap", "lines": 4} in lines
    assert [line["old"] for line in lines if line["kind"] == "same"] == [
        *range(7, 10),
        *range(11, 14),
        *range(18, 21),
    ]
    assert versions.diff(old, old) == []


def test_a_diff_ends_with_a_gap_when_the_end_is_unchanged():
    old = "\n".join(f"line {n}" for n in range(1, 11))
    lines = versions.diff(old, "line zero\n" + old)
    assert lines[0] == {"kind": "added", "old": None, "new": 1, "text": "line zero"}
    assert lines[-1] == {"kind": "gap", "lines": 7}


def test_each_version_has_its_diff_from_the_one_before(client):
    first = (db.INSTRUCTIONS / "claim.md").read_text()
    add_version(2, first + "Never approve a claim without its receipts.\n")
    newest = client.get("/api/configuration/versions").json()[0]
    assert [line for line in newest["diff"] if line["kind"] == "added"] == [
        {
            "kind": "added",
            "old": None,
            "new": len(first.splitlines()) + 1,
            "text": "Never approve a claim without its receipts.",
        }
    ]
