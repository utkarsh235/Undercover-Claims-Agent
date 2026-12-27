import pytest
from fastapi.testclient import TestClient

from agent import main
from backend.db import seed
from backend.main import app


@pytest.fixture(autouse=True)
def backend(tmp_path, monkeypatch):
    """Point the agent at an in-process backend with a freshly seeded database.

    The client is not entered as a context manager, so the app's startup (which
    fails any run left running) does not run on each request.
    """
    path = tmp_path / "undercover.db"
    monkeypatch.setenv("UNDERCOVER_DB", str(path))
    seed(path)
    monkeypatch.setattr(main, "backend", lambda: TestClient(app))
    monkeypatch.setattr(main, "RETRY_DELAY", 0)
    return TestClient(app)
