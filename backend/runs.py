"""Runs of the queue: the cap, the to-do list and how each run ends."""

import json
import logging
import sqlite3
from contextlib import closing
from uuid import uuid4

from fastapi import APIRouter, BackgroundTasks, HTTPException

from agent import queue_agent
from backend.claims import claim_summaries, load_claim, release
from backend.db import Db, connect, from_row, now
from backend.models import ClaimSummary, NewRun, NewTodos, Run, TakeClaim

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/runs")


def load_run(db: sqlite3.Connection, run_id: str) -> Run:
    """Load one run with the claims it took, or raise 404."""
    row = db.execute("SELECT * FROM runs WHERE run_id = ?", (run_id,)).fetchone()
    if row is None:
        raise HTTPException(404, f"Run {run_id} not found")
    taken = db.execute(
        "SELECT claim_id FROM run_claims WHERE run_id = ? ORDER BY rowid", (run_id,)
    ).fetchall()
    return Run(**from_row(row), claim_ids=[r["claim_id"] for r in taken])


def running(db: sqlite3.Connection, run_id: str) -> Run:
    """Load a run that must still be running, or raise 409."""
    run = load_run(db, run_id)
    if run.status != "running":
        raise HTTPException(409, f"Run {run_id} is not running")
    return run


def open_run(db: sqlite3.Connection, max_claims: int) -> Run:
    """Open a run of the queue, capped at a number of claims.

    A unique index allows one running run at a time, so two requests racing to
    start a run cannot both succeed.
    """
    run_id = uuid4().hex
    try:
        with db:
            db.execute(
                """INSERT INTO runs (run_id, status, max_claims, started_at, todos)
                VALUES (?, 'running', ?, ?, '[]')""",
                (run_id, max_claims, now()),
            )
    except sqlite3.IntegrityError:
        raise HTTPException(409, "A run is already in progress") from None
    logger.info("Run %s opened with a cap of %d claims", run_id, max_claims)
    return load_run(db, run_id)


def end_run(db: sqlite3.Connection, run_id: str, status: str, summary: str) -> None:
    """Mark a running run finished or failed, with its summary or its problem, and
    release any claim of the run still in progress."""
    for row in db.execute(
        """SELECT claim_id, thread_id FROM claims JOIN run_claims USING (claim_id)
        WHERE run_id = ? AND status = 'in_progress'""",
        (run_id,),
    ).fetchall():
        problem = "The run ended while the agent was working"
        release(db, row["claim_id"], row["thread_id"], problem)
    with db:
        db.execute(
            """UPDATE runs SET status = ?, summary = ?, finished_at = ?
            WHERE run_id = ? AND status = 'running'""",
            (status, summary, now(), run_id),
        )
    logger.info("Run %s %s", run_id, status)


def recover(db: sqlite3.Connection) -> None:
    """Put right what a restart cut off: no run or try survives one."""
    for row in db.execute(
        "SELECT claim_id, thread_id FROM claims WHERE status = 'in_progress'"
    ).fetchall():
        problem = "The backend restarted while the agent was working"
        release(db, row["claim_id"], row["thread_id"], problem)
    with db:
        failed = db.execute(
            """UPDATE runs SET status = 'failed', summary = ?, finished_at = ?
            WHERE status = 'running'""",
            ("The backend restarted during the run.", now()),
        ).rowcount
    if failed:
        logger.warning("Marked %d run cut off by a restart as failed", failed)


def work_queue(run_id: str) -> None:
    """Run the queue agent on a run, then record how the run ended.

    This is the outermost layer of a background run, so a failure is logged and
    recorded on the run rather than raised into the server.
    """
    try:
        summary = queue_agent.run(run_id)
        status = "finished"
    except Exception as error:
        logger.exception("Run %s stopped with an error", run_id)
        status, summary = "failed", f"The run stopped with an error ({error})"
    with closing(connect()) as db:
        end_run(db, run_id, status, summary)


@router.post("", operation_id="start_queue_run", status_code=202)
def start_queue_run(body: NewRun, background: BackgroundTasks, db: Db) -> Run:
    """Start the agent on the queue, capped at a number of claims, in the background."""
    run = open_run(db, body.max_claims)
    background.add_task(work_queue, run.run_id)
    return run


@router.get("", operation_id="list_runs")
def list_runs(db: Db) -> list[Run]:
    """List the runs of the queue, newest first."""
    rows = db.execute(
        "SELECT run_id FROM runs ORDER BY started_at DESC, rowid DESC"
    ).fetchall()
    return [load_run(db, row["run_id"]) for row in rows]


@router.get("/{run_id}", operation_id="get_run")
def get_run(run_id: str, db: Db) -> Run:
    """Get one run with its to-do list, the claims it took and its summary."""
    return load_run(db, run_id)


@router.get("/{run_id}/waiting-claims", operation_id="list_run_waiting_claims")
def list_run_waiting_claims(run_id: str, db: Db) -> list[ClaimSummary]:
    """List the waiting claims a run can still take within its cap, oldest first."""
    run = load_run(db, run_id)
    if run.status != "running":
        return []
    room = len(run.claim_ids) < run.max_claims
    waiting = [
        claim
        for claim in claim_summaries(db)
        if claim.status == "waiting" and (room or claim.claim_id in run.claim_ids)
    ]
    return sorted(waiting, key=lambda claim: (claim.submitted_on, claim.claim_id))


@router.post("/{run_id}/claims", operation_id="take_claim")
def take_claim(run_id: str, body: TakeClaim, db: Db) -> Run:
    """Take a waiting claim into a run, within the run's cap."""
    run = running(db, run_id)
    claim = load_claim(db, body.claim_id)
    if claim.status != "waiting":
        raise HTTPException(409, f"Claim {claim.claim_id} is not waiting")
    if claim.claim_id not in run.claim_ids:
        with db:
            taken = db.execute(
                """INSERT INTO run_claims (run_id, claim_id) SELECT ?, ?
                WHERE (SELECT COUNT(*) FROM run_claims WHERE run_id = ?) < ?""",
                (run_id, claim.claim_id, run_id, run.max_claims),
            ).rowcount
        if not taken:
            claims = "claim" if run.max_claims == 1 else "claims"
            raise HTTPException(
                409, f"This run has reached its cap of {run.max_claims} {claims}"
            )
    return load_run(db, run_id)


@router.post("/{run_id}/todos", operation_id="update_todos")
def update_todos(run_id: str, body: NewTodos, db: Db) -> Run:
    """Replace a running run's to-do list."""
    running(db, run_id)
    todos = json.dumps([todo.model_dump() for todo in body.todos])
    with db:
        db.execute("UPDATE runs SET todos = ? WHERE run_id = ?", (todos, run_id))
    return load_run(db, run_id)
