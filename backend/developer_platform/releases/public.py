"""Release coordinates are scoped to an app and an environment."""

from dataclasses import dataclass


@dataclass(frozen=True)
class Release:
    app: str
    environment: str
    number: int
    commit: str
    image: str
    settings: str
    timeout_seconds: int


class ReleaseBook:
    def __init__(self, snapshots: list[Release]):
        self._records = {}
        for release in snapshots:
            key = (release.app, release.environment, release.number)
            if key in self._records:
                raise ValueError("Release coordinates are immutable")
            self._records[key] = release

    def get(self, app: str, environment: str, number: int) -> Release:
        return self._records[app, environment, number]
