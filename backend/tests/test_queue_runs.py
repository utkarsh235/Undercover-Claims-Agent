from contextlib import closing

import pytest
from fastapi import HTTPException

from backend.db import connect
from backend.runs import end_run, open_run


@pytest.fixture
def run_id():
    with closing(connect()) as db:
        return open_run(db, 2).run_id


def take(client, run_id, claim_id):
    return client.post(f"/api/runs/{run_id}/claims", json={"claim_id": claim_id})


def waiting_ids(client, run_id):
    claims = client.get(f"/api/runs/{run_id}/waiting-claims").json()
    return [c["claim_id"] for c in claims]


def fail_a_try(client, claim_id, thread_id):
    client.post(f"/api/claims/{claim_id}/start", json={"thread_id": thread_id})
    body = {"thread_id": thread_id, "problem": "The agent stopped"}
    client.post(f"/api/claims/{claim_id}/release", json=body)


def test_a_new_run(client, run_id):
    run = client.get(f"/api/runs/{run_id}").json()
    assert run["status"] == "running"
    assert run["max_claims"] == 2
    assert run["started_at"]
    assert run["finished_at"] is None
    assert run["todos"] == []
    assert run["claim_ids"] == []
    assert run["summary"] is None


def test_waiting_claims_are_listed_oldest_first(client, run_id):
    claims = client.get(f"/api/runs/{run_id}/waiting-claims").json()
    assert len(claims) == 25
    dates = [c["submitted_on"] for c in claims]
    assert dates == sorted(dates)
    assert claims[0]["claim_id"] == "CLM-1001"
    assert all(c["attempts"] == 0 for c in claims)


def test_a_run_takes_claims_up_to_its_cap(client, run_id):
    assert take(client, run_id, "CLM-1001").status_code == 200
    run = take(client, run_id, "CLM-1002").json()
    assert run["claim_ids"] == ["CLM-1001", "CLM-1002"]
    response = take(client, run_id, "CLM-1003")
    assert response.status_code == 409
    assert response.json()["detail"] == "This run has reached its cap of 2 claims"
    assert client.get("/api/claims/CLM-1003").json()["status"] == "waiting"


def test_at_its_cap_a_run_can_only_retry_its_own_claims(client, run_id):
    take(client, run_id, "CLM-1001")
    client.post("/api/claims/CLM-1001/start", json={"thread_id": "t-0"})
    take(client, run_id, "CLM-1002")
    fail_a_try(client, "CLM-1002", "t-1")
    assert waiting_ids(client, run_id) == ["CLM-1002"]
    assert take(client, run_id, "CLM-1002").json()["claim_ids"] == [
        "CLM-1001",
        "CLM-1002",
    ]
    client.post("/api/claims/CLM-1002/start", json={"thread_id": "t-2"})
    assert waiting_ids(client, run_id) == []


def test_a_cap_of_one(client):
    with closing(connect()) as db:
        run_id = open_run(db, 1).run_id
    take(client, run_id, "CLM-1001")
    response = take(client, run_id, "CLM-1002")
    assert response.json()["detail"] == "This run has reached its cap of 1 claim"


def test_take_claim_refusals(client, run_id):
    client.post("/api/claims/CLM-1001/start", json={"thread_id": "t-1"})
    response = take(client, run_id, "CLM-1001")
    assert response.status_code == 409
    assert response.json()["detail"] == "Claim CLM-1001 is not waiting"
    assert take(client, run_id, "CLM-9999").status_code == 404
    assert take(client, "no-such-run", "CLM-1002").status_code == 404
    with closing(connect()) as db:
        end_run(db, run_id, "finished", "Done.")
    response = take(client, run_id, "CLM-1002")
    assert response.status_code == 409
    assert response.json()["detail"] == f"Run {run_id} is not running"


def test_the_to_do_list_is_replaced(client, run_id):
    todos = [
        {"content": "Work CLM-1001", "status": "in_progress"},
        {"content": "Work CLM-1002", "status": "to_do"},
    ]
    client.post(f"/api/runs/{run_id}/todos", json={"todos": todos})
    todos = [
        {"content": "Work CLM-1001", "status": "done"},
        {"content": "Work CLM-1002", "status": "left_for_handler"},
        {"content": "Write the summary", "status": "to_do"},
    ]
    run = client.post(f"/api/runs/{run_id}/todos", json={"todos": todos}).json()
    assert run["todos"] == todos
    assert client.get(f"/api/runs/{run_id}").json()["todos"] == todos


@pytest.mark.parametrize(
    "todo",
    [
        {"content": "Work CLM-1001", "status": "maybe"},
        {"content": " ", "status": "done"},
    ],
)
def test_bad_to_do_items_are_refused(client, run_id, todo):
    response = client.post(f"/api/runs/{run_id}/todos", json={"todos": [todo]})
    assert response.status_code == 422


def test_ending_a_run(client, run_id):
    with closing(connect()) as db:
        end_run(db, run_id, "finished", "Worked two claims.")
        end_run(db, run_id, "failed", "Too late.")
    run = client.get(f"/api/runs/{run_id}").json()
    assert run["status"] == "finished"
    assert run["summary"] == "Worked two claims."
    assert run["finished_at"]
    assert client.get(f"/api/runs/{run_id}/waiting-claims").json() == []
    response = client.post(f"/api/runs/{run_id}/todos", json={"todos": []})
    assert response.status_code == 409


def test_a_failed_run(client, run_id):
    with closing(connect()) as db:
        end_run(db, run_id, "failed", "The run stopped with an error (x)")
    run = client.get(f"/api/runs/{run_id}").json()
    assert run["status"] == "failed"
    assert run["summary"] == "The run stopped with an error (x)"


def test_runs_are_listed_newest_first(client):
    assert client.get("/api/runs").json() == []
    with closing(connect()) as db:
        first = open_run(db, 1).run_id
        end_run(db, first, "finished", "Done.")
        second = open_run(db, 3).run_id
    assert [r["run_id"] for r in client.get("/api/runs").json()] == [second, first]
    assert client.get("/api/runs/no-such-run").status_code == 404


def test_only_one_run_is_open_at_a_time(client, run_id):
    with closing(connect()) as db, pytest.raises(HTTPException) as refused:
        open_run(db, 1)
    assert refused.value.status_code == 409
    assert [r["run_id"] for r in client.get("/api/runs").json()] == [run_id]
