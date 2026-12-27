from backend.db import DATA


def test_list_documents(client):
    wording, manual = client.get("/api/documents").json()
    assert wording["document_id"] == "policy-wording"
    assert wording["title"] == "Policy wording"
    assert [s["section"] for s in wording["sections"]] == [str(n) for n in range(13)]
    assert manual["document_id"] == "claims-manual"
    assert [s["section"] for s in manual["sections"]] == [str(n) for n in range(15)]
    assert manual["sections"][0] == {"section": "0", "title": "About this document"}
    assert manual["sections"][9] == {"section": "9", "title": "Repeat claims"}
    assert "text" not in manual["sections"][9]


def test_read_a_section(client):
    section = client.get("/api/documents/claims-manual/sections/10").json()
    assert section["document_title"] == "Claims manual"
    assert section["title"] == "Meals without receipts"
    assert section["text"].startswith("## 10. Meals without receipts")
    assert "flat $35 per traveler" in section["text"]
    assert "## 11." not in section["text"]


def test_the_plan_table_is_in_section_1(client):
    text = client.get("/api/documents/policy-wording/sections/1").json()["text"]
    assert "| Per-item limit | $150 | $300 | $500 |" in text


def test_unknown_sections_are_not_found(client):
    assert client.get("/api/documents/claims-manual/sections/99").status_code == 404
    assert client.get("/api/documents/other/sections/1").status_code == 404


def test_the_sections_make_up_the_whole_document(client):
    files = {
        "policy-wording": "policy_wording.md",
        "claims-manual": "claims_manual.md",
    }
    for document in client.get("/api/documents").json():
        document_id = document["document_id"]
        path = f"/api/documents/{document_id}/sections"
        texts = [
            client.get(f"{path}/{s['section']}").json()["text"]
            for s in document["sections"]
        ]
        assert "".join(texts) == (DATA / files[document_id]).read_text("utf-8")


def test_search(client):
    hits = client.get("/api/documents/search", params={"query": "wild animal"}).json()
    found = {(h["document_id"], h["section"]) for h in hits}
    assert ("claims-manual", "7") in found
    note = next(h for h in hits if h["section"] == "7")
    assert note["title"] == "Interpretation notes"
    assert any(line.startswith("**Wild animals.**") for line in note["lines"])
    assert len(note["lines"]) <= 3

    hits = client.get(
        "/api/documents/search", params={"query": "Meals Receipts"}
    ).json()
    assert ("claims-manual", "10") in {(h["document_id"], h["section"]) for h in hits}


def test_search_without_a_match(client):
    params = {"query": "spaceship"}
    assert client.get("/api/documents/search", params=params).json() == []


def test_search_needs_a_query(client):
    assert client.get("/api/documents/search").status_code == 422
    assert client.get("/api/documents/search?query=").status_code == 422
