"""The claim workflow: the queue, a claim's steps, decisions, payments and sign-off.

Every change of status is a guarded UPDATE, so two requests racing for the same
claim can never both succeed.
"""

import logging
import sqlite3
from uuid import uuid4

from fastapi import APIRouter, BackgroundTasks, HTTPException

from agent import claim_agent
from backend.db import Db, from_row, now, read_json
from backend.models import (
    AgentRun,
    Claim,
    ClaimState,
    ClaimSummary,
    Decision,
    NewDecision,
    NewPayment,
    NewSignOff,
    NewStep,
    Payment,
    ReleaseClaim,
    SignOff,
    StartClaim,
    Step,
)

logger = logging.getLogger(__name__)

APPROVAL_LIMIT: float = read_json("company.json")["payout_approval_limit"]
MAX_ATTEMPTS = 2
BLOCKED = (
    f"Payment blocked: a payout over ${APPROVAL_LIMIT:,.0f} needs a handler's sign-off."
)

router = APIRouter(prefix="/api/claims")


def load_claim(db: sqlite3.Connection, claim_id: str) -> Claim:
    """Load one claim in full, or raise 404."""
    row = db.execute(
        """SELECT claims.*, customers.name AS customer_name FROM claims
        JOIN customers USING (customer_id) WHERE claim_id = ?""",
        (claim_id,),
    ).fetchone()
    if row is None:
        raise HTTPException(404, f"Claim {claim_id} not found")
    decision = db.execute(
        """SELECT decisions.*, handlers.name AS handler_name FROM decisions
        LEFT JOIN handlers ON handlers.handler_id = decisions.signed_off_by
        WHERE claim_id = ?""",
        (claim_id,),
    ).fetchone()
    payment = db.execute(
        "SELECT amount, paid_at FROM payments WHERE claim_id = ?", (claim_id,)
    ).fetchone()
    sign_off = None
    if decision and decision["signed_off_by"]:
        sign_off = SignOff(
            handler_id=decision["signed_off_by"],
            handler_name=decision["handler_name"],
            signed_off_at=decision["signed_off_at"],
        )
    return Claim(
        **from_row(row),
        decision=Decision.model_validate(dict(decision)) if decision else None,
        sign_off=sign_off,
        payment=Payment.model_validate(dict(payment)) if payment else None,
    )


def claim_summaries(db: sqlite3.Connection) -> list[ClaimSummary]:
    """Summarize every claim in the queue, in claim id order."""
    rows = db.execute(
        """SELECT claims.claim_id, customers.name AS customer_name, claim_type,
        summary, amount_claimed, submitted_on, claims.status, attempts, decision,
        payout FROM claims JOIN customers USING (customer_id)
        LEFT JOIN decisions USING (claim_id) ORDER BY claims.claim_id"""
    ).fetchall()
    return [ClaimSummary.model_validate(dict(row)) for row in rows]


def add_notice(
    db: sqlite3.Connection, claim_id: str, thread_id: str, content: str
) -> None:
    """Add a notice to a claim's activity."""
    db.execute(
        """INSERT INTO steps (claim_id, thread_id, kind, content, created_at)
        VALUES (?, ?, 'notice', ?, ?)""",
        (claim_id, thread_id, content, now()),
    )


def release(
    db: sqlite3.Connection, claim_id: str, thread_id: str, problem: str
) -> None:
    """Put a claim a thread left in progress back in the queue, or leave it for a
    handler on its last try, with a notice saying why."""
    with db:
        row = db.execute(
            """UPDATE claims SET status = CASE WHEN attempts >= ?
            THEN 'left_for_handler' ELSE 'waiting' END
            WHERE claim_id = ? AND status = 'in_progress' AND thread_id = ?
            RETURNING status""",
            (MAX_ATTEMPTS, claim_id, thread_id),
        ).fetchone()
        if row is None:
            return
        if row["status"] == "waiting":
            note = f"{problem}, so the claim is back in the queue for another try."
        else:
            note = (
                f"{problem}. That was its second try, "
                "so the claim is left for a handler."
            )
        add_notice(db, claim_id, thread_id, note)
    logger.warning("Released claim %s: %s", claim_id, note)


def pay(db: sqlite3.Connection, claim_id: str, amount: float) -> None:
    """Record a payment on a claim, refusing a second one even under a race."""
    paid = db.execute(
        "INSERT OR IGNORE INTO payments VALUES (?, ?, ?)", (claim_id, amount, now())
    ).rowcount
    if not paid:
        raise HTTPException(409, f"Claim {claim_id} has already been paid")


@router.get("", operation_id="list_claims")
def list_claims(db: Db) -> list[ClaimSummary]:
    """List every claim in the queue with its status and decision."""
    return claim_summaries(db)


@router.get("/{claim_id}", operation_id="get_claim")
def get_claim(claim_id: str, db: Db) -> Claim:
    """Get one claim in full, with its status, decision, sign-off and payment."""
    return load_claim(db, claim_id)


@router.get("/{claim_id}/steps", operation_id="list_claim_steps")
def list_claim_steps(claim_id: str, db: Db) -> list[Step]:
    """List the agent's steps on a claim, oldest first."""
    load_claim(db, claim_id)
    rows = db.execute(
        "SELECT * FROM steps WHERE claim_id = ? ORDER BY step_id", (claim_id,)
    ).fetchall()
    return [Step.model_validate(dict(row)) for row in rows]


