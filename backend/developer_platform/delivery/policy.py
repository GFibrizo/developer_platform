"""Pure planning and decisions for the multi-service local driver."""

from dataclasses import dataclass

from .domain import Conflict

METHODS = {
    "initial": [0, 100],
    "blue-green": [0, 100],
    "canary": [0, 5, 100],
    "canary-safe": [0, 5, 100],
    "rolling": [],
}


def baseline_matches(facts, baseline, generation, replicas):
    if facts["generation"] > generation:
        return False
    live = facts["production"]
    if not baseline:
        return not live and not facts["counts"]
    expected = {str(baseline["number"]): replicas}
    return (
        bool(live)
        and facts["counts"] == facts["healthy"] == expected
        and live.get("release") == baseline["number"]
        and live.get("status") == 200
        and all(live.get(k) == baseline[k] for k in ("digest", "settings", "revision"))
    )


@dataclass(frozen=True)
class Window:
    dwell: int = 4
    deadline: int = 45
    minimum: int = 5

    def evaluate(self, elapsed, metrics, baseline, candidate):
        if elapsed >= self.deadline:
            return "restore"
        if elapsed < self.dwell:
            return "hold"
        old, new = (metrics.get(str(n), {}) for n in (baseline, candidate))
        if any(
            m.get("requests", 0) < self.minimum or m.get("p95") is None
            for m in (old, new)
        ):
            return "hold"
        if new["errors"] / new["requests"] > old["errors"] / old[
            "requests"
        ] + 0.005 or new["p95"] > max(25, old["p95"] * 1.25):
            return "restore"
        return "promote"


def capacity(strategy, replicas):
    if strategy == "rolling":
        maximum = replicas * 125 // 100
        if maximum <= replicas:
            raise Conflict(
                "Rolling needs a spare slot at 100% minimum and 125% maximum capacity"
            )
        return maximum
    return replicas if strategy == "initial" else 2 * replicas


def compile_review(action, target, strategy, baseline, candidate, replicas, path, port):
    if not baseline and strategy != "initial":
        raise Conflict("First deployment requires Initial")
    if baseline and strategy == "initial":
        raise Conflict("Initial requires an empty environment")
    if strategy not in METHODS:
        raise Conflict("Unsupported strategy")
    if target.endswith(".staging") and strategy not in {"initial", "blue-green"}:
        raise Conflict("Staging uses Initial or Blue-Green")
    if baseline and candidate["number"] == baseline["number"]:
        raise Conflict("This release is already live")
    steps = list(range(replicas + 1)) if strategy == "rolling" else METHODS[strategy]
    gates = ["Private readiness", "Verify endpoint, digest and settings"]
    if strategy == "canary":
        gates.insert(1, "Maintainer approval at 5%")
    if strategy == "canary-safe":
        gates.insert(
            1,
            "5 requests per pool · 4s dwell · 45s rollback deadline · compare errors and p95",
        )
    if strategy == "rolling":
        gates.insert(1, "100% healthy minimum · 125% maximum capacity")
    return {
        "action": action,
        "baseline": baseline,
        "candidate": candidate,
        "replicas": replicas,
        "port": port,
        "capacity": capacity(strategy, replicas),
        "steps": steps,
        "health_path": path,
        "gates": gates,
        "recovery": baseline["number"] if baseline else None,
        "settings_diff": {
            "before": baseline["settings"] if baseline else None,
            "after": candidate["settings"],
        },
    }


def pools(review, exposure):
    old, new = review["baseline"], review["candidate"]
    n = review["replicas"]
    if review["strategy"] == "rolling":
        return [
            {"snapshot": snap, "count": count}
            for snap, count in [(old, n - exposure), (new, exposure)]
            if count
        ]
    return [
        {"snapshot": snap, "count": n, "weight": pct}
        for snap, pct in [(old, 100 - exposure), (new, exposure)]
        if snap and pct
    ]
