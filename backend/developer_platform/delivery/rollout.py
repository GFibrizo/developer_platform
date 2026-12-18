"""Persistent deployment transitions. Observations are supplied by a runtime adapter."""

from dataclasses import dataclass

from .domain import Conflict

STRATEGIES = {"blue-green": [0, 100], "canary": [0, 5, 100]}
TERMINAL = {"verified", "rejected", "recovered"}


@dataclass(frozen=True)
class Event:
    kind: str
    phase: str


@dataclass(frozen=True)
class Rollout:
    baseline: int
    candidate: int
    strategy: str
    phase: str
    generation: int
    operation: str

    def __post_init__(self):
        if self.baseline == self.candidate or self.strategy not in STRATEGIES:
            raise Conflict("Invalid rollout")

    @property
    def shifts(self):
        return {
            "shifting": (1, STRATEGIES[self.strategy][1]),
            "promoting": (2, 100),
            "restoring": (3, 0),
        }

    def desired_route(self):
        sequence, exposure = self.shifts[self.phase]
        return {
            "generation": self.generation,
            "sequence": sequence,
            "operation": self.operation,
            "weight42": exposure if self.candidate == 42 else 100 - exposure,
        }

    def matches(self, route, phase):
        seq, pct = self.shifts[phase]
        return (
            route["operation"] == self.operation
            and route["generation"] == self.generation
            and route["sequence"] == seq
            and route["weight42"] == (pct if self.candidate == 42 else 100 - pct)
        )

    def baseline_route(self, route):
        return route["generation"] < self.generation and route["weight42"] == (
            100 if self.baseline == 42 else 0
        )

    def can_shift(self, route):
        if self.phase == "shifting":
            return self.baseline_route(route)
        if self.phase == "promoting":
            return self.matches(route, "shifting")
        return self.phase == "restoring" and (
            self.matches(route, "shifting") or self.matches(route, "promoting")
        )

    def decide(self, route, healthy, stable_healthy):
        if self.phase == "preflight" and self.baseline_route(route) and stable_healthy:
            return (
                Event("PreflightPassed", "shifting")
                if healthy
                else Event("CandidateRejected", "rejected")
            )
        if self.phase in self.shifts and self.matches(route, self.phase):
            if self.phase == "restoring":
                return Event("RouteRestored", "checking_recovery")
            if self.phase == "shifting" and self.strategy == "canary":
                return Event("CanaryExposed", "paused")
            return Event("TrafficSwitched", "verifying")
        if self.phase == "paused" and self.matches(route, "shifting"):
            if healthy and stable_healthy:
                return None
            return Event("CheckFailed", "restoring")
        if self.phase == "verifying" and self.matches(
            route, "promoting" if self.strategy == "canary" else "shifting"
        ):
            return (
                Event("ReleaseVerified", "verified")
                if healthy and stable_healthy
                else Event("CheckFailed", "restoring")
            )
        if (
            self.phase == "checking_recovery"
            and self.matches(route, "restoring")
            and stable_healthy
        ):
            return Event("RecoveryVerified", "recovered")
        return Event("ConflictingObservation", "blocked")
