"""Compose catalog, access, release and delivery contracts for imported local apps."""

import os

from .delivery.domain import Conflict
from .delivery.policy import METHODS, baseline_matches, capacity, compile_review
from .local import authorize
from .runtime.runner import Unavailable, call

REPOS = {
    "Fulfillment": ("shipping-api", "inventory-api", "pricing-api"),
    "Platform": ("metrics-api", "reports-api"),
}


def repositories(u, actor):
    member = u.access.get(actor)
    if not member or not u.access.permits(actor, member.team, "staging"):
        raise PermissionError("Only developers and maintainers may import a repository")
    return [
        {
            "team": member.team,
            "name": app,
            "repository": member.team.lower() + "/" + app,
            "branch": "main",
            "port": 8080,
            "health_path": "/healthz",
        }
        for app in REPOS[member.team]
        if not u.catalog.get(app)
    ]


def register(u, actor, req, head):
    desired = next(
        (
            r
            for r in repositories(u, actor)
            if r["repository"] == req.repository and r["team"] == req.team
        ),
        None,
    )
    if not desired:
        raise Conflict("Repository already connected or unavailable to this team")
    if (
        sum(
            1
            for s in u.catalog.sources()
            if s.repository.startswith(req.team.lower() + "/")
        )
        >= 3
    ):
        raise Conflict("Team quota reached")
    name = desired["name"]
    u.catalog.register(name, req.team, req.repository, req.branch, actor)
    u.catalog.connect(name, req.repository, req.port, req.health_path, req.replicas)
    for env in ("staging", "production"):
        u.delivery.register(name + "." + env, 0)
    generation = u.catalog.track(name, head)
    u.builds.queue(name, head, generation)
    return u.catalog.get(name)


def target_info(u, actor, target):
    name, _, env = target.partition(".")
    if env not in {"staging", "production"}:
        raise Conflict("Unknown environment")
    authorize(u, actor, name, env)
    source = u.catalog.source(name)
    if not source:
        raise Conflict("No managed runtime for this application")
    return source, env


def options(source, env, stable):
    if not stable:
        return {"initial": METHODS["initial"]}
    if env == "staging":
        return {"blue-green": METHODS["blue-green"]}
    choices = {}
    for strategy, steps in METHODS.items():
        if strategy == "initial":
            continue
        try:
            capacity(strategy, source.replicas)
        except Conflict:
            continue
        choices[strategy] = steps or list(range(source.replicas + 1))
    return choices


def snapshot(u, src, env, number):
    if not number:
        return None
    return dict(**u.releases.get(src.app, env, number), health_path=src.health_path)


def prepare_change(u, actor, target, action, strategy, config_id=None):
    src, env = target_info(u, actor, target)
    app = src.app
    state = u.delivery.target(target, lock=True)
    last = u.delivery.current(target)
    if last and not last.finished:
        raise Conflict("A deployment is already in progress")
    baseline = snapshot(u, src, env, state.stable)
    if action == "retry":
        if not last or last.phase not in ("rejected", "recovered"):
            raise Conflict("No failed deployment to retry")
        candidate = snapshot(u, src, env, u.delivery.operation(last.id).candidate)
    elif action == "rollback":
        old = u.delivery.previous(target, state.stable)
        if not old:
            raise Conflict("No verified release to restore")
        candidate = snapshot(u, src, env, old.baseline)
    else:
        if action == "stage" and env == "staging":
            current = u.builds.history(app)[0]
            if not current.digest or current.status not in (
                "built",
                "staged",
                "staging",
            ):
                raise Conflict("No verified build")
            rev, artifact, settings = current.sha, current.digest, "stage-1"
        elif action == "promote" and env == "production":
            staging = u.delivery.target(app + ".staging")
            staged = snapshot(u, src, "staging", staging.stable)
            if not staged:
                raise Conflict("Verify staging first")
            rev, artifact, settings = (
                staged["revision"],
                staged["artifact"],
                baseline["settings"] if baseline else "prod-1",
            )
        elif action == "config" and baseline:
            draft = u.builds.config(config_id, actor, target)
            if not draft or draft.baseline != state.stable:
                raise Conflict("Stale or missing configuration draft")
            rev, artifact, settings = (
                baseline["revision"],
                baseline["artifact"],
                draft.marker,
            )
        else:
            raise Conflict("Action is incompatible with this environment")
        number = u.releases.resolve(app, env, rev, artifact, settings).number
        candidate = snapshot(u, src, env, number)
    review = compile_review(
        action,
        target,
        strategy,
        baseline,
        candidate,
        src.replicas,
        src.health_path,
        src.port,
    )
    return u.delivery.preview(target, actor, strategy, review)


def validate_candidate(u, p):
    review = p.review
    app, _env = p.target.split(".")
    if review["action"] == "promote":
        stage = u.delivery.target(app + ".staging", lock=True)
        if (
            u.releases.get(app, "staging", stage.stable).digest
            != review["candidate"]["digest"]
        ):
            raise Conflict("Staging changed. Review the latest release.")
    if review["action"] == "stage":
        source = u.catalog.source(app, lock=True)
        if source.head != review["candidate"]["revision"]:
            raise Conflict("Newer commit available")
    obs = u.runtime.latest(p.target)
    if not obs or not obs.fresh or obs.data["generation"] > p.generation:
        raise Conflict("Missing or stale route evidence")
    if not baseline_matches(
        obs.data, review["baseline"], p.generation, review["replicas"]
    ):
        raise Conflict("The observed baseline changed")


def resources(target, review):
    try:
        return call(
            "check",
            target=target,
            snapshots=[s for s in (review["baseline"], review["candidate"]) if s],
        )
    except (Unavailable, OSError) as exc:
        raise Conflict("Cannot verify release dependencies. " + str(exc)) from exc


def environment(u, src, actor, env, operation):
    t = src.app + "." + env
    state = u.delivery.target(t)
    row = u.delivery.current(t)
    previous = u.delivery.previous(t, state.stable)
    obs = u.runtime.latest(t)
    team = u.catalog.get(src.app).team
    allowed = u.access.permits(actor, team, env)
    return {
        "target": t,
        "url": f"http://127.0.0.1:{os.getenv('APP_PORT', '8090')}/{src.app}/{env}"
        if state.stable
        else None,
        "allowed": allowed,
        "stable": snapshot(u, src, env, state.stable),
        "previous": previous.baseline if previous else None,
        "operation": operation(u, actor, row.id) if row else None,
        "observed": obs.data if obs and obs.fresh else None,
        "strategies": options(src, env, state.stable) if allowed else {},
        "blocker": "Rolling needs an extra replica slot. The 125% maximum requires four replicas."
        if src.replicas < 4 and env == "production"
        else None,
        "history": [dict(r) for r in u.delivery.recent(t)],
    }
