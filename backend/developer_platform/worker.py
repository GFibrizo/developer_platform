"""A single tick can be run independently. Durable state always lives outside this process."""

import logging
import os
import time

from sqlalchemy.exc import OperationalError

from .database import UnitOfWork
from .delivery.domain import Conflict
from .delivery.rollout import Event, Rollout
from .local import TARGET, confirm, prepare
from .runtime.local import LocalRuntime

log = logging.getLogger("worker")


def refresh(runtime):
    facts = runtime.observe()
    with UnitOfWork() as u:
        u.delivery.target(TARGET, lock=True)
        u.runtime.record(TARGET, facts)
        # First boot exercises the same durable confirmation path as later retries.
        if u.delivery.current(TARGET) is None:
            plan = prepare(u, "maintainer", TARGET, "blue-green")
            confirm(u, "maintainer", plan.id, "fixture-initial-probe")
        u.commit()


def verify(marker, snapshot):
    return (
        marker["status"] == 200
        and marker.get("digest") == snapshot.get("digest")
        and marker["release"] == snapshot["number"]
        and marker["settings"] == snapshot["settings"]
    )


def permits(u, op):
    return u.access.permits(
        op.actor, u.catalog.get(op.target.split(".")[0]).team, "production"
    )


def work(op, runtime, after_shift=None):
    if "action" in op.review:
        from .managed_worker import advance

        return advance(op, after_shift)
    rollout = Rollout(
        op.baseline, op.candidate, op.strategy, op.phase, op.generation, str(op.id)
    )
    facts = runtime.observe()
    route = facts["route"]
    already = op.phase in rollout.shifts and rollout.matches(route, op.phase)
    with UnitOfWork() as u:
        if not u.delivery.owns(op):
            return
        if op.phase != "restoring" and not permits(u, op):
            u.delivery.checkpoint(op, Event("PermissionRevoked", "blocked"), {})
            u.commit()
            return
    if op.phase in rollout.shifts and not already and rollout.can_shift(route):
        destination = "baseline" if op.phase == "restoring" else "candidate"
        expected = op.review[destination]
        if not verify(facts["probes"][str(expected["number"])], expected):
            event = {
                "shifting": Event("CandidateRejected", "rejected"),
                "promoting": Event("CheckFailed", "restoring"),
                "restoring": Event("RecoveryBlocked", "blocked"),
            }[op.phase]
        else:
            runtime.shift(route, rollout.desired_route())
            if after_shift:
                after_shift()
            facts = runtime.observe()
            event = rollout.decide(facts["route"], True, True)
    else:
        candidate = verify(facts["probes"][str(op.candidate)], op.review["candidate"])
        serving = facts["production"]
        expected = op.review[
            "candidate"
            if op.phase == "verifying"
            or (op.phase == "paused" and serving["release"] == op.candidate)
            else "baseline"
        ]
        event = rollout.decide(route, candidate, verify(serving, expected))
    with UnitOfWork() as u:
        eid = u.runtime.record(op.target, facts)
        u.delivery.checkpoint(op, event, dict(evidence=eid, **facts), delay=1)
        u.commit()


def tick(runtime, after_shift=None):
    with UnitOfWork() as u:
        u.delivery.publish()
        op = u.delivery.claim()
        u.commit()
    if not op:
        return False
    try:
        work(op, runtime, after_shift)
    except (OSError, ValueError) as exc:
        with UnitOfWork() as u:
            u.delivery.checkpoint(op, None, {}, delay=2, error=str(exc)[:160])
            u.commit()
    return True


def main():
    if os.environ.get("PLATFORM_MODE") == "pilot":
        raise RuntimeError("Local fixtures are disabled in pilot mode")
    from threading import Thread

    from .build_worker import main as builds

    Thread(target=builds, daemon=True).start()
    logging.basicConfig(level=logging.INFO)
    runtime = LocalRuntime()
    refresh_at = 0
    while True:
        try:
            tick(runtime)
            if time.monotonic() >= refresh_at:
                refresh(runtime)
                refresh_at = time.monotonic() + 5
        except (OperationalError, Conflict, OSError, ValueError) as exc:
            log.warning("Reconciliation pending: %s", exc)
            time.sleep(1)
        time.sleep(0.35)


if __name__ == "__main__":
    main()
