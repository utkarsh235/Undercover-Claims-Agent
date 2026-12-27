import httpx
from langchain_core.messages import AIMessage

from agent import claim_agent
from agent.tests.stubs import approve, call, decline, failing, refer, stub

FAILED = "CLM-1001: failed (The agent stopped with an error (The provider timed out))"


def steps(backend, claim_id):
    return backend.get(f"/api/claims/{claim_id}/steps").json()


def test_the_agent_looks_things_up_and_decides(backend):
    llm = stub(
        call("get_claim", claim_id="CLM-1001"),
        call("get_policy", policy_id="POL-2001"),
        call("list_customer_claims", customer_id="CUS-3001"),
        call("list_documents"),
        call("read_section", document_id="policy-wording", section="3"),
        call("read_section", document_id="claims-manual", section="10"),
        approve("CLM-1001", 420.0),
        call("pay_claim", claim_id="CLM-1001", amount=420.0),
        AIMessage(content="Approved CLM-1001 for $420.00."),
    )
    line = claim_agent.attempt("CLM-1001", "thread-1", llm)
    assert line == "CLM-1001: approve, payout $420.00, paid."
    record = backend.get("/api/claims/CLM-1001").json()
    assert record["status"] == "decided"
    assert record["thread_id"] == "thread-1"
    assert record["attempts"] == 1
    assert record["payment"]["amount"] == 420.0

    posted = steps(backend, "CLM-1001")
    assert {s["thread_id"] for s in posted} == {"thread-1"}
    assert [s["kind"] for s in posted] == [
        "notice",
        *["tool_call", "tool_result"] * 4,
        *["tool_call", "read"] * 2,
        *["tool_call", "tool_result"] * 2,
        "message",
    ]
    assert posted[0]["content"] == "Started try 1. Read the instructions"
    assert posted[1]["content"] == 'get_claim {"claim_id": "CLM-1001"}'
    assert posted[2]["content"].startswith('get_claim: {"claim_id":"CLM-1001"')
    assert '"Repeat claims"' in posted[8]["content"]
    reads = [s["content"] for s in posted if s["kind"] == "read"]
    assert reads[0].startswith("Policy wording, 3. Trip Delay\n\n## 3. Trip Delay")
    assert reads[1].startswith("Claims manual, 10. Meals without receipts\n\n")
    assert posted[-1]["content"] == "Approved CLM-1001 for $420.00."


def test_the_agent_can_search_the_documents():
    llm = stub(call("search_documents", query="wild animal"), AIMessage(content="."))
    claim_agent.attempt("CLM-1020", "thread-s", llm)
    result = llm.seen[1][-1]
    assert result.type == "tool"
    assert '"section":"7"' in result.text
    assert "Wild animals" in result.text


def test_a_section_that_does_not_exist_is_not_a_read(backend):
    llm = stub(
        call("read_section", document_id="claims-manual", section="99"),
        AIMessage(content="Done."),
    )
    claim_agent.attempt("CLM-1001", "thread-r", llm)
    posted = steps(backend, "CLM-1001")
    assert [s["kind"] for s in posted[:4]] == [
        "notice",
        "tool_call",
        "tool_result",
        "message",
    ]
    assert "Section 99 of claims-manual not found" in posted[2]["content"]


def test_payment_over_the_limit_is_blocked(backend):
    llm = stub(
        call("get_claim", claim_id="CLM-1003"),
        approve("CLM-1003", 3750.0),
        call("pay_claim", claim_id="CLM-1003", amount=3750.0),
        AIMessage(content="Approved, waiting for sign-off."),
    )
    line = claim_agent.attempt("CLM-1003", "thread-2", llm)
    assert (
        line == "CLM-1003: approve, payout $3,750.00, waiting for a handler's sign-off."
    )
    record = backend.get("/api/claims/CLM-1003").json()
    assert record["status"] == "waiting_for_sign_off"
    assert record["payment"] is None
    assert "Payment blocked" in steps(backend, "CLM-1003")[-2]["content"]


def test_the_system_prompt_holds_the_instructions_and_no_documents():
    llm = stub(AIMessage(content="Done."))
    claim_agent.attempt("CLM-1001", "thread-3", llm)
    system = llm.seen[0][0]
    assert system.type == "system"
    assert system.text.startswith("# Working a claim")
    assert "## 7. Interpretation notes" not in system.text
    assert "| Per-item limit |" not in system.text
    assert "# UnderCover Travel Insurance: Policy Wording" not in system.text


def test_a_claim_that_cannot_be_started_is_not_worked(backend):
    backend.post("/api/claims/CLM-1001/start", json={"thread_id": "other"})
    llm = stub(call("get_claim", claim_id="CLM-1001"))
    line = claim_agent.attempt("CLM-1001", "thread-4", llm)
    assert line == "CLM-1001: not started (Claim CLM-1001 is not waiting)."
    assert llm.seen == []
    assert steps(backend, "CLM-1001") == []


