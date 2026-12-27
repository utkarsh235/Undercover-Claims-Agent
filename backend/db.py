"""The UnderCover database: SQLite, seeded from data/."""

import json
import os
import sqlite3
from collections.abc import Iterator
from contextlib import closing
from datetime import UTC, datetime
from pathlib import Path
from typing import Annotated, Any

from fastapi import Depends

ROOT = Path(__file__).parent.parent
DATA = ROOT / "data"
DEFAULT_DB = Path(__file__).parent / "undercover.db"
BUSY_TIMEOUT_SECONDS = 10

JSON_COLUMNS = {
    "items",
    "documents",
    "add_ons",
    "trip",
    "travelers",
    "address",
    "previous_claims",
    "todos",
}

SCHEMA = """
DROP TABLE IF EXISTS run_claims;
DROP TABLE IF EXISTS runs;
DROP TABLE IF EXISTS steps;
DROP TABLE IF EXISTS payments;
DROP TABLE IF EXISTS decisions;
DROP TABLE IF EXISTS claims;
DROP TABLE IF EXISTS policies;
DROP TABLE IF EXISTS customers;
DROP TABLE IF EXISTS handlers;

CREATE TABLE customers (
    customer_id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    email TEXT NOT NULL,
    phone TEXT NOT NULL,
    date_of_birth TEXT NOT NULL,
    address TEXT NOT NULL,
    customer_since TEXT NOT NULL,
    previous_claims TEXT NOT NULL
);

CREATE TABLE policies (
    policy_id TEXT PRIMARY KEY,
    customer_id TEXT NOT NULL REFERENCES customers,
    plan TEXT NOT NULL,
    add_ons TEXT NOT NULL,
    purchased_on TEXT NOT NULL,
    sold_through TEXT NOT NULL,
    trip TEXT NOT NULL,
    travelers TEXT NOT NULL,
    status TEXT NOT NULL
);

CREATE TABLE claims (
    claim_id TEXT PRIMARY KEY,
    policy_id TEXT NOT NULL REFERENCES policies,
    customer_id TEXT NOT NULL REFERENCES customers,
    claim_type TEXT NOT NULL,
    submitted_on TEXT NOT NULL,
    incident_date TEXT NOT NULL,
    incident_location TEXT NOT NULL,
    summary TEXT NOT NULL,
    story TEXT NOT NULL,
    items TEXT NOT NULL,
    amount_claimed REAL NOT NULL,
    documents TEXT NOT NULL,
    status TEXT NOT NULL,
    thread_id TEXT,
    attempts INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE handlers (
    handler_id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    role TEXT NOT NULL,
    email TEXT NOT NULL,
    can_approve_over_limit INTEGER NOT NULL
);

CREATE TABLE decisions (
    claim_id TEXT PRIMARY KEY REFERENCES claims,
    decision TEXT NOT NULL,
    payout REAL NOT NULL,
    reason TEXT NOT NULL,
    policy_section TEXT NOT NULL,
    decided_at TEXT NOT NULL,
    signed_off_by TEXT REFERENCES handlers,
    signed_off_at TEXT
);

CREATE TABLE payments (
    claim_id TEXT PRIMARY KEY REFERENCES claims,
    amount REAL NOT NULL,
    paid_at TEXT NOT NULL
);

CREATE TABLE steps (
    step_id INTEGER PRIMARY KEY AUTOINCREMENT,
    claim_id TEXT NOT NULL REFERENCES claims,
    thread_id TEXT NOT NULL,
    kind TEXT NOT NULL,
    content TEXT NOT NULL,
    created_at TEXT NOT NULL
);

CREATE TABLE runs (
    run_id TEXT PRIMARY KEY,
    status TEXT NOT NULL,
    max_claims INTEGER NOT NULL,
    started_at TEXT NOT NULL,
    finished_at TEXT,
    todos TEXT NOT NULL,
    summary TEXT
);

CREATE TABLE run_claims (
    run_id TEXT NOT NULL REFERENCES runs,
    claim_id TEXT NOT NULL REFERENCES claims,
    PRIMARY KEY (run_id, claim_id)
);

CREATE INDEX steps_by_claim ON steps (claim_id, step_id);
CREATE UNIQUE INDEX one_running_run ON runs (status) WHERE status = 'running';
"""

INSERTS = {
    "customers": """INSERT INTO customers VALUES (:customer_id, :name, :email,
        :phone, :date_of_birth, :address, :customer_since, :previous_claims)""",
    "policies": """INSERT INTO policies VALUES (:policy_id, :customer_id, :plan,
        :add_ons, :purchased_on, :sold_through, :trip, :travelers, :status)""",
    "claims": """INSERT INTO claims VALUES (:claim_id, :policy_id, :customer_id,
        :claim_type, :submitted_on, :incident_date, :incident_location, :summary,
        :story, :items, :amount_claimed, :documents, 'waiting', NULL, 0)""",
    "handlers": """INSERT INTO handlers VALUES (:handler_id, :name, :role, :email,
        :can_approve_over_limit)""",
}


def read_json(name: str) -> Any:
    """Read a JSON file from data/."""
    return json.loads((DATA / name).read_text(encoding="utf-8"))


def db_path() -> Path:
    """Return the database path, from UNDERCOVER_DB or the default."""
    return Path(os.getenv("UNDERCOVER_DB", str(DEFAULT_DB)))


def to_row(record: dict[str, Any]) -> dict[str, Any]:
    """Encode a record's nested values as JSON for SQLite."""
    return {k: json.dumps(v) if k in JSON_COLUMNS else v for k, v in record.items()}


def from_row(row: sqlite3.Row) -> dict[str, Any]:
    """Decode a SQLite row, parsing its JSON columns."""
    return {k: json.loads(v) if k in JSON_COLUMNS else v for k, v in dict(row).items()}


def seed(path: Path) -> dict[str, int]:
    """Rebuild the database at path from data/ and return the counts."""
    counts: dict[str, int] = {}
    with closing(sqlite3.connect(path)) as conn, conn:
        conn.executescript(SCHEMA)
        for table, sql in INSERTS.items():
            records = read_json(f"{table}.json")
            conn.executemany(sql, [to_row(r) for r in records])
            counts[table] = len(records)
    return counts


def connect() -> sqlite3.Connection:
    """Open the database, creating and seeding it first if it's missing.

    Foreign keys are enforced, and write-ahead logging lets the dashboard read
    while an agent writes.
    """
    path = db_path()
    if not path.exists():
        seed(path)
    conn = sqlite3.connect(path, timeout=BUSY_TIMEOUT_SECONDS, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    conn.execute("PRAGMA journal_mode = WAL")
    return conn


def database() -> Iterator[sqlite3.Connection]:
    """Yield a connection for one request and close it afterwards."""
    with closing(connect()) as conn:
        yield conn


Db = Annotated[sqlite3.Connection, Depends(database)]


def now() -> str:
    """Return the time now in UTC, as ISO 8601."""
    return datetime.now(UTC).isoformat(timespec="seconds")
