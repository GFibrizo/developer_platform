"""Local fixture API. Compose only publishes this on loopback."""

import os
from uuid import UUID

from fastapi import FastAPI, Header, HTTPException, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError

from . import __version__, managed
from .contracts import (
    Accepted,
    Draft,
    EmptyWorkspace,
    Imported,
    ImportRequest,
    Listing,
    LocalWorkspace,
    Operation,
    Prepared,
    Service,
)
from .database import UnitOfWork
from .delivery.domain import Conflict
from .delivery.rollout import STRATEGIES
from .local import TARGET, authorize, confirm, prepare
from .runtime.runner import call

if os.environ.get("PLATFORM_MODE") != "local":
    raise RuntimeError("The fixture API is limited to local mode")

app = FastAPI(title="Platform · Local PostgreSQL", version=__version__)


class Preview(BaseModel):
    strategy: str
    action: str = "promote"
    config_id: UUID | None = None


@app.middleware("http")
async def local_only(request: Request, call_next):
    if request.method != "GET" and request.headers.get("x-workspace") != "local":
        return JSONResponse(
            status_code=403, content={"detail": "Local workspace header required"}
        )
    request.state.actor = request.headers.get("x-local-actor", "maintainer")
    return await call_next(request)


@app.exception_handler(Conflict)
def conflict(request, exc):
    return JSONResponse(status_code=409, content={"detail": str(exc)})


@app.exception_handler(PermissionError)
def forbidden(request, exc):
    return JSONResponse(status_code=403, content={"detail": str(exc)})


def operation(u, actor, op_id):
    row = u.delivery.operation(op_id)
    if not row:
        raise HTTPException(404, "No operation")
    authorize(u, actor, row.target.split(".")[0])
    return {
        **{k: v for k, v in row.items() if k not in {"lease", "request_key"}},
        "events": [dict(e) for e in u.delivery.activity(row.id)],
    }


@app.get("/healthz")
def health():
    with UnitOfWork() as u:
        return {"ready": u.db.scalar(text("SELECT 1")) == 1}


@app.get("/v1/apps", response_model=list[Listing])
def apps(request: Request):
    with UnitOfWork() as u:
        member = u.access.get(request.state.actor)
        if not member:
            raise PermissionError("No local identity")
        result = []
        for entry in u.catalog.visible(member.team, u.access.shared(member.actor)):
            target = entry.name + ".production"
            t = u.delivery.target(target)
            stage = u.delivery.target(entry.name + ".staging")
            op = u.delivery.current(target)
            obs = u.runtime.latest(target)
            fresh = obs.data if obs and obs.fresh else {}
            live = fresh.get("production") or {}
            status = live.get("status")
            health = (
                (
                    "unknown"
                    if not status
                    else "healthy"
                    if status == 200
                    else "unhealthy"
                )
                if t and t.stable
                else "unreleased"
            )
            result.append(
                dict(
                    **entry,
                    relationship="owned"
                    if member.actor == entry.owner
                    else "collaborating",
                    role=member.role if member.team == entry.team else "viewer",
                    stable=(t.stable or None) if t else None,
                    staging=(stage.stable or None)
                    if stage
                    else fresh.get("staging", {}).get("release"),
                    health=health,
                    phase=op.phase if op else "none",
                    operation_id=op.id if op else None,
                    managed=bool(stage),
                )
            )
        return result


@app.get("/v1/repositories")
def sources(request: Request):
    with UnitOfWork() as u:
        return managed.repositories(u, request.state.actor)


@app.post("/v1/apps", status_code=201, response_model=Service)
def import_app(command: ImportRequest, request: Request):
    actor = request.state.actor
    with UnitOfWork() as u:
        if not any(
            r["repository"] == command.repository and r["team"] == command.team
            for r in managed.repositories(u, actor)
        ):
            raise Conflict("Repository not available for this team")
    try:
        heads = call("heads")
        head = heads[command.repository.split("/")[-1]]
    except (OSError, ValueError, KeyError) as exc:
        raise Conflict("Git branch or Dockerfile unavailable") from exc
    try:
        with UnitOfWork() as u:
            entry = managed.register(u, actor, command, head)
            u.commit()
            return dict(entry)
    except IntegrityError as exc:
        raise Conflict("Repository already imported") from exc


