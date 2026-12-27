from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from backend.main import app
from evals import run
from evals.scoring import Outcome, score, to_markdown

ROOT = Path(__file__).parents[2]


def outcome(claim_id, decision, payout: float = 0):
    return Outcome(claim_id=claim_id, decision=decision, payout=payout)


def decide(claim_id, decision, payout):
    client = TestClient(app)
    client.post(f"/api/claims/{claim_id}/start", json={"thread_id": "t"})
    body = {
        "decision": decision,
        "payout": payout,
        "reason": "A test decision.",
        "policy_section": "Section 3",
    }
    assert client.post(f"/api/claims/{claim_id}/decision", json=body).is_success


def test_score_counts_each_kind_of_mistake():
    expected = [
        outcome("A", "approve", 100),
        outcome("B", "approve", 100),
        outcome("C", "decline"),
        outcome("D", "refer"),
        outcome("E", "approve", 100),
        outcome("F", "decline"),
        outcome("G", "decline"),
    ]
    actual = [
        outcome("A", "approve", 100.5),
        outcome("B", "approve", 150),
        outcome("C", "approve", 80),
        outcome("D", "decline"),
        outcome("E", "refer"),
        outcome("F", "decline"),
    ]
    result = score(actual, expected)
    assert (result.total, result.scored) == (7, 6)
    assert (result.decisions_right, result.fully_right) == (3, 2)
    assert result.wrongful_approvals == 1
    assert result.wrongful_declines == 1
    assert result.needless_referrals == 1
    assert result.confusion["approve"] == {"approve": 2, "decline": 0, "refer": 1}
    assert [m.claim_id for m in result.misses] == ["B", "C", "D", "E"]


def test_report_with_nothing_scored():
    assert "| Claims decided | 0/1 (0%) |" in to_markdown(
        "Empty", score([], [outcome("A", "refer")])
    )


def test_handlers_decisions_score_perfectly():
    expected = run.handler_decisions()
    result = score(expected, expected)
    assert result.fully_right == result.total == 25
    assert "| Miss |" not in to_markdown("Handlers", result)


def test_baseline_report(capsys):
    run.main(["--baseline"])
    report = (run.RESULTS / "baseline.md").read_text("utf-8")
    assert "| Decision matches the handler | 14/25 (56%) |" in report
    assert "| Decision and payout both right | 5/25 (20%) |" in report
    assert report in capsys.readouterr().out


def test_agent_report_scores_recorded_decisions(monkeypatch):
    monkeypatch.setenv("MODEL_NAME", "a-model")
    decide("CLM-1001", "approve", 420)
    decide("CLM-1002", "approve", 1030)
    run.main([])
    [path] = run.RESULTS.glob("agent-*.md")
    report = path.read_text("utf-8")
    assert "# UnderCover Agent (a-model)" in report
    assert "| Claims decided | 2/25 (8%) |" in report
    assert "| Decision and payout both right | 1/2 (50%) |" in report
    assert "| CLM-1002 | approve, $580.00 | approve, $1,030.00 |" in report


def test_agent_report_needs_a_run():
    with pytest.raises(SystemExit, match="run the queue first"):
        run.main([])


def test_the_product_never_reads_the_answer_key():
    sources = [
        path
        for folder in ("agent", "backend")
        for path in (ROOT / folder).rglob("*")
        if path.suffix in {".py", ".md"} and "tests" not in path.parts
    ]
    assert sources
    for path in sources:
        text = path.read_text("utf-8")
        assert "evals" not in text, path
