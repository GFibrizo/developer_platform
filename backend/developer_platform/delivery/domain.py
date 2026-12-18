"""The delivery aggregate has no HTTP, storage or cloud dependencies."""

from dataclasses import dataclass
from enum import StrEnum


class Conflict(ValueError):
    """The reviewed operation cannot run against this state."""


class Signal(StrEnum):
    HEALTHY = "healthy"
    MISSING = "missing"
    FAILED = "failed"


class Phase(StrEnum):
    RUNNING = "running"
    HELD = "held"
    REJECTED = "rejected"
    RECOVERED = "recovered"
    VERIFIED = "verified"


@dataclass(frozen=True)
class Strategy:
    key: str
    name: str
    steps: tuple[int, ...]
    unit: str
    description: str
    production_update: bool = True

    def __post_init__(self):
        if (
            not self.steps
            or self.steps[0] != 0
            or any(a >= b for a, b in zip(self.steps, self.steps[1:]))
        ):
            raise ValueError("Exposure must start at zero and increase")
        if self.unit == "%" and self.steps[-1] != 100:
            raise ValueError("Traffic must finish at 100 percent")


@dataclass(frozen=True)
class Plan:
    target: str
    baseline: int
    candidate: int
    strategy: Strategy
    generation: int
    actor: str

    def __post_init__(self):
        if not self.strategy.production_update or self.target != "production":
            raise Conflict(
                "This operation requires a different environment or workflow"
            )
        if self.baseline == self.candidate:
            raise Conflict("This release is already live")


@dataclass(frozen=True)
class CheckRecorded:
    release: int
    step: int
    signal: Signal
    phase: Phase


@dataclass
class Deployment:
    plan: Plan
    step: int = 0
    phase: Phase = Phase.RUNNING

    @property
    def active(self) -> bool:
        return self.phase in (Phase.RUNNING, Phase.HELD)

    def check(self, signal: Signal) -> CheckRecorded:
        if not self.active:
            raise Conflict("Deployment has finished")
        checked = self.step
        if signal == Signal.MISSING:
            self.phase = Phase.HELD
        elif signal == Signal.FAILED:
            # The demo models a verified return to baseline in a single step.
            self.phase = Phase.RECOVERED if self.step else Phase.REJECTED
        elif signal != Signal.HEALTHY:
            raise ValueError("Unknown check result")
        elif self.step == len(self.plan.strategy.steps) - 1:
            self.phase = Phase.VERIFIED
        else:
            self.step += 1
            self.phase = Phase.RUNNING
        return CheckRecorded(self.plan.candidate, checked, signal, self.phase)
