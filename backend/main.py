"""The UnderCover backend: the app, its startup and its routers."""

import logging
import os
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager, closing

from fastapi import FastAPI

from backend import claims, reference, runs
from backend.db import Db, connect

LOG_FORMAT = "%(asctime)s %(levelname)s %(name)s: %(message)s"


def configure_logging() -> None:
    """Log at UNDERCOVER_LOG_LEVEL (INFO by default), without per-request noise."""
    logging.basicConfig(
        level=os.getenv("UNDERCOVER_LOG_LEVEL", "INFO").upper(), format=LOG_FORMAT
    )
    logging.getLogger("httpx").setLevel(logging.WARNING)


@asynccontextmanager
async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
    """Recover from a restart before serving requests."""
    configure_logging()
    with closing(connect()) as db:
        runs.recover(db)
    yield


app = FastAPI(title="UnderCover", lifespan=lifespan)
app.include_router(claims.router)
app.include_router(runs.router)
app.include_router(reference.router)


@app.get("/api/health", operation_id="health")
def health(db: Db) -> dict[str, str]:
    """Check that the backend is running and can reach its database."""
    db.execute("SELECT 1").fetchone()
    return {"status": "ok"}
