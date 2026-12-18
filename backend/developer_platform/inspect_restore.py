"""Read-only check for a restored local workspace. Never execute or enqueue a change."""

from sqlalchemy import text

from .database import UnitOfWork
from .delivery.policy import baseline_matches as managed_matches
from .local import TARGET, baseline_matches
from .runtime.local import LocalRuntime
from .runtime.runner import call


def main():
    facts = LocalRuntime().observe()
    with UnitOfWork() as u:
        u.db.execute(text("SET TRANSACTION READ ONLY"))
        state = u.delivery.target(TARGET)
        snapshot = u.releases.get("orders-api", "production", state.stable)
        op = u.delivery.current(TARGET)
        matches = baseline_matches(state, snapshot, facts) and (not op or op.finished)
        print("BASELINE VERIFIED" if matches else "RECONCILIATION REQUIRED")
        print("Saved release", state.stable, "observed route", facts["route"])
        saved = []
        for source in u.catalog.sources():
            for env in ("staging", "production"):
                target = source.app + "." + env
                state = u.delivery.target(target)
                snap = (
                    u.releases.get(source.app, env, state.stable)
                    if state.stable
                    else None
                )
                op = u.delivery.current(target)
                saved.append((state, snap, source.replicas, not op or op.finished))
    for state, snap, replicas, idle in saved:
        try:
            facts = call("inspect", target=state.target)
            matches = idle and managed_matches(facts, snap, state.generation, replicas)
        except (ValueError, OSError):
            matches = False
        print(
            state.target, "BASELINE VERIFIED" if matches else "RECONCILIATION REQUIRED"
        )


if __name__ == "__main__":
    main()
