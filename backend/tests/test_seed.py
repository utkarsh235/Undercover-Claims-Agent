import json
import runpy
import sqlite3

from backend.db import DATA, seed


def test_seed_holds_exactly_the_queue(database):
    queue = {
        c["claim_id"] for c in json.loads((DATA / "claims.json").read_text("utf-8"))
    }
    conn = sqlite3.connect(database)
    claims = conn.execute("SELECT claim_id, status FROM claims").fetchall()
    assert {claim_id for claim_id, _ in claims} == queue
    assert len(queue) == 25
    assert {status for _, status in claims} == {"waiting"}
    for table in ("decisions", "payments", "steps", "runs", "run_claims"):
        query = f"SELECT COUNT(*) FROM {table}"  # noqa: S608 (fixed table names)
        assert conn.execute(query).fetchone() == (0,)
    conn.close()


def test_seed_counts(tmp_path):
    counts = seed(tmp_path / "fresh.db")
    assert counts == {"customers": 49, "policies": 50, "claims": 25, "handlers": 3}


def test_seed_rebuilds_an_existing_database(database):
    conn = sqlite3.connect(database)
    with conn:
        conn.execute("UPDATE claims SET status = 'decided'")
    conn.close()
    seed(database)
    conn = sqlite3.connect(database)
    assert conn.execute("SELECT DISTINCT status FROM claims").fetchall() == [
        ("waiting",)
    ]
    conn.close()


def test_seed_command(capsys):
    runpy.run_module("backend.seed", run_name="__main__")
    assert "Seeded 25 claims, 50 policies, 49 customers and 3 handlers" in (
        capsys.readouterr().out
    )


def test_missing_database_is_created_on_first_use(tmp_path, monkeypatch, client):
    monkeypatch.setenv("UNDERCOVER_DB", str(tmp_path / "missing.db"))
    assert len(client.get("/api/claims").json()) == 25
    assert (tmp_path / "missing.db").exists()
