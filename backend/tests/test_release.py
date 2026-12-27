import pytest


def start(client, claim_id, thread_id):
    response = client.post(
        f"/api/claims/{claim_id}/start", json={"thread_id": thread_id}
    )
    assert response.status_code == 200
    return response.json()


def release(client, claim_id, thread_id, problem="The agent stopped"):
    body = {"thread_id": thread_id, "problem": problem}
    response = client.post(f"/api/claims/{claim_id}/release", json=body)
    assert response.status_code == 200
    return response.json()


def notices(client, claim_id):
    steps = client.get(f"/api/claims/{claim_id}/steps").json()
    return [s["content"] for s in steps if s["kind"] == "notice"]


def test_start_counts_the_tries(client):
    assert client.get("/api/claims/CLM-1001").json()["attempts"] == 0
    assert start(client, "CLM-1001", "t-1")["attempts"] == 1
    claims = {c["claim_id"]: c for c in client.get("/api/claims").json()}
    assert claims["CLM-1001"]["attempts"] == 1
    assert claims["CLM-1002"]["attempts"] == 0


def test_a_first_failure_goes_back_in_the_queue(client):
    start(client, "CLM-1001", "t-1")
    state = release(client, "CLM-1001", "t-1", "The agent stopped with an error (x)")
    assert state["status"] == "waiting"
    assert state["attempts"] == 1
    assert notices(client, "CLM-1001") == [
        "The agent stopped with an error (x), "
        "so the claim is back in the queue for another try."
    ]


def test_a_second_failure_is_left_for_a_handler(client):
    start(client, "CLM-1001", "t-1")
    release(client, "CLM-1001", "t-1")
    start(client, "CLM-1001", "t-2")
    state = release(client, "CLM-1001", "t-2", "The agent finished without a decision")
    assert state["status"] == "left_for_handler"
    assert state["attempts"] == 2
    assert notices(client, "CLM-1001")[-1] == (
        "The agent finished without a decision. "
        "That was its second try, so the claim is left for a handler."
    )


def test_a_claim_left_for_a_handler_is_not_worked_again(client):
    for thread_id in ("t-1", "t-2"):
        start(client, "CLM-1001", thread_id)
        release(client, "CLM-1001", thread_id)
    response = client.post("/api/claims/CLM-1001/start", json={"thread_id": "t-3"})
    assert response.status_code == 409
    decision = {
        "decision": "decline",
        "payout": 0,
        "reason": "Not covered.",
        "policy_section": "Section 9",
    }
    response = client.post("/api/claims/CLM-1001/decision", json=decision)
    assert response.status_code == 409
    assert client.post("/api/claims/CLM-1001/runs").status_code == 409


@pytest.mark.parametrize("case", ["waiting", "decided", "other thread"])
def test_release_leaves_other_claims_alone(client, case):
    if case != "waiting":
        start(client, "CLM-1001", "t-1")
    if case == "decided":
        decision = {
            "decision": "decline",
            "payout": 0,
            "reason": "Not covered.",
            "policy_section": "Section 9",
        }
        client.post("/api/claims/CLM-1001/decision", json=decision)
    before = client.get("/api/claims/CLM-1001").json()
    thread_id = "t-other" if case == "other thread" else "t-1"
    assert release(client, "CLM-1001", thread_id) == {
        k: before[k]
        for k in (
            "claim_id",
            "status",
            "thread_id",
            "attempts",
            "decision",
            "sign_off",
            "payment",
        )
    }
    assert notices(client, "CLM-1001") == []


def test_release_needs_a_known_claim_and_a_problem(client):
    body = {"thread_id": "t-1", "problem": "x"}
    assert client.post("/api/claims/CLM-9999/release", json=body).status_code == 404
    body = {"thread_id": "t-1", "problem": ""}
    assert client.post("/api/claims/CLM-1001/release", json=body).status_code == 422
