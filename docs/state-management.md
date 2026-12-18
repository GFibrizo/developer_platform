# State management and recovery

[Overview](../README.md) · [Architecture](architecture.md) · [Bounded contexts](bounded-contexts.md) · [Recovery tests](testing.md#state-and-recovery-drills)

**Decision record · Proposed MVP design · 2026-12-16**

The target platform is **hybrid**. The Next.js server, FastAPI replicas and Python workers are replaceable. PostgreSQL holds durable business state and pending work. The runtime reports what is actually serving traffic. Closing a browser or replacing a process must leave a confirmed deployment recoverable.

**Implemented locally.** The [Compose workspace](local-development.md) persists snapshots, approvals, leases, observations, domain events and outbox messages in PostgreSQL. Git heads, build leases, settings versions and rollout checkpoints also live in PostgreSQL. The [worker](../backend/developer_platform/worker.py) reconciles the fixture proxy and [local runner](../runner/serve.py) after interruption. Git repositories, registry blobs and routes persist in Docker volumes. The runner reconstructs active replicas from the route snapshot. Samples and injected faults are transient. A restarted Canary-Safe gate needs fresh samples within its original deadline. The [separate demo API](../backend/developer_platform/api.py) retains its original process-local simulation and resets on restart. The remaining sections describe the broader target design. See the [task tracker](implementation-plan.md) for current coverage.

## Who owns each fact?

Use one PostgreSQL database per installation, with a schema for each bounded context that needs persistence. This keeps deployment and backups simple. The trade-off is a shared database failure domain. If it becomes unavailable, suspend new changes and reconcile unfinished work after recovery. Existing applications must keep serving independently of the platform.

| Context and proposed schema | Owned records | Key rule |
| --- | --- | --- |
| Catalog · `catalog` | Applications, environment registrations, team and repository references | The target identity stays stable across releases. |
| Releases · `releases` | Builds, configuration versions, release snapshots | An immutable release pins the image digest, settings, template and secret version references. |
| Delivery · `delivery` | Plans, target generations, verified baselines, deployments, checkpoints, jobs, idempotency keys and audit history | At most one active change per environment. A successful final verification advances the baseline. |
| Runtime · `runtime` | Provider bindings, resource IDs, timestamped observations and health checks | The provider is authoritative for live routing. A stored observation can expire. |
| Access · `access` | Identity mappings, teams, roles and memberships | Resolve access again when confirming and executing a plan. |

The environment view in the [architecture](architecture.md#internal-model) combines these facts through public contracts. A Delivery checkpoint can pin the evidence used in a decision even after Runtime has newer observations. Each module owns its migrations and private ORM models. Use stable identifiers across modules and keep SQL queries inside the owning schema.

## Three different answers to “what is live?”

Consider a Canary-Safe promotion of `orders-api` in production.

| Question | Recorded answer during the canary |
| --- | --- |
| What did the maintainer approve? | **Desired** — Deliver release 42 using Canary-Safe. The current checkpoint permits 5% exposure. |
| What is the runtime doing? | **Observed** — The route weights are 95% for 41 and 5% for 42. Display the observation time and measure actual requests separately. |
| What can we restore? | **Last verified** — Release 41 with its original configuration. Recheck that the image, template and secret versions are available. |

Show both versions during the rollout. If observations expire, display the last observation time and mark current routing unknown. Insufficient samples hold the checkpoint until the approved timeout action. A failed check after exposure triggers the approved recovery path. Report recovery only after verifying the previous route and endpoint. A first deployment has no recovery baseline.

See the [deployment state machine](architecture.md#deploy-and-observe) and [strategy-specific checks](deployment-strategies.md) for the transitions, timings and evidence requirements.

## How a confirmed change survives a restart

The API and private worker are two entry points into one Python modular monolith. The API records intent. The worker performs authorized actions and records the results. Neither process needs to keep a workflow alive in memory.

1. **Review and confirm.** Recheck the actor, policy, plan expiry, baseline, observed evidence and expected generation. Use optimistic concurrency and a database constraint to prevent competing active deployments. An identical confirmation retry returns its existing operation. Reject conflicting reuse of a request key.
2. **Commit once.** A Delivery Unit of Work consumes the plan, reserves the generation, saves the operation, appends the audit record and schedules the first step in one PostgreSQL transaction. Return the operation ID after commit. A failed transaction leaves no runnable step.
3. **Claim work.** A worker claims a due step with a short lease and `FOR UPDATE SKIP LOCKED`. Record the attempt, generation and stable correlation ID. Commit before calling Docker or AWS. Recheck ownership and generation before mutating anything.
4. **Observe and checkpoint.** Save provider operation and hook IDs when available, requested and observed routing, evidence, decision, deadline and next check time. Condition writes on the current lease and generation. Use provider idempotency keys where available. A database lease cannot cancel an external request already in flight.
5. **Reconcile.** Reclaim expired work and inspect the runtime before repeating an action. If the worker dies after the 5% shift but before recording it, the next worker should recognize the same rollout, recover its checkpoint and resume observation. If identity or routing is ambiguous, block further changes and surface the evidence for an operator. Periodic reconciliation also detects manual drift.

The worker can receive the same work more than once. Deduplicate by operation and step. Respect provider-owned rollback and traffic changes. After a database restore, inspect the runtime before allowing writes.

## Persistence decisions and trade-offs

| Choice for the MVP | Reason |
| --- | --- |
| Plain Python aggregates, value objects and state machines | Keep deployment rules testable without a database, HTTP server or cloud provider. |
| Repository interfaces and a Unit of Work, with SQLAlchemy 2 and Alembic as proposed adapters | Keep loading, saving and transaction boundaries explicit. Run schema migrations as part of one backend release. |
| Relational current state plus append-only audit records and domain events | Serve current status directly and preserve the timeline. Reconstructing each aggregate by replaying every event would add complexity to the pilot. |
| Lightweight CQRS | Separate commands from read projections in the same application and database. Avoid a second read store until measurements justify one. |
| PostgreSQL jobs and a transactional outbox for durable cross-context events | A job schedules a specific action. An outbox row records a versioned event in the originating transaction. The worker dispatches it after commit and consumers deduplicate by event ID. Synchronous results can stay in process. |

Within Delivery, keep aggregate logic, policy and events in the domain layer. Application handlers coordinate commands, queries and repository contracts. Private infrastructure adapters implement persistence and dispatch. HTTP handlers validate Pydantic inputs. Other modules use the [published boundary](bounded-contexts.md#implementation-rules). The current small modules can grow into these layers as persistence arrives.

**Deferred options.** Revisit full event sourcing if historical reconstruction becomes a core requirement, Redis if measured cache pressure warrants it, Kafka if independent consumers require a replayable stream, and Temporal if maintaining long-running workflows becomes costly. None is required for the first durable deployment.

## Browser and operation state

| Kind | Proposed handling |
| --- | --- |
| Server data | Poll active operations through the API. TanStack Query is a candidate for caching and invalidation. Scope caches by viewer, permissions and target. Refetch on reload and clear stale data on identity changes. |
| UI and navigation | React hooks for dialogs, drafts and selections. Use URL parameters for shareable filters and operation links. Keep local appearance preferences in the browser. Consider Zustand only if unrelated components need substantial shared UI state. |
| Live updates | Start with polling. Evaluate Server-Sent Events if polling latency or cost becomes a problem. Reconnect by fetching a fresh snapshot. |
| Operational evidence | Load authorized events, probe results and release snapshots for the selected operation. Preserve the recorded traffic split separately from the latest route. Read-only inspection starts no work. |

## Local, AWS and workload state

Use the same domain contracts and recovery drills in both environments. Keep their data, credentials and artifact trust separate.

| State | Local target | AWS target |
| --- | --- | --- |
| Platform records and jobs | PostgreSQL in Docker with a persistent volume | RDS for PostgreSQL with backups and restore drills |
| Source and images | Git fixture and local OCI registry | GitHub and Amazon ECR |
| Running tasks and routes | Docker and local proxy | ECS on Fargate and ALB |
| Secret values | Local development adapter | Secrets Manager |
| Object storage, if needed | S3-compatible storage | S3 |

The pilot deploys **stateless HTTP services**. These applications may use existing external data stores. A future Resources context could provision PostgreSQL, Redis, DynamoDB, object storage, queues or persistent volumes. Application database migrations need a separate compatibility and recovery plan. Restoring an image and configuration cannot undo database writes, schema changes or messages already sent.

The first implementation milestone is a persisted deployment that survives a worker crash during a traffic shift. The [recovery drills](testing.md#state-and-recovery-drills) define how to verify it.
