"""Eligibility for ECS pilot plans. Inputs are observed capabilities, never UI choices."""

import re
from dataclasses import dataclass

from .domain import Conflict
from .policy import capacity


@dataclass(frozen=True)
class Pause:
    deployment: str
    hook: str
    exposure: int


@dataclass(frozen=True)
class Prerequisites:
    controller: str
    strategy: str
    replicas: int
    running: int
    task_limit: int
    empty: bool = False
    restricted: bool = False
    verified_baseline: bool = False
    paired_routing: bool = False
    pauses: tuple[Pause, ...] = ()
    timeout_restores: bool = False
    canary: tuple[float, int] | None = None  # first percentage, minutes
    revision_metrics: bool = False
    rolling: tuple[int, int] | None = None  # healthy minimum, maximum


@dataclass(frozen=True)
class SettingsChange:
    previous_digest: str
    candidate_digest: str
    previous_marker: str
    candidate_marker: str


def validate_ecs_strategy(
    strategy: str, target: Prerequisites, *, settings: SettingsChange | None = None
) -> int:
    """Return required peak tasks or block review. Never modify service topology."""
    native = {
        "initial": "ROLLING",
        "rolling": "ROLLING",
        "blue-green": "BLUE_GREEN",
        "canary": "CANARY",
        "canary-safe": "CANARY",
    }
    if strategy not in native:
        raise Conflict("Unsupported ECS pilot strategy")
    if target.controller != "ECS":
        raise Conflict("Requires the ECS deployment controller")
    if target.strategy != native[strategy]:
        raise Conflict("Review a separate service topology change before this release")
    if settings is not None:
        if strategy == "initial":
            raise Conflict("Settings-only deployment needs a previous release")
        if (
            not re.fullmatch(r"sha256:[a-f0-9]{64}", settings.previous_digest or "")
            or settings.previous_digest != settings.candidate_digest
        ):
            raise Conflict(
                "Settings-only deployment must retain the pinned image digest"
            )
        if (
            not settings.previous_marker
            or not settings.candidate_marker
            or settings.previous_marker == settings.candidate_marker
        ):
            raise Conflict("Settings-only deployment needs a new settings marker")
    if target.replicas < 1:
        raise Conflict("A positive desired task count is required")
    peak = capacity(strategy, target.replicas)
    if target.task_limit < peak:
        raise Conflict(f"Requires capacity for {peak} tasks")
    if strategy == "initial":
        if not target.empty or target.running != 0 or target.verified_baseline:
            raise Conflict("Initial requires a confirmed empty environment")
        if not target.restricted:
            raise Conflict("Initial needs restricted ingress until verification")
        return peak

    if strategy != "rolling":
        _validate_paired(strategy, target)
    if (
        target.empty
        or not target.verified_baseline
        or target.running != target.replicas
    ):
        raise Conflict("Verify one healthy baseline and its recovery snapshot")
    if strategy == "rolling" and target.rolling != (100, 125):
        raise Conflict("Rolling requires 100% minimum and 125% maximum capacity")
    return peak


def _validate_paired(strategy: str, target: Prerequisites) -> None:
    if not target.paired_routing or not target.restricted:
        raise Conflict(
            "Provision paired target groups, a private test rule and an ECS routing role separately"
        )
    if strategy != "blue-green":
        if target.canary != (5, 10):
            raise Conflict("Canary requires 5% exposure and a ten-minute dwell")
        if strategy == "canary-safe" and not target.revision_metrics:
            raise Conflict(
                "Canary-Safe requires fresh aligned request, error and p95 data by revision"
            )
    weights = (0,) if strategy == "blue-green" else (0, 5)
    if (
        tuple(p.exposure for p in target.pauses) != weights
        or len({p.deployment for p in target.pauses}) != 1
        or len({p.hook for p in target.pauses}) != len(weights)
        or any(not p.deployment or not p.hook for p in target.pauses)
    ):
        points = " and ".join(f"{weight}%" for weight in weights)
        raise Conflict(f"Verify distinct pause IDs for {points} on the same deployment")
    if not target.timeout_restores:
        raise Conflict("Verify rollback on pause timeout")