def test_a_failed_try_puts_the_claim_back_in_the_queue(backend, caplog):
    line = claim_agent.attempt("CLM-1001", "thread-5", failing(failures=3))
    failure = next(r for r in caplog.records if r.levelname == "ERROR")
    assert failure.getMessage() == "Claim CLM-1001: try 1 stopped with an error"
    assert failure.exc_info
    assert line == f"{FAILED}; back in the queue for another try."
    record = backend.get("/api/claims/CLM-1001").json()
    assert record["status"] == "waiting"
    assert record["attempts"] == 1
    assert steps(backend, "CLM-1001")[-1]["content"] == (
        "The agent stopped with an error (The provider timed out), "
        "so the claim is back in the queue for another try."
    )


def test_a_claim_that_fails_twice_is_left_for_a_handler(backend):
    claim_agent.attempt("CLM-1001", "thread-6", failing(failures=3))
    line = claim_agent.attempt("CLM-1001", "thread-7", failing(failures=3))
    assert line == FAILED.replace("failed", "failed twice") + "; left for a handler."
    record = backend.get("/api/claims/CLM-1001").json()
    assert record["status"] == "left_for_handler"
    assert record["attempts"] == 2
    last = steps(backend, "CLM-1001")[-1]
    assert last["thread_id"] == "thread-7"
    assert last["content"].endswith(
        "That was its second try, so the claim is left for a handler."
    )
    third = claim_agent.attempt("CLM-1001", "thread-8", stub(AIMessage(content=".")))
    assert third == "CLM-1001: not started (Claim CLM-1001 is not waiting)."


def test_a_try_without_a_decision_is_released(backend):
    line = claim_agent.attempt("CLM-1001", "thread-9", stub(AIMessage(content="Hmm.")))
    assert line == (
        "CLM-1001: failed (The agent finished without recording a decision); "
        "back in the queue for another try."
    )
    assert backend.get("/api/claims/CLM-1001").json()["status"] == "waiting"


def test_a_model_error_is_retried():
    llm = failing(decline("CLM-1001"), AIMessage(content="Declined."), failures=1)
    line = claim_agent.attempt("CLM-1001", "thread-10", llm)
    assert line == "CLM-1001: decline, payout $0.00."
    assert len(llm.seen) == 2


def test_a_run_in_circles_stops_at_the_call_limit(backend, monkeypatch):
    monkeypatch.setattr(claim_agent, "MAX_MODEL_CALLS", 2)
    llm = stub(*[call("get_claim", claim_id="CLM-1001")] * 5)
    line = claim_agent.attempt("CLM-1001", "thread-11", llm)
    assert len(llm.seen) == 2
    assert "finished without recording a decision" in line
    assert backend.get("/api/claims/CLM-1001").json()["status"] == "waiting"


def test_a_lost_connection_to_the_backend_is_retried(backend, monkeypatch):
    lost = []

    def flaky(method, path, body=None):
        if path == "/api/claims/CLM-1001" and not lost:
            lost.append(path)
            raise httpx.ConnectTimeout("timed out")
        return backend.request(method, path, json=body)

    monkeypatch.setattr(claim_agent, "request", flaky)
    llm = stub(
        call("get_claim", claim_id="CLM-1001"),
        refer("CLM-1001"),
        AIMessage(content="Referred."),
    )
    assert claim_agent.attempt("CLM-1001", "thread-12", llm) == (
        "CLM-1001: refer, payout $0.00."
    )
    assert lost
    assert '"claim_id":"CLM-1001"' in llm.seen[1][-1].text


def test_nothing_is_decided_or_paid_twice(backend):
    llm = stub(
        approve("CLM-1001", 420.0),
        approve("CLM-1001", 420.0),
        call("pay_claim", claim_id="CLM-1001", amount=420.0),
        call("pay_claim", claim_id="CLM-1001", amount=420.0),
        AIMessage(content="Done."),
    )
    claim_agent.attempt("CLM-1001", "thread-13", llm)
    results = [s["content"] for s in steps(backend, "CLM-1001")]
    assert any("Claim CLM-1001 is not in progress" in r for r in results)
    assert any("Claim CLM-1001 has already been paid" in r for r in results)
    record = backend.get("/api/claims/CLM-1001").json()
    assert record["decision"]["payout"] == 420.0
    assert record["payment"]["amount"] == 420.0


def test_an_approval_that_was_not_paid_says_so():
    llm = stub(approve("CLM-1001", 420.0), AIMessage(content="Approved."))
    line = claim_agent.attempt("CLM-1001", "thread-14", llm)
    assert line == "CLM-1001: approve, payout $420.00, not paid."
