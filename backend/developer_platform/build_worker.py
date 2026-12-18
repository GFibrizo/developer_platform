"""Watch trusted heads and publish verified images independently of rollout polling."""

import logging
import time

from sqlalchemy.exc import SQLAlchemyError

from .database import UnitOfWork
from .delivery.domain import Conflict
from .local import confirm
from .managed import prepare_change
from .runtime.runner import call

log = logging.getLogger("builds")


def discover(u, app, sha):
    source = u.catalog.source(app, lock=True)
    if not source:
        return
    generation = u.catalog.track(app, sha)
    if generation:
        u.builds.queue(app, sha, generation)


def complete(u, build, digest, error=None):
    source = u.catalog.source(build.app, lock=True)
    obsolete = source.generation != build.generation or source.head != build.sha
    status = "superseded" if obsolete else ("failed" if error else "built")
    if u.builds.finish(build, status, digest, error) and status == "built":
        u.releases.bind(digest, digest)
    return status


def stage(app, observed):
    target = app + ".staging"
    with UnitOfWork() as u:
        actor = u.catalog.get(app).owner
        previous = u.delivery.current(target)
        if previous and not previous.finished:
            return
        build = u.builds.history(app)[0]
        if build.status != "built":
            return
        state = u.delivery.target(target)
        u.runtime.record(target, observed)
        plan = prepare_change(
            u, actor, target, "stage", "blue-green" if state.stable else "initial"
        )
        confirm(u, actor, plan.id, "merge-" + str(build.id))
        u.builds.staged(build)
        u.commit()


def sync():
    heads = call("heads")
    with UnitOfWork() as u:
        sources = u.catalog.sources()
        for s in sources:
            if s.app in heads:
                discover(u, s.app, heads[s.app])
        u.commit()
    with UnitOfWork() as u:
        build = u.builds.claim()
        u.commit()
    if build:
        try:
            pin = call("build", app=build.app, sha=build.sha)["digest"]
            head = call("heads")[build.app]
        except (ValueError, OSError) as exc:
            with UnitOfWork() as u:
                complete(u, build, None, str(exc)[:200])
                u.commit()
        else:
            with UnitOfWork() as u:
                discover(u, build.app, head)
                complete(u, build, pin)
                u.commit()
    for s in sources:
        for env in ("staging", "production"):
            target = s.app + "." + env
            obs = call("inspect", target=target)
            with UnitOfWork() as u:
                u.runtime.record(target, obs)
                u.commit()
            if env == "staging":
                stage(s.app, obs)


def main():
    while True:
        try:
            sync()
        except (OSError, ValueError, SQLAlchemyError, Conflict, PermissionError) as exc:
            log.warning("Source refresh deferred: %s", exc)
        time.sleep(2)