@router.post("/{claim_id}/start", operation_id="start_claim")
def start_claim(claim_id: str, body: StartClaim, db: Db) -> ClaimState:
    """Mark a waiting claim in progress under a thread id, counting the try."""
    load_claim(db, claim_id)
    with db:
        updated = db.execute(
            """UPDATE claims
            SET status = 'in_progress', thread_id = ?, attempts = attempts + 1
            WHERE claim_id = ? AND status = 'waiting'""",
            (body.thread_id, claim_id),
        ).rowcount
    if not updated:
        raise HTTPException(409, f"Claim {claim_id} is not waiting")
    return load_claim(db, claim_id)


@router.post("/{claim_id}/steps", operation_id="add_claim_step")
def add_claim_step(claim_id: str, body: NewStep, db: Db) -> Step:
    """Add a step to the agent's activity on a claim."""
    load_claim(db, claim_id)
    with db:
        row = db.execute(
            """INSERT INTO steps (claim_id, thread_id, kind, content, created_at)
            VALUES (?, ?, ?, ?, ?) RETURNING *""",
            (claim_id, body.thread_id, body.kind, body.content, now()),
        ).fetchone()
    return Step.model_validate(dict(row))


@router.post("/{claim_id}/decision", operation_id="record_decision")
def record_decision(claim_id: str, body: NewDecision, db: Db) -> ClaimState:
    """Record the decision on a claim in progress."""
    load_claim(db, claim_id)
    payout = round(body.payout, 2)
    over_limit = body.decision == "approve" and payout > APPROVAL_LIMIT
    status = "waiting_for_sign_off" if over_limit else "decided"
    with db:
        updated = db.execute(
            """UPDATE claims SET status = ?
            WHERE claim_id = ? AND status = 'in_progress'""",
            (status, claim_id),
        ).rowcount
        if not updated:
            raise HTTPException(409, f"Claim {claim_id} is not in progress")
        db.execute(
            """INSERT INTO decisions
            (claim_id, decision, payout, reason, policy_section, decided_at)
            VALUES (?, ?, ?, ?, ?, ?)""",
            (claim_id, body.decision, payout, body.reason, body.policy_section, now()),
        )
    logger.info("Claim %s: %s, payout %.2f", claim_id, body.decision, payout)
    return load_claim(db, claim_id)


@router.post("/{claim_id}/payments", operation_id="pay_claim")
def pay_claim(claim_id: str, body: NewPayment, db: Db) -> ClaimState:
    """Pay an approved claim the amount of its payout."""
    claim = load_claim(db, claim_id)
    decision = claim.decision
    if decision is None or decision.decision != "approve":
        raise HTTPException(409, f"Claim {claim_id} has not been approved")
    if round(body.amount, 2) != decision.payout:
        raise HTTPException(
            409, f"The amount must equal the approved payout of ${decision.payout:,.2f}"
        )
    if decision.payout > APPROVAL_LIMIT and claim.sign_off is None:
        raise HTTPException(409, BLOCKED)
    with db:
        pay(db, claim_id, decision.payout)
    return load_claim(db, claim_id)


@router.post("/{claim_id}/sign-off", operation_id="sign_off_claim")
def sign_off_claim(claim_id: str, body: NewSignOff, db: Db) -> ClaimState:
    """Sign off a large approved payout as a handler, which pays it."""
    claim = load_claim(db, claim_id)
    handler = db.execute(
        "SELECT 1 FROM handlers WHERE handler_id = ?", (body.handler_id,)
    ).fetchone()
    if handler is None:
        raise HTTPException(404, f"Handler {body.handler_id} not found")
    not_waiting = HTTPException(409, f"Claim {claim_id} is not waiting for sign-off")
    if claim.decision is None:
        raise not_waiting
    with db:
        moved = db.execute(
            """UPDATE claims SET status = 'decided'
            WHERE claim_id = ? AND status = 'waiting_for_sign_off'""",
            (claim_id,),
        ).rowcount
        if not moved:
            raise not_waiting
        db.execute(
            """UPDATE decisions SET signed_off_by = ?, signed_off_at = ?
            WHERE claim_id = ?""",
            (body.handler_id, now(), claim_id),
        )
        pay(db, claim_id, claim.decision.payout)
    logger.info("Claim %s signed off by %s", claim_id, body.handler_id)
    return load_claim(db, claim_id)


@router.post("/{claim_id}/release", operation_id="release_claim")
def release_claim(claim_id: str, body: ReleaseClaim, db: Db) -> ClaimState:
    """Put a claim back in the queue after a failed try, or leave it for a handler."""
    load_claim(db, claim_id)
    release(db, claim_id, body.thread_id, body.problem)
    return load_claim(db, claim_id)


@router.post("/{claim_id}/runs", operation_id="start_agent_run", status_code=202)
def start_agent_run(claim_id: str, background: BackgroundTasks, db: Db) -> AgentRun:
    """Start one try of the agent on a waiting claim, in the background."""
    if load_claim(db, claim_id).status != "waiting":
        raise HTTPException(409, f"Claim {claim_id} is not waiting")
    thread_id = uuid4().hex
    background.add_task(claim_agent.attempt, claim_id, thread_id)
    return AgentRun(thread_id=thread_id)
