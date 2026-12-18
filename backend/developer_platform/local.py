"""Application services composing the bounded contexts of the isolated workspace."""

from .delivery.domain import Conflict

TARGET = "orders-api.production"


def baseline_matches(state, snapshot, facts):
    live = facts["production"]
    return (
        facts["route"]["generation"] <= state.generation
        and facts["route"]["weight42"] == (100 if state.stable == 42 else 0)
        and live["release"] == state.stable
        and live["settings"] == snapshot["settings"]
        and live.get("digest") == snapshot.get("digest")
        and live["status"] == 200
    )


def authorize(u, actor, app, environment=None):
    entry = u.catalog.get(app)
    if not entry or not (
        u.access.permits(actor, entry.team, environment)
        or (
            environment is None
            and u.access.get(actor)
            and app in u.access.shared(actor)
        )
    ):
        raise PermissionError("No access to this resource")
    return entry


def prepare(u, actor, target, strategy):
    name, env = target.split(".")
    authorize(u, actor, name, env)
    state = u.delivery.target(target)
    current = u.delivery.current(target)
    if not state or (current and not current.finished):
        raise Conflict("Target unavailable or busy")
    review = {
        "baseline": dict(u.releases.get(name, env, state.stable)),
        "candidate": dict(u.releases.get(name, env, 42 if state.stable == 41 else 41)),
        "gates": [
            "Private health probe",
            "Stable route and settings",
            "Manual approval at 5%",
        ]
        if strategy == "canary"
        else ["Private health probe", "Stable route and settings"],
    }
    return u.delivery.preview(target, actor, strategy, review)


def confirm(u, actor, plan_id, key):
    p = u.delivery.plan(plan_id)
    if not p or actor != p.actor:
        raise PermissionError("Plan unavailable")
    authorize(u, actor, *p.target.split("."))
    state = u.delivery.target(p.target, lock=True)
    replay = u.delivery.replay(actor, key, plan_id)
    if replay:
        return replay
    if "action" in p.review:
        from .managed import validate_candidate

        validate_candidate(u, p)
        return u.delivery.confirm(plan_id, actor, key)
    latest = u.runtime.latest(p.target)
    if (
        not latest
        or not latest.fresh
        or not baseline_matches(state, p.review["baseline"], latest.data)
    ):
        raise Conflict("Refresh the baseline before confirming")
    return u.delivery.confirm(plan_id, actor, key)