@app.get("/v1/apps/{name}", response_model=LocalWorkspace | EmptyWorkspace | Imported)
def workspace(name: str, request: Request):
    actor = request.state.actor
    with UnitOfWork() as u:
        entry = authorize(u, actor, name)
        source = u.catalog.source(name)
        if source:
            return {
                "app": dict(entry),
                "builds": [dict(b) for b in u.builds.history(name)],
                **{
                    env: managed.environment(u, source, actor, env, operation)
                    for env in ("staging", "production")
                },
            }
        target = f"{name}.production"
        t = u.delivery.target(target)
        if not t:
            return {"app": dict(entry), "target": None}
        c = u.delivery.current(target)
        obs = u.runtime.latest(target)
        return {
            "app": dict(entry),
            "target": target,
            "stable": t.stable,
            "candidate": 42 if t.stable == 41 else 41,
            "allowed": u.access.permits(actor, entry.team, "production"),
            "observed": obs.data if obs and obs.fresh else None,
            "observed_at": obs.observed_at if obs else None,
            "evidence": obs.id if obs else None,
            "operation": operation(u, actor, c.id) if c else None,
            "history": [dict(item) for item in u.delivery.recent(target)],
        }


@app.get("/v1/operations/{op_id}", response_model=Operation)
def read_operation(op_id: UUID, request: Request):
    with UnitOfWork() as u:
        return operation(u, request.state.actor, op_id)


@app.get("/v1/environments/{target}/strategies")
def choices(target: str, request: Request):
    with UnitOfWork() as u:
        if target != TARGET:
            src, env = managed.target_info(u, request.state.actor, target)
            return managed.options(src, env, u.delivery.target(target).stable)
        authorize(u, request.state.actor, "orders-api", "production")
        return STRATEGIES


@app.post("/v1/environments/{target}/configs", status_code=201)
def configure(target: str, command: Draft, request: Request):
    with UnitOfWork() as u:
        managed.target_info(u, request.state.actor, target)
        state = u.delivery.target(target)
        if not state.stable:
            raise Conflict("Deploy a release before changing settings")
        draft = u.builds.draft(
            target, state.stable, request.state.actor, command.marker
        )
        u.commit()
        return dict(draft)


@app.post("/v1/environments/{target}/plans", response_model=Prepared)
def preview(target: str, command: Preview, request: Request):
    with UnitOfWork() as u:
        if target == TARGET:
            result = prepare(u, request.state.actor, target, command.strategy)
        else:
            result = managed.prepare_change(
                u,
                request.state.actor,
                target,
                command.action,
                command.strategy,
                command.config_id,
            )
        u.commit()
    if target != TARGET:
        managed.resources(target, result.review)
    return dict(result)


@app.post("/v1/plans/{plan_id}/confirm", status_code=202, response_model=Accepted)
def accept(
    plan_id: UUID,
    request: Request,
    idempotency_key: str = Header(min_length=1, max_length=128),
):
    actor = request.state.actor
    with UnitOfWork() as u:
        p = u.delivery.plan(plan_id)
        if p and p.actor == actor and p.target != TARGET:
            authorize(u, actor, *p.target.split("."))
            replay = u.delivery.replay(actor, idempotency_key, plan_id)
            if replay:
                return {"id": replay.id, "url": f"/v1/operations/{replay.id}"}
    facts = (
        managed.resources(p.target, p.review)
        if p and p.actor == actor and p.target != TARGET
        else None
    )
    with UnitOfWork() as u:
        if facts:
            u.runtime.record(p.target, facts)
        op = confirm(u, request.state.actor, plan_id, idempotency_key)
        u.commit()
        return {"id": op.id, "url": f"/v1/operations/{op.id}"}


@app.post("/v1/operations/{op_id}/approve", status_code=202)
def approve(op_id: UUID, request: Request):
    with UnitOfWork() as u:
        op = operation(u, request.state.actor, op_id)
        authorize(u, request.state.actor, *op["target"].split("."))
        u.delivery.approve(op_id, request.state.actor)
        u.commit()
        return {"id": op_id}
