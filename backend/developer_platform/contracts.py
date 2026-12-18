"""Wire contracts of the local workspace."""

from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field


class Marker(BaseModel):
    digest: str | None = None
    release: int
    settings: str
    status: int


class Route(BaseModel):
    generation: int
    operation: str | None
    weight42: int
    sequence: int


class Observation(BaseModel):
    route: Route
    production: Marker
    probes: dict[str, Marker]
    staging: Marker


class Snapshot(BaseModel):
    digest: str | None = None
    revision: str
    number: int
    artifact: str
    settings: str
    secret_ref: str
    template: str


class Review(BaseModel):
    baseline: Snapshot | None
    candidate: Snapshot
    gates: list[str]
    steps: list[int]
    strategy: str
    target: str
    generation: int
    actor: str
    action: str | None = None
    replicas: int | None = None
    capacity: int | None = None
    health_path: str | None = None
    port: int | None = None
    recovery: int | None = None
    settings_diff: dict[str, str | None] | None = None


class Prepared(BaseModel):
    id: UUID
    review: Review
    expires_at: datetime
    hash: str


class Facts(BaseModel):
    phase: str
    actor: str | None = None
    plan: str | None = None
    evidence: int | None = None
    route: Route | None = None
    probes: dict[str, Marker] | None = None
    counts: dict[str, int] | None = None
    weights: dict[str, int] | None = None
    metrics: dict[str, dict[str, float | None]] | None = None


class Activity(BaseModel):
    event: int
    kind: str
    payload: Facts
    happened_at: datetime


class Entry(BaseModel):
    id: UUID
    phase: str
    created_at: datetime
    finished: bool


class Operation(Entry):
    actor: str
    baseline: int
    candidate: int
    strategy: str
    generation: int
    step: int
    review: Review
    events: list[Activity]
    attempts: int | None
    error: str | None


class Service(BaseModel):
    name: str
    team: str
    repository: str
    branch: str
    owner: str


class Listing(Service):
    relationship: str
    role: str
    stable: int | None
    phase: str
    health: str
    operation_id: UUID | None
    managed: bool
    staging: int | None


class LocalWorkspace(BaseModel):
    app: Service
    target: str
    stable: int
    candidate: int
    allowed: bool
    observed: Observation | None
    observed_at: datetime | None
    evidence: int | None
    operation: Operation | None
    history: list[Entry]


class EmptyWorkspace(BaseModel):
    app: Service
    target: None


class Accepted(BaseModel):
    id: UUID
    url: str


class ImportRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    team: str
    repository: str
    branch: str = Field(pattern="^main$")
    port: int = Field(ge=1024, le=65535)
    health_path: str = Field(pattern=r"^/[a-zA-Z0-9_/-]{1,70}$")
    replicas: int = Field(ge=1, le=4, default=4)


class Draft(BaseModel):
    model_config = ConfigDict(extra="forbid")
    marker: str = Field(pattern="^[a-zA-Z0-9_-]{1,32}$")


class Build(BaseModel):
    id: int
    sha: str
    digest: str | None
    status: str
    error: str | None
    attempts: int


class ManagedObservation(BaseModel):
    operation: str | None
    generation: int
    sequence: int
    counts: dict[str, int]
    weights: dict[str, int]
    healthy: dict[str, int]
    metrics: dict[str, dict[str, float | None]]
    since: float
    production: Marker | None


class Environment(BaseModel):
    target: str
    url: str | None
    allowed: bool
    stable: Snapshot | None
    previous: int | None
    operation: Operation | None
    observed: ManagedObservation | None
    strategies: dict[str, list[int]]
    blocker: str | None
    history: list[Entry]


class Imported(BaseModel):
    app: Service
    builds: list[Build]
    staging: Environment
    production: Environment
