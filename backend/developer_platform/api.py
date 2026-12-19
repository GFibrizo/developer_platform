"""Composition root and HTTP boundary for one local, single-user demo."""

import os
from dataclasses import dataclass
from threading import Lock

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict

from . import __version__
from .catalog.public import App, sample_app
from .delivery.public import STRATEGIES, Conflict, Delivery, Overview, Signal, Strategy
from .releases.public import Release, ReleaseBook


@dataclass(frozen=True)
class Workspace:
    app: App
    delivery: Overview
    stable: Release
    candidate: Release
    staging: Release
    strategies: tuple[Strategy, ...]


class Command(BaseModel):
    model_config = ConfigDict(extra="forbid")
    revision: str


class Start(Command):
    strategy: str


class Check(Command):
    signal: Signal


def create_app() -> FastAPI:
    if os.environ.get("PLATFORM_MODE") == "pilot":
        raise RuntimeError("Local fixtures are disabled in pilot mode")
    api = FastAPI(title="Developer Platform · Local simulation", version=__version__)
    catalog = sample_app()
    releases = ReleaseBook(
        [
            Release(catalog.name, "production", 41, "8d03c31", "1cc2", "prod-12", 3),
            Release(catalog.name, "production", 42, "a9ce217", "b73e", "prod-13", 5),
            Release(catalog.name, "staging", 57, "a9ce217", "b73e", "stage-18", 5),
        ]
    )
    delivery = Delivery()
    lock = Lock()

    def workspace() -> Workspace:
        state = delivery.read()
        return Workspace(
            catalog,
            state,
            releases.get(catalog.name, "production", state.stable),
            releases.get(catalog.name, "production", state.candidate),
            releases.get(catalog.name, "staging", 57),
            STRATEGIES,
        )

    @api.exception_handler(Conflict)
    async def conflict(_request: Request, exc: Conflict):
        return JSONResponse(status_code=409, content={"detail": str(exc)})

    @api.get("/v1/demo")
    def read() -> Workspace:
        with lock:
            return workspace()

    @api.post("/v1/demo/confirm")
    def confirm(command: Start) -> Workspace:
        with lock:
            delivery.start(command.revision, command.strategy, "Demo maintainer")
            return workspace()

    @api.post("/v1/demo/check")
    def check(command: Check) -> Workspace:
        with lock:
            delivery.check(command.revision, command.signal)
            return workspace()

    @api.post("/v1/demo/reset")
    def reset(command: Command) -> Workspace:
        nonlocal delivery
        with lock:
            if delivery.read().revision != command.revision:
                raise Conflict("The demo changed. Refresh before resetting.")
            delivery = Delivery()
            return workspace()

    return api


app = create_app()
