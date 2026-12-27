from contextlib import closing

import pytest
from fastapi.testclient import TestClient

from agent import claim_agent, queue_agent
from backend.db import connect
from backend.main import app
from backend.runs import end_run, open_run


@pytest.fixture
def attempts(monkeypatch):
    calls = []
    monkeypatch.setattr(claim_agent, "attempt", lambda *args: calls.append(args))
    return calls


def test_start_agent_run(client, attempts):
    response = client.post("/api/claims/CLM-1001/runs")
    assert response.status_code == 202
    thread_id = response.json()["thread_id"]
    assert thread_id
    assert attempts == [("CLM-1001", thread_id)]


def test_start_agent_run_needs_a_waiting_claim(client, attempts):
    client.post("/api/claims/CLM-1001/start", json={"thread_id": "t-0"})
    assert client.post("/api/claims/CLM-1001/runs").status_code == 409
    assert client.post("/api/claims/CLM-9999/runs").status_code == 404
    assert attempts == []


@pytest.fixture
def queue_runs(monkeypatch):
    calls = []

    def fake(run_id):
        calls.append(run_id)
        return "Worked no claims."

    monkeypatch.setattr(queue_agent, "run", fake)
    return calls


def test_start_queue_run(client, queue_runs):
    response = client.post("/api/runs", json={"max_claims": 5})
    assert response.status_code == 202
    run = response.json()
    assert run["status"] == "running"
    assert run["max_claims"] == 5
    assert queue_runs == [run["run_id"]]
    finished = client.get(f"/api/runs/{run['run_id']}").json()
    assert finished["status"] == "finished"
    assert finished["summary"] == "Worked no claims."
    assert finished["finished_at"]


def test_a_run_needs_a_cap_of_at_least_one(client, queue_runs):
    assert client.post("/api/runs", json={"max_claims": 0}).status_code == 422
    assert queue_runs == []


def test_one_run_at_a_time(client, queue_runs):
    with closing(connect()) as db:
        open_run(db, 2)
    response = client.post("/api/runs", json={"max_claims": 5})
    assert response.status_code == 409
    assert response.json()["detail"] == "A run is already in progress"
    assert queue_runs == []


def test_a_failed_run_is_recorded_and_its_claim_released(client, monkeypatch, caplog):
    def fail(run_id):
        client.post(f"/api/runs/{run_id}/claims", json={"claim_id": "CLM-1001"})
        client.post("/api/claims/CLM-1001/start", json={"thread_id": "t-1"})
        raise RuntimeError("no key")

    monkeypatch.setattr(queue_agent, "run", fail)
    assert client.post("/api/runs", json={"max_claims": 2}).status_code == 202
    run = client.get("/api/runs").json()[0]
    failure = next(r for r in caplog.records if r.levelname == "ERROR")
    assert failure.getMessage() == f"Run {run['run_id']} stopped with an error"
    assert failure.exc_info
    assert run["status"] == "failed"
    assert run["summary"] == "The run stopped with an error (no key)"
    assert client.get("/api/claims/CLM-1001").json()["status"] == "waiting"
    steps = client.get("/api/claims/CLM-1001/steps").json()
    assert steps[-1]["content"] == (
        "The run ended while the agent was working, "
        "so the claim is back in the queue for another try."
    )


def test_a_restart_fails_the_run_and_releases_its_claims(client):
    with closing(connect()) as db:
        run_id = open_run(db, 2).run_id
    client.post(f"/api/runs/{run_id}/claims", json={"claim_id": "CLM-1001"})
    client.post("/api/claims/CLM-1001/start", json={"thread_id": "t-1"})
    client.post("/api/claims/CLM-1002/start", json={"thread_id": "t-2"})
    with TestClient(app) as restarted:
        run = restarted.get(f"/api/runs/{run_id}").json()
        assert run["status"] == "failed"
        assert run["summary"] == "The backend restarted during the run."
        for claim_id in ("CLM-1001", "CLM-1002"):
            record = restarted.get(f"/api/claims/{claim_id}").json()
            assert record["status"] == "waiting"
            assert record["attempts"] == 1
            steps = restarted.get(f"/api/claims/{claim_id}/steps").json()
            assert steps[-1]["content"].startswith(
                "The backend restarted while the agent was working, so the claim"
            )


@pytest.mark.usefixtures("queue_runs")
def test_a_run_can_start_once_the_last_one_has_ended(client):
    with closing(connect()) as db:
        run_id = open_run(db, 2).run_id
        end_run(db, run_id, "finished", "Done.")
    assert client.post("/api/runs", json={"max_claims": 1}).status_code == 202
