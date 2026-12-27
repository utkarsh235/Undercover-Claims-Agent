from contextlib import closing

from langchain_core.messages import AIMessage

from agent import queue_agent
from agent.tests.stubs import call, decline, failing, stub
from backend.db import connect
from backend.runs import open_run


def open_queue(max_claims):
    with closing(connect()) as db:
        return open_run(db, max_claims).run_id


def decides(claim_id):
    return stub(decline(claim_id), AIMessage(content="Declined."))


def fails():
    return failing(failures=3)


def scripted(**scripts):
    """Give each claim id its claim agents' models in turn, one per try."""
    models = {claim_id.replace("_", "-"): list(m) for claim_id, m in scripts.items()}
    return lambda claim_id: models[claim_id].pop(0)


def todos(*items):
    return call(
        "write_todos",
        todos=[{"content": content, "status": status} for content, status in items],
    )


def tool_results(llm):
    return [m.text for m in llm.seen[-1] if m.type == "tool"]


def test_a_capped_run_works_its_claims_and_leaves_the_rest(backend):
    run_id = open_queue(2)
    claim_models = {"CLM-1001": decides("CLM-1001"), "CLM-1013": decides("CLM-1013")}
    llm = stub(
        call("list_waiting_claims"),
        todos(("Work CLM-1001", "in_progress"), ("Work CLM-1013", "to_do")),
        call("work_claim", claim_id="CLM-1001"),
        todos(("Work CLM-1001", "done"), ("Work CLM-1013", "in_progress")),
        call("work_claim", claim_id="CLM-1013"),
        call("work_claim", claim_id="CLM-1004"),
        todos(("Work CLM-1001", "done"), ("Work CLM-1013", "done")),
        AIMessage(content="Worked 2 claims: both declined."),
    )
    summary = queue_agent.run(run_id, llm, claim_models.get)
    assert summary == "Worked 2 claims: both declined."

    listed = tool_results(llm)[0]
    assert '"new_claims_left": 2' in listed
    assert listed.count('"claim_id"') == 25
    assert tool_results(llm)[1:] == [
        "Saved.",
        "CLM-1001: decline, payout $0.00.",
        "Saved.",
        "CLM-1013: decline, payout $0.00.",
        "CLM-1004: not started (This run has reached its cap of 2 claims).",
        "Saved.",
    ]

    run = backend.get(f"/api/runs/{run_id}").json()
    assert run["claim_ids"] == ["CLM-1001", "CLM-1013"]
    assert [t["status"] for t in run["todos"]] == ["done", "done"]
    claims = backend.get("/api/claims").json()
    statuses = {c["claim_id"]: c["status"] for c in claims}
    assert statuses["CLM-1001"] == statuses["CLM-1013"] == "decided"
    assert list(statuses.values()).count("waiting") == 23
    assert statuses["CLM-1004"] == "waiting"


def test_each_claim_gets_a_fresh_helper(backend):
    run_id = open_queue(2)
    helpers = {"CLM-1001": decides("CLM-1001"), "CLM-1013": decides("CLM-1013")}
    llm = stub(
        call("work_claim", claim_id="CLM-1001"),
        call("work_claim", claim_id="CLM-1013"),
        AIMessage(content="Done."),
    )
    queue_agent.run(run_id, llm, helpers.get)
    for claim_id, helper in helpers.items():
        first = helper.seen[0]
        assert [m.type for m in first] == ["system", "human"]
        assert first[0].text.startswith("# Working a claim")
        assert first[1].text == f"Decide claim {claim_id}."
    threads = [
        {s["thread_id"] for s in backend.get(f"/api/claims/{c}/steps").json()}
        for c in helpers
    ]
    assert all(len(t) == 1 for t in threads)
    assert threads[0] != threads[1]


def test_the_queue_agent_gets_its_own_instructions():
    run_id = open_queue(1)
    llm = stub(*[AIMessage(content=".")] * 4)
    queue_agent.run(run_id, llm)
    system, task = llm.seen[0][:2]
    assert system.text.startswith("# Running the queue")
    assert task.text == "Work the queue. This run can take up to 1 claim."


def test_a_failed_claim_does_not_stop_the_run(backend):
    run_id = open_queue(2)
    claim_models = scripted(CLM_1001=[fails(), fails()], CLM_1013=[decides("CLM-1013")])
    llm = stub(
        call("work_claim", claim_id="CLM-1001"),
        call("work_claim", claim_id="CLM-1013"),
        call("work_claim", claim_id="CLM-1001"),
        todos(
            ("Work CLM-1001: failed twice", "left_for_handler"),
            ("Work CLM-1013", "done"),
        ),
        AIMessage(content="One declined, one left for a handler."),
    )
    assert queue_agent.run(run_id, llm, claim_models) == (
        "One declined, one left for a handler."
    )
    results = tool_results(llm)
    assert results[0].startswith("CLM-1001: failed (The agent stopped with an error")
    assert results[0].endswith("back in the queue for another try.")
    assert results[1] == "CLM-1013: decline, payout $0.00."
    assert results[2].startswith("CLM-1001: failed twice")
    assert results[2].endswith("left for a handler.")

    record = backend.get("/api/claims/CLM-1001").json()
    assert record["status"] == "left_for_handler"
    assert record["attempts"] == 2
    assert backend.get("/api/claims/CLM-1013").json()["status"] == "decided"
    run = backend.get(f"/api/runs/{run_id}").json()
    assert run["todos"][0] == {
        "content": "Work CLM-1001: failed twice",
        "status": "left_for_handler",
    }


def test_a_failed_claim_is_tried_again_in_the_same_run(backend):
    run_id = open_queue(1)
    claim_models = scripted(CLM_1001=[fails(), decides("CLM-1001")])
    llm = stub(
        call("work_claim", claim_id="CLM-1001"),
        call("work_claim", claim_id="CLM-1001"),
        AIMessage(content="Declined on its second try."),
    )
    queue_agent.run(run_id, llm, claim_models)
    assert tool_results(llm)[1] == "CLM-1001: decline, payout $0.00."
    record = backend.get("/api/claims/CLM-1001").json()
    assert record["status"] == "decided"
    assert record["attempts"] == 2
    assert backend.get(f"/api/runs/{run_id}").json()["claim_ids"] == ["CLM-1001"]


def test_the_check_for_missed_claims():
    run_id = open_queue(2)
    claim_models = {"CLM-1001": decides("CLM-1001"), "CLM-1013": decides("CLM-1013")}
    llm = stub(
        call("work_claim", claim_id="CLM-1001"),
        AIMessage(content="All done."),
        call("work_claim", claim_id="CLM-1013"),
        AIMessage(content="Worked 2 claims."),
    )
    assert queue_agent.run(run_id, llm, claim_models.get) == "Worked 2 claims."
    assert len(llm.seen) == 4
    reminder = llm.seen[2][-1]
    assert reminder.type == "human"
    assert reminder.text.startswith("Before you finish: these claims are still waiting")
    assert "CLM-1013" in reminder.text
    assert "CLM-1001" not in reminder.text
    reminders = [m for m in llm.seen[-1] if m.text.startswith("Before you finish")]
    assert len(reminders) == 1


def test_reminders_stop_after_three(backend):
    run_id = open_queue(1)
    llm = stub(*[AIMessage(content=f"Done {n}.") for n in range(4)])
    assert queue_agent.run(run_id, llm) == "Done 3."
    reminders = [
        m for m in llm.seen[-1] if m.type == "human" and "Before you finish" in m.text
    ]
    assert len(reminders) == 3
    assert backend.get("/api/claims/CLM-1001").json()["status"] == "waiting"
