from backend import documents


def test_the_contents_list_every_section_and_the_notes_inside():
    assert len(documents.sections("wording")) == 12
    assert len(documents.sections("manual")) == 14
    contents = documents.contents()
    assert "- Section 5: Baggage and Personal Effects\n" in contents
    notes = next(line for line in contents.splitlines() if "Interpretation" in line)
    assert notes.startswith("- Section 7: Interpretation notes (Unattended")
    assert "Wild animals" in notes


def test_a_section_comes_with_its_title_and_text(client):
    section = client.get("/api/documents/wording/sections/5").json()
    assert section["document"] == "wording"
    assert section["section"] == 5
    assert section["title"] == "Policy wording, section 5: Baggage and Personal Effects"
    assert "Belongings left unattended" in section["text"]
    assert "## 6." not in section["text"]


def test_a_manual_section(client):
    section = client.get("/api/documents/manual/sections/9").json()
    assert section["title"] == "Claims manual, section 9: Repeat claims"
    assert "third claim within any 12 month period" in section["text"]


def test_an_unknown_section_or_document(client):
    response = client.get("/api/documents/manual/sections/99")
    assert response.status_code == 404
    assert response.json()["detail"] == "The claims manual has no section 99"
    assert client.get("/api/documents/evals/sections/1").status_code == 422


def test_the_claim_instructions_end_with_the_contents_not_the_documents(client):
    parts = client.get("/api/instructions").json()
    claim = next(part for part in parts if part["name"] == "claim")
    assert claim["title"] == "Working a claim"
    assert claim["text"].startswith("# The UnderCover Agent: working a claim")
    assert claim["text"].endswith(documents.contents())
    assert "We start with the eligible amount of each item" not in claim["text"]
    assert "Worked example 1." not in claim["text"]
