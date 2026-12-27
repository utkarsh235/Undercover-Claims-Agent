"""Score the agent's recorded decisions: uv run -m evals.run [--baseline]

Reads the decisions from the backend's database after a run of the queue, and the
handlers' decisions from data/evals/, which the backend and the agent never read.
"""

import argparse
import os
from contextlib import closing
from datetime import UTC, datetime
from pathlib import Path

from agent.main import DEFAULT_MODEL
from backend.claims import claim_summaries
from backend.db import connect, read_json
from evals.scoring import Outcome, score, to_markdown

RESULTS = Path(__file__).parent / "results"


def handler_decisions() -> list[Outcome]:
    """Load the handlers' decisions on the claims in the queue."""
    return [Outcome.model_validate(d) for d in read_json("evals/decisions.json")]


def agent_decisions() -> list[Outcome]:
    """Load every decision the agent has recorded in the database."""
    with closing(connect()) as db:
        claims = claim_summaries(db)
    return [
        Outcome(claim_id=c.claim_id, decision=c.decision, payout=c.payout)
        for c in claims
        if c.decision is not None and c.payout is not None
    ]


def pay_as_claimed() -> list[Outcome]:
    """Decide every claim the lazy way: approve it for the full amount claimed."""
    return [
        Outcome(claim_id=c["claim_id"], decision="approve", payout=c["amount_claimed"])
        for c in read_json("claims.json")
    ]


def main(argv: list[str] | None = None) -> None:
    """Score the agent, or the baseline, and save the report."""
    parser = argparse.ArgumentParser(description="Score decisions on the claims queue")
    parser.add_argument(
        "--baseline", action="store_true", help="score approving every claim in full"
    )
    if parser.parse_args(argv).baseline:
        name, title, actual = (
            "baseline",
            "Baseline: approve every claim in full",
            pay_as_claimed(),
        )
    else:
        model = os.getenv("MODEL_NAME") or DEFAULT_MODEL
        name = f"agent-{datetime.now(UTC):%Y%m%d-%H%M%S}"
        title, actual = f"UnderCover Agent ({model})", agent_decisions()
        if not actual:
            raise SystemExit("No decisions to score yet: run the queue first.")
    report = to_markdown(title, score(actual, handler_decisions()))
    RESULTS.mkdir(exist_ok=True)
    path = RESULTS / f"{name}.md"
    path.write_text(report, encoding="utf-8")
    print(f"{report}\nSaved to {path}")


if __name__ == "__main__":
    main()
