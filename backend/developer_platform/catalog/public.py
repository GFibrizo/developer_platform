"""Public catalog query. Immutable registration, independent of release state."""

from dataclasses import dataclass


@dataclass(frozen=True)
class App:
    name: str
    team: str
    repository: str
    branch: str
    environments: tuple[str, ...]


def sample_app() -> App:
    return App(
        "orders-api",
        "Fulfillment",
        "fulfillment/orders-api",
        "main",
        ("production", "staging"),
    )
