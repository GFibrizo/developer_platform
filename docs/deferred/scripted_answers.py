"""Archived simulator rules. Reference only, outside the platform runtime."""

from dataclasses import dataclass


@dataclass(frozen=True)
class Evidence:
    stable: int
    candidate: int
    active: bool
    held: bool
    current_step: str
    previous_timeout: int
    proposed_timeout: int


def explain(question: str, facts: Evidence) -> str:
    query = question.casefold()
    if facts.active:
        disposition = (
            "Waiting for missing evidence." if facts.held else "A check is pending."
        )
        return (
            f"Release {facts.candidate} is at {facts.current_step}. "
            f"Release {facts.stable} is the recovery point. {disposition}"
        )
    if any(word in query for word in ("diff", "chang", "compar", "timeout")):
        return (
            f"Release {facts.stable} uses a {facts.previous_timeout}-second timeout. "
            f"Release {facts.candidate} changes it to {facts.proposed_timeout} seconds. "
            "Both the image and settings change together."
        )
    if any(word in query for word in ("roll", "undo", "restore")):
        if facts.stable == 41:
            return "Release 41 is already live. No rollback is needed. You can review a retry of 42."
        return "Review a rollback to 41 to restore its image and 3-second timeout. No change has been made."
    if any(word in query for word in ("live", "health", "status", "running")):
        return f"Release {facts.stable} is verified in production. Release 57 is running in staging."
    if any(word in query for word in ("fail", "503", "why", "probe")):
        return (
            "The first attempt at release 42 returned HTTP 503 on /healthz before traffic moved. "
            f"Release {facts.stable} is live now. The check alone cannot establish a root cause."
        )
    return "I can explain the initial failure, compare changes, check what’s live or describe a rollback."
