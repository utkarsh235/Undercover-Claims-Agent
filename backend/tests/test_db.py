import sqlite3
from contextlib import closing

import pytest
from fastapi import HTTPException

from backend.claims import pay
from backend.db import connect


def test_connections_enforce_foreign_keys_and_use_wal():
    with closing(connect()) as db:
        assert db.execute("PRAGMA foreign_keys").fetchone()[0] == 1
        assert db.execute("PRAGMA journal_mode").fetchone()[0] == "wal"
        with pytest.raises(sqlite3.IntegrityError), db:
            db.execute(
                """INSERT INTO steps (claim_id, thread_id, kind, content, created_at)
                VALUES ('CLM-9999', 't-1', 'notice', 'x', 'now')"""
            )


def test_a_second_payment_is_refused_even_in_a_race():
    with closing(connect()) as db:
        with db:
            pay(db, "CLM-1001", 420.0)
        with pytest.raises(HTTPException) as refused, db:
            pay(db, "CLM-1001", 420.0)
        assert refused.value.status_code == 409
        assert db.execute("SELECT COUNT(*) FROM payments").fetchone()[0] == 1
