def test_list_claims(client):
    claims = client.get("/api/claims").json()
    assert len(claims) == 25
    assert claims[0] == {
        "claim_id": "CLM-1001",
        "customer_name": "Maya Patel",
        "claim_type": "trip_delay",
        "summary": "Flight home canceled by the airline, rebooked the next morning",
        "amount_claimed": 420.0,
        "submitted_on": "2026-06-24",
        "status": "waiting",
        "attempts": 0,
        "decision": None,
        "payout": None,
    }


def test_get_claim(client):
    claim = client.get("/api/claims/CLM-1001").json()
    assert claim["story"].startswith("My flight home from Rome")
    assert len(claim["items"]) == 3
    assert len(claim["documents"]) == 4
    assert claim["customer_name"] == "Maya Patel"
    assert claim["status"] == "waiting"
    assert claim["decision"] is None
    assert claim["sign_off"] is None
    assert claim["payment"] is None


def test_unknown_ids_are_not_found(client):
    assert client.get("/api/claims/CLM-9999").status_code == 404
    assert client.get("/api/claims/CLM-9999/steps").status_code == 404
    assert client.get("/api/policies/POL-9999").status_code == 404
    assert client.get("/api/customers/CUS-9999/claims").status_code == 404


def test_list_claim_steps_starts_empty(client):
    assert client.get("/api/claims/CLM-1001/steps").json() == []


def test_get_policy(client):
    policy = client.get("/api/policies/POL-2001").json()
    assert policy["plan"] == "premium"
    assert policy["trip"] == {
        "destination": "Rome, Italy",
        "departs_on": "2026-06-10",
        "returns_on": "2026-06-18",
        "trip_cost": 3100.0,
    }
    assert policy["travelers"] == ["Maya Patel"]


def test_customer_claims_have_no_contact_details(client):
    response = client.get("/api/customers/CUS-3001/claims")
    claims = response.json()
    assert [c["claim_id"] for c in claims] == ["CLM-0412"]
    for detail in ("maya.patel@example.com", "555 0143", "1988-03-14", "Wayne"):
        assert detail not in response.text


def test_list_handlers(client):
    assert client.get("/api/handlers").json() == [
        {
            "handler_id": "HND-01",
            "name": "Dana Whitfield",
            "role": "Senior Claims Handler",
        },
        {"handler_id": "HND-02", "name": "Marcus Oyelaran", "role": "Claims Handler"},
        {"handler_id": "HND-03", "name": "Priya Raman", "role": "Claims Handler"},
    ]


def test_policy_wording(client):
    text = client.get("/api/policy-wording").json()["text"]
    assert text.startswith("# UnderCover Travel Insurance: Policy Wording")


def test_agent_instructions(client):
    instructions = client.get("/api/agent/instructions").json()
    assert instructions["queue"].startswith("# Running the queue")
    assert instructions["claim"].startswith("# Working a claim")
