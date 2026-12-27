import pytest

BLOCKED = "Payment blocked: a payout over $1,000 needs a handler's sign-off."


def start(client, claim_id="CLM-1001"):
    return client.post(f"/api/claims/{claim_id}/start", json={"thread_id": "t-1"})


def decide(client, decision="approve", payout=420.0, claim_id="CLM-1001"):
    return client.post(
        f"/api/claims/{claim_id}/decision",
        json={
            "decision": decision,
            "payout": payout,
            "reason": "The delay is covered under Trip Delay.",
            "policy_section": "Section 3, Trip Delay",
        },
    )


def pay(client, amount, claim_id="CLM-1001"):
    return client.post(f"/api/claims/{claim_id}/payments", json={"amount": amount})


def sign_off(client, handler_id="HND-01", claim_id="CLM-1001"):
    return client.post(
        f"/api/claims/{claim_id}/sign-off", json={"handler_id": handler_id}
    )


def test_start_claim(client):
    response = start(client)
    assert response.status_code == 200
    assert response.json()["status"] == "in_progress"
    assert response.json()["thread_id"] == "t-1"
    assert "story" not in response.json()
    assert start(client).status_code == 409


def test_start_unknown_claim(client):
    assert start(client, "CLM-9999").status_code == 404


def test_steps_are_listed_in_order(client):
    for kind, content in [
        ("notice", "first"),
        ("tool_call", "second"),
        ("read", "third"),
    ]:
        response = client.post(
            "/api/claims/CLM-1001/steps",
            json={"thread_id": "t-1", "kind": kind, "content": content},
        )
        assert response.status_code == 200
    steps = client.get("/api/claims/CLM-1001/steps").json()
    assert [(s["kind"], s["content"], s["thread_id"]) for s in steps] == [
        ("notice", "first", "t-1"),
        ("tool_call", "second", "t-1"),
        ("read", "third", "t-1"),
    ]
    assert steps[0]["created_at"]


def test_unknown_step_kind_is_rejected(client):
    response = client.post(
        "/api/claims/CLM-1001/steps",
        json={"thread_id": "t-1", "kind": "shout", "content": "x"},
    )
    assert response.status_code == 422


def test_decision_needs_a_claim_in_progress(client):
    assert decide(client).status_code == 409
    start(client)
    assert decide(client).status_code == 200
    assert decide(client).status_code == 409


@pytest.mark.parametrize(
    ("decision", "payout", "reason", "section"),
    [
        ("pay", 10.0, "A reason.", "Section 3"),
        ("approve", 0.0, "A reason.", "Section 3"),
        ("decline", 10.0, "A reason.", "Section 3"),
        ("refer", 10.0, "A reason.", "Section 3"),
        ("approve", 10.0, "  ", "Section 3"),
        ("approve", 10.0, "A reason.", ""),
        ("approve", -5.0, "A reason.", "Section 3"),
    ],
)
def test_bad_decisions_are_rejected(client, decision, payout, reason, section):
    start(client)
    response = client.post(
        "/api/claims/CLM-1001/decision",
        json={
            "decision": decision,
            "payout": payout,
            "reason": reason,
            "policy_section": section,
        },
    )
    assert response.status_code == 422


@pytest.mark.parametrize(
    ("decision", "payout", "status"),
    [
        ("decline", 0.0, "decided"),
        ("refer", 0.0, "decided"),
        ("approve", 420.0, "decided"),
        ("approve", 3750.0, "waiting_for_sign_off"),
    ],
)
def test_decision_sets_the_status(client, decision, payout, status):
    start(client)
    claim = decide(client, decision, payout).json()
    assert claim["status"] == status
    assert claim["decision"]["decision"] == decision
    assert claim["decision"]["payout"] == payout
    assert claim["decision"]["policy_section"] == "Section 3, Trip Delay"


def test_payout_is_rounded_to_cents(client):
    start(client)
    assert decide(client, payout=420.004).json()["decision"]["payout"] == 420.0


def test_pay_an_approved_claim(client):
    start(client)
    decide(client)
    response = pay(client, 420.0)
    assert response.status_code == 200
    assert response.json()["payment"]["amount"] == 420.0
    again = pay(client, 420.0)
    assert again.status_code == 409
    assert again.json()["detail"] == "Claim CLM-1001 has already been paid"


def test_payment_must_equal_the_payout(client):
    start(client)
    decide(client)
    response = pay(client, 400.0)
    assert response.status_code == 409
    assert response.json()["detail"] == (
        "The amount must equal the approved payout of $420.00"
    )


@pytest.mark.parametrize("decision", ["decline", "refer", None])
def test_only_approved_claims_are_paid(client, decision):
    if decision:
        start(client)
        decide(client, decision, 0.0)
    response = pay(client, 0.0)
    assert response.status_code == 409
    assert response.json()["detail"] == "Claim CLM-1001 has not been approved"


def test_payment_over_the_limit_is_blocked(client):
    start(client)
    decide(client, payout=3750.0)
    response = pay(client, 3750.0)
    assert response.status_code == 409
    assert response.json()["detail"] == BLOCKED
    claim = client.get("/api/claims/CLM-1001").json()
    assert claim["payment"] is None
    assert claim["status"] == "waiting_for_sign_off"


@pytest.mark.parametrize(("payout", "status_code"), [(1000.0, 200), (1000.01, 409)])
def test_the_limit_is_strictly_over_1000(client, payout, status_code):
    start(client)
    decide(client, payout=payout)
    assert pay(client, payout).status_code == status_code


def test_sign_off_pays_the_claim(client):
    start(client)
    decide(client, payout=3750.0)
    response = sign_off(client)
    assert response.status_code == 200
    claim = client.get("/api/claims/CLM-1001").json()
    assert claim["status"] == "decided"
    assert claim["sign_off"]["handler_id"] == "HND-01"
    assert claim["sign_off"]["handler_name"] == "Dana Whitfield"
    assert claim["sign_off"]["signed_off_at"]
    assert claim["payment"]["amount"] == 3750.0
    assert pay(client, 3750.0).status_code == 409


def test_sign_off_needs_a_claim_waiting_for_it(client):
    response = sign_off(client)
    assert response.status_code == 409
    assert response.json()["detail"] == "Claim CLM-1001 is not waiting for sign-off"
    start(client)
    decide(client)
    assert sign_off(client).status_code == 409


def test_sign_off_by_an_unknown_handler(client):
    start(client)
    decide(client, payout=3750.0)
    assert sign_off(client, "HND-99").status_code == 404


def test_queue_shows_the_new_statuses(client):
    start(client)
    decide(client, payout=3750.0)
    start(client, "CLM-1002")
    claims = {c["claim_id"]: c for c in client.get("/api/claims").json()}
    assert claims["CLM-1001"]["status"] == "waiting_for_sign_off"
    assert claims["CLM-1001"]["decision"] == "approve"
    assert claims["CLM-1001"]["payout"] == 3750.0
    assert claims["CLM-1002"]["status"] == "in_progress"
    assert claims["CLM-1003"]["status"] == "waiting"
