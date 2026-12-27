import pytest

from backend.db import seed
from evals import run


@pytest.fixture(autouse=True)
def database(tmp_path, monkeypatch):
    """Give every test a freshly seeded database and its own results folder."""
    path = tmp_path / "undercover.db"
    monkeypatch.setenv("UNDERCOVER_DB", str(path))
    monkeypatch.setattr(run, "RESULTS", tmp_path / "results")
    seed(path)
    return path
