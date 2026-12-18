"""One observed, idempotent transition for a managed deployment."""

import time

from .database import UnitOfWork
from .delivery.policy import Window, baseline_matches, pools
from .delivery.rollout import Event
from .runtime.runner import Unavailable, call


def evaluate(op, progress, current, now, invoke=call):
    review = op.review
    strategy = op.strategy
    rolling = strategy == "rolling"
    n = review["replicas"]

    def result(kind, phase, obs=current):
        return Event(kind, phase), obs

    if current["generation"] > op.generation or (
        current["generation"] == op.generation and current["operation"] != str(op.id)
    ):
        return result("ConflictingRoute", "blocked")
    if op.phase == "preflight":
        if not baseline_matches(current, review["baseline"], op.generation - 1, n):
            return result("ConflictingRoute", "blocked")
        try:
            invoke(
                "prepare",
                target=op.target,
                expected=current,
                snapshot=review["candidate"],
                previous=review["baseline"],
                replicas=n,
                count=1 if rolling else n,
            )
        except Unavailable as exc:
            if "Conflicting" in str(exc):
                return result("ConflictingRoute", "blocked")
            return result("CandidateRejected", "rejected")
        progress["index"] = 1
        return result("PreflightPassed", "shifting")
    index = progress["index"]
    expected = review["steps"][index]
    current_target = current["operation"] == str(op.id)
    if op.phase in ("shifting", "promoting", "restoring"):
        restore = op.phase == "restoring"
        seq = 100 if restore else index
        if not current_target and (
            restore
            or index > 1
            or not baseline_matches(current, review["baseline"], op.generation - 1, n)
        ):
            return result("ConflictingRoute", "blocked")
        if (
            current_target
            and current["sequence"] != seq
            and not restore
            and current["sequence"] != seq - 1
        ):
            return result("ConflictingRoute", "blocked")
        if current_target and current["sequence"] == seq:
            updated = current
        else:
            state = {
                "operation": str(op.id),
                "generation": op.generation,
                "sequence": seq,
                "pools": pools(review, 0 if restore else expected),
                "rolling": rolling,
            }
            try:
                updated = invoke(
                    "apply",
                    target=op.target,
                    expected=current,
                    state=state,
                    discard=restore,
                )
            except Unavailable as exc:
                if restore or "Conflicting" in str(exc):
                    return result("RecoveryBlocked", "blocked")
                return result(
                    "ReadinessFailed", "restoring" if index > 1 else "rejected"
                )
        if restore:
            return result("RouteRestored", "checking_recovery", updated)
        if index == len(review["steps"]) - 1:
            return result("TrafficSwitched", "verifying", updated)
        if rolling:
            return result("BatchReplaced", "batch", updated)
        return result(
            "CanaryExposed", "paused" if strategy == "canary" else "analyzing", updated
        )
    if not current_target or current["sequence"] != (
        100 if op.phase == "checking_recovery" else index
    ):
        return result("ConflictingRoute", "blocked")
    live = current.get("production")
    all_healthy = current["counts"] == current["healthy"]
    if op.phase in ("checking_recovery", "verifying"):
        recovery = op.phase == "checking_recovery"
        snap = review["baseline" if recovery else "candidate"]
        matches = (
            not live
            if not snap
            else (
                live
                and live["release"] == snap["number"]
                and live["settings"] == snap["settings"]
                and live["digest"] == snap["digest"]
                and live["status"] == 200
                and current["healthy"].get(str(snap["number"])) == n
            )
        )
        if all_healthy and matches:
            if recovery:
                return (
                    result("RecoveryVerified", "recovered")
                    if snap
                    else result("FirstReleaseWithdrawn", "rejected")
                )
            return result("ReleaseVerified", "verified")
        return result("VerificationFailed", "blocked" if recovery else "restoring")
    if (
        not all_healthy
        or not live
        or (live["status"] != 200 and op.phase != "analyzing")
    ):
        return result("CheckFailed", "restoring")
    if op.phase == "paused":
        return None, current
    if op.phase == "analyzing":
        decision = Window().evaluate(
            now - current["since"], current["metrics"], op.baseline, op.candidate
        )
        if decision == "hold":
            return None, current
        if decision == "restore":
            return result("CanaryGateFailed", "restoring")
    progress["index"] += 1
    return result("BatchHealthy" if rolling else "CanaryGatePassed", "shifting")


def advance(op, after_shift=None):
    current = call("inspect", target=op.target)
    with UnitOfWork() as u:
        if not u.delivery.owns(op):
            return
        name, env = op.target.split(".")
        if op.phase not in ("restoring", "checking_recovery") and not u.access.permits(
            op.actor, u.catalog.get(name).team, env
        ):
            u.delivery.checkpoint(op, Event("PermissionRevoked", "blocked"), {})
            u.commit()
            return
        progress = u.delivery.progress(op.id)
    event, obs = evaluate(op, progress, current, time.time())
    if after_shift and (obs["operation"], obs["sequence"]) != (
        current["operation"],
        current["sequence"],
    ):
        after_shift()
    with UnitOfWork() as u:
        eid = u.runtime.record(op.target, obs)
        u.delivery.save_progress(op.id, progress)
        u.delivery.checkpoint(
            op,
            event,
            {
                "evidence": eid,
                "counts": obs["counts"],
                # The initial observation can belong to an older weighted rollout.
                "weights": {} if op.strategy == "rolling" else obs["weights"],
                "metrics": obs["metrics"],
            },
            delay=0.35,
        )
        u.commit()
