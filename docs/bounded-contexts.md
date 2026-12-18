# Python modular monolith · domain boundaries

[Overview](../README.md) · [System architecture](architecture.md) · [State and recovery](state-management.md) · [Rollout policies](deployment-strategies.md)

## Decision

Ship the backend as one Python package, one version and one migration history. The public API and private worker have different entry points and privileges. They call the same application services in process. The backend owns all business decisions. Next.js is a presentation client and has no access to domain repositories or AWS credentials.

Start with the business language. When someone says “release 42 failed”, the release is still an immutable snapshot. A **deployment** of that release failed a check. The **runtime** can independently report that 41 remains healthy. Separating these statements prevents a failed attempt from overwriting live status. This is the rationale for [bounded contexts](https://martinfowler.com/bliki/BoundedContext.html) here.

## Context map

| Context | Owns and enforces | Publishes | Current local implementation |
| --- | --- | --- | --- |
| Catalog | App identity, owning team, source binding and environment registration. An environment belongs to one app. | App summary and target identifiers, eventually `EnvironmentRegistered` | [Seeded catalog repository](../backend/developer_platform/catalog/repository.py) |
| Releases | Build provenance, immutable artifact and settings references, release snapshots. Release numbers are scoped by app and environment. | Snapshot by coordinate, eventually `ReleasePrepared` | [PostgreSQL snapshots and image bindings](../backend/developer_platform/releases/repository.py) |
| Delivery **(core)** | Reviewed intent, eligible strategies, deployment state and checkpoint decisions. A target has at most one active rollout. Only a final verified result advances the stable baseline. | Review and activity projections, `CheckRecorded` | [Rollout domain](../backend/developer_platform/delivery/rollout.py) and [ledger](../backend/developer_platform/delivery/repository.py) |
| Access | Identity mapping, team membership and environment permissions. Re-evaluate grants on every command. | Actor and time-bounded access decisions | [Local role fixtures](../backend/developer_platform/access/public.py). Company sign-in remains planned. |
| Runtime | Provider bindings, observed routing, task health, metric windows and observation timestamps. Distinguishes unknown from unhealthy. | Observations, eventually `RouteObserved` and `ProbeCompleted` | [HTTP adapter](../backend/developer_platform/runtime/local.py) for Docker fixtures and a persistent proxy. AWS is planned. |

The map describes language and ownership. These are modules of one deployable backend. Infrastructure concerns such as HTTP, migrations, logging and scheduling are adapters. A build currently belongs with release provenance. Split it out only if its lifecycle warrants its own model.

```mermaid
flowchart LR
  web["Next.js"] -->|HTTP| root["FastAPI composition root"]
  root -->|authorize| access["Access"]
  root -->|resolve app| cat["Catalog"]
  root -->|resolve snapshots| rel["Releases"]
  root -->|confirm plan| del["Delivery"]
  del -->|requested step| worker["Worker composition root"]
  worker -->|execute step| run["Runtime"]
  run -->|observation| worker
  worker -->|record check| del
```

The composition roots translate public responses into the receiving context's terms. For example, the app query combines Catalog ownership, Access grants, Delivery activity and Runtime observations. It returns a read-only view to the portal. Only the worker executes approved deployments.

## Implementation rules

- Each context exposes `public.py`. Import another context's public contracts only at composition roots. The current [dependency test](../backend/tests/test_platform.py) disallows cross-context imports inside the context packages. Pass stable IDs and read-only data between boundaries.
- Put invariants in plain Python entities, value objects and aggregates. Pin release identity to `(app, environment, number)`. A plan captures a baseline, candidate, actor, generation and strategy. Each call to the `Deployment` aggregate checks its phase before applying a signal and emitting a frozen event value.
- [FastAPI](https://fastapi.tiangolo.com/tutorial/bigger-applications/) and Pydantic validate transport data. They belong at the edge. Keep delivery rules independent of HTTP, database and provider exceptions. The current demo keeps the application service and in-memory adapter together in `delivery/public.py`. Introduce private `application.py`, repository protocols and `infrastructure/` inside the affected context when durable persistence arrives.
- Give each context its own PostgreSQL schema and migrations within the same release. Use SQLAlchemy and Alembic as proposed adapters. Repositories load aggregate roots. Do not share ORM entities, query another module's tables or cascade changes across schema boundaries.
- For a real confirmation, get a fresh authorization and runtime observation, then atomically verify Delivery's expected generation, consume the plan, save the deployment, append an audit event and enqueue its first step. Delivery owns this transaction. Hold no locks during provider calls. Consumers deduplicate by event or operation ID. Reconcile asynchronous progress against the provider.
- Before introducing a durable outbox, use in-process return values for synchronous results. For a cross-context side effect that must survive a crash, store a versioned event in the originating transaction and dispatch it from the worker. Never treat an in-memory callback as guaranteed delivery.

## Durable local path

The [database composition root](../backend/developer_platform/database.py) wires context-owned adapters into one explicit Unit of Work. The [local API](../backend/developer_platform/local_api.py) handles plan review and confirmation. A [worker](../backend/developer_platform/worker.py) claims jobs, observes the real proxy and persists decisions. The [local portal](../frontend/src/components/local-workspace.tsx) polls the resource endpoints using [generated types](../frontend/src/lib/local-schema.ts). See the [walkthrough](local-development.md).

## In-memory simulation example

1. The portal requests the current workspace. The [API composition root](../backend/developer_platform/api.py) combines an app registration, immutable snapshots and a delivery projection.
2. A maintainer reviews a Canary-Safe retry. The portal posts its strategy key and the revision it read. Delivery rejects unsupported strategies, stale revisions and overlapping operations. The local API uses an in-process lock and revision tokens. A second browser tab must refresh after another changes the demo.
3. During the simulation a healthy preflight moves exposure to 5%. Missing data holds that step. A failed probe before exposure rejects the candidate. A failure after exposure simulates a verified recovery. A final healthy observation promotes 42. The old snapshot remains available for a later rollback.
4. In the AWS implementation, separate request, observation and recovery phases replace simulated signals. A provider timeout causes reconciliation. Only verified recovery can end the incident.

## Contract with Next.js

The Next.js App Router shell renders the release workspace. Client components own transient controls, the review dialog and local appearance. Tailwind provides semantic tokens. Checked-in shadcn/ui primitives handle keyboard and focus behavior. The OpenAPI contract generates [TypeScript types](../frontend/src/lib/schema.ts). [The browser client](../frontend/src/lib/api.ts) uses them for request bodies and response types.

The demo exposes only `/v1/demo` and its `confirm`, `check` and `reset` subpaths. All callers share one disposable process. Keep it on loopback. The API in [the production design](architecture.md) adds authenticated resource-scoped endpoints, expiring reviewed plans, idempotency, persistent jobs and real observations. Never expose the demo check or reset commands in a production runtime.
