"""Pilot entry points. Keep the fixture deployment loops and identities out."""

import os
import time

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from sqlalchemy import text

from . import __version__
from .database import UnitOfWork

if os.environ.get("PLATFORM_MODE") != "pilot":
    raise RuntimeError("Pilot mode required")

app = FastAPI(title="Developer Platform", version=__version__, openapi_url=None)


@app.middleware("http")
async def reject_fixture_headers(request: Request, call_next):
    if "x-local-actor" in request.headers or "x-workspace" in request.headers:
        return JSONResponse(
            status_code=403, content={"detail": "Local identity rejected"}
        )
    return await call_next(request)


@app.get("/healthz")
def health():
    with UnitOfWork() as u:
        # Check an application table without exposing any data or identity.
        u.db.execute(text("SELECT event FROM delivery.outbox LIMIT 0"))
    return {"ready": True}


def publish():
    # Only project committed events until pilot authorization and runtime are ready.
    with UnitOfWork() as u:
        u.delivery.publish()
        u.commit()


if __name__ == "__main__":
    while True:
        publish()
        time.sleep(1)
