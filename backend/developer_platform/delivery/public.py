"""Published delivery commands, snapshots and the in-memory demo adapter."""

from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from secrets import token_urlsafe

from .domain import Conflict, Deployment, Phase, Plan, Signal, Strategy

__all__ = ["STRATEGIES", "Conflict", "Delivery", "Overview", "Signal", "Strategy"]

STRATEGIES = (
    Strategy(
        "canary-safe",
        "Canary-Safe",
        (0, 5, 100),
        "%",
        "Compare errors and p95 latency on 5% of requests before moving the rest.",
    ),
    Strategy(
        "blue-green",
        "Blue-Green",
        (0, 100),
        "%",
        "Verify a second pool privately, then switch all traffic at once.",
    ),
    Strategy(
        "canary",
        "Canary",
        (0, 5, 100),
        "%",
        "Observe 5% of requests for 10 minutes before switching the remainder.",
    ),
    Strategy(
        "rolling",
        "Rolling Update",
        (0, 1, 2, 3, 4),
        " tasks",
        "Replace four tasks incrementally. Task counts do not predict traffic share.",
    ),
    Strategy(
        "linear",
        "Linear",
        (0, 25, 50, 75, 100),
        "%",
        "Shift a quarter of traffic every five minutes after successful checks.",
    ),
    Strategy(
        "safe",
        "Safe Deployment",
        tuple(range(0, 101, 10)),
        "%",
        "Compare each 10% increment against the baseline before continuing.",
    ),
    Strategy(
        "initial",
        "Initial",
        (0, 100),
        "%",
        "First release only. Verify privately before opening access.",
        False,
    ),
    Strategy(
        "all-in",
        "All-In",
        (0, 1, 2),
        " stages",
        "Disposable environments only. Stop, replace and restart with downtime.",
        False,
    ),
    Strategy(
        "migration",
        "Migration",
        (0, 5, 100),
        "%",
        "Operators move the same release to a new runtime after dependency checks.",
        False,
    ),
)


@dataclass(frozen=True)
class Activity:
    title: str
    detail: str
    time: str
    status: str


@dataclass(frozen=True)
class Overview:
    revision: str
    initial: bool
    stable: int
    candidate: int
    action: str
    strategy: Strategy | None
    step: int | None
    held: bool
    history: tuple[Activity, ...]


class Delivery:
    """One seeded production target in a single local process."""

    def __init__(self):
        self._stable = 41
        self._operation: Deployment | None = None
        self._generation = 0
        self._revision = token_urlsafe(16)
        now = datetime.now(UTC)
        self._history = [
            Activity(
                "Production verified",
                "Release 41 · Stable route returned HTTP 200",
                (now - timedelta(minutes=1)).strftime("%H:%M"),
                "success",
            ),
            Activity(
                "Candidate 42 rejected",
                "GET /healthz returned HTTP 503 before traffic moved.",
                (now - timedelta(minutes=2)).strftime("%H:%M"),
                "failed",
            ),
            Activity(
                "Staging verified",
                "Release 57 · Image b73e passed its checks.",
                (now - timedelta(minutes=8)).strftime("%H:%M"),
                "success",
            ),
        ]

    def read(self) -> Overview:
        active = self._operation if self._operation and self._operation.active else None
        return Overview(
            self._revision,
            self._generation == 0,
            self._stable,
            42 if self._stable == 41 else 41,
            "Retry" if self._stable == 41 else "Roll back",
            active.plan.strategy if active else None,
            active.step if active else None,
            bool(active and active.phase == Phase.HELD),
            tuple(self._history),
        )

    def _validate(self, expected: str):
        if expected != self._revision:
            raise Conflict("Release state changed. Refresh and review again.")

    def _record(self, title: str, detail: str, status: str):
        self._revision = token_urlsafe(16)
        self._generation += 1
        self._history.insert(
            0, Activity(title, detail, datetime.now(UTC).strftime("%H:%M"), status)
        )
        del self._history[50:]

    def start(self, expected: str, strategy_key: str, actor: str):
        self._validate(expected)
        current = self.read()
        if current.strategy:
            raise Conflict("Another rollout is active")
        strategy = next((s for s in STRATEGIES if s.key == strategy_key), None)
        if strategy is None:
            raise Conflict("Unknown deployment strategy")
        plan = Plan(
            "production",
            current.stable,
            current.candidate,
            strategy,
            self._generation,
            actor,
        )
        self._operation = Deployment(plan)
        self._record(
            f"{current.action} started",
            f"{actor} · {strategy.name} · Release {plan.candidate}",
            "running",
        )

    def check(self, expected: str, signal: Signal):
        self._validate(expected)
        if not self._operation:
            raise Conflict("No rollout is active")
        event = self._operation.check(signal)
        strategy = self._operation.plan.strategy
        if event.phase == Phase.VERIFIED:
            self._stable = event.release
        title, status = {
            Phase.HELD: ("Waiting for evidence", "held"),
            Phase.REJECTED: ("Candidate rejected before exposure", "failed"),
            Phase.RECOVERED: (f"Release {self._stable} restored", "failed"),
            Phase.VERIFIED: (f"Release {event.release} verified", "success"),
            Phase.RUNNING: ("Checkpoint passed", "running"),
        }[event.phase]
        self._record(
            title, f"{strategy.name} · Check {event.step + 1} · {signal.value}", status
        )
