# Architecture proposal

[Overview](../README.md) · [Portal prototype](portal.html) · [MVP](mvp.md) · [Test strategy](testing.md)

## Python modular monolith and Next.js portal

The backend is a single Python application organized by business capability. [Bounded contexts and contracts](bounded-contexts.md) defines ownership, dependencies, invariants and how the contexts communicate. The portal is a separate Next.js App Router application using TypeScript, Tailwind CSS and shadcn/ui.

The [local workspace](local-development.md) runs the portal, a PostgreSQL-backed API, private worker and isolated fixture services. The home page shows personal ownership, team access and explicit cross-team read grants. Imported Git fixtures run behind a dedicated process supervisor inside Docker. The API assembles reviews and the private worker executes them. Initial, Blue-Green, manual Canary, Canary-Safe and Rolling use real HTTP observations. The rest of this document describes the target system. The [state management decision record](state-management.md) explains ownership, transactions, crash recovery and deferred choices.

## The boundary that matters

Developers operate **apps**, **environments** and **releases**. The platform owns identity, decisions, history and observations. A runtime owns containers and traffic. Each workspace has exactly one configured runtime. A local demo uses Docker. The company's shared workspace uses AWS. The local workspace cannot address the AWS production environment.

A portal outage must not stop application traffic. A failed candidate must never make the UI claim that a healthy live release has failed.

```mermaid
flowchart TB
    person["Engineer"] --> portal["Next.js · shadcn/ui · Tailwind CSS"]
    portal --> api["FastAPI · authenticated commands and queries"]
    git["GitHub App"] -->|Signed events| api
    subgraph control["Control plane · one Python package"]
        api --> query["Authorized queries and release plans"]
        query --> db[("PostgreSQL")]
        api -->|Authorized intent and audit| db
        worker["Python worker"] <-->|Lease work and record observations| db
    end
    worker -->|Build request| build["Local builder or AWS CodeBuild"]
    build --> registry["Local registry or Amazon ECR"]
    worker --> runtime{"Configured runtime"}
    runtime --> local["Docker and local proxy"]
    runtime --> aws["Amazon ECS on Fargate"]
    local -->|Pull digest| registry
    aws -->|Pull digest| registry
    clients["AWS application clients"] --> alb["Application Load Balancer"]
    alb --> aws
```

## Small implementation, explicit ownership

| Part | Implementation | Responsibility |
| --- | --- | --- |
| Portal | Next.js App Router, TypeScript, shadcn/ui, Tailwind CSS and generated OpenAPI types | A team app list, a focused app page and one review panel. Poll active operations. Show how fresh the data is. |
| API | Python modular monolith with FastAPI at the HTTP boundary and plain Python domain models | Validate all requests. Construct reviewable plans and persist authorized intent. No permission to mutate ECS. |
| Worker | Private Python entry point in the same package and image | Execute approved work, drive builds, inspect the runtime and repair interrupted operations. Holds scoped deployment permissions. |
| State and jobs | PostgreSQL locally, RDS for PostgreSQL on AWS | Commit intent, an audit event and a pending step in one transaction. Claim due rows using short leases and `FOR UPDATE SKIP LOCKED`. Start without a separate message broker. |
| Delivery | Local Git fixture, Docker builder and registry in development. GitHub App, CodeBuild and ECR on AWS | Build one pinned commit. Record the verified digest. Promote that digest without rebuilding. |
| Runtime | Local proxy and containers, or ECS Fargate and an internal ALB | Run the app, route requests and report actual health. Link to local logs or CloudWatch by deployment. |

Deploy the Next.js server separately. The Python API and private worker run the same backend image with different entry points and task roles. Use one private RDS instance. Route the browser through a single origin. Forward `/api/v1/*` to FastAPI at `/v1/*` and serve the other routes from Next.js. The portal has no database or deployment credentials. Use company OIDC and a private ingress for humans. Expose only a narrow, signed GitHub webhook route through a separate ingress or use branch polling for the pilot. Keep the worker private.

**Trade-off.** Fargate avoids operating a cluster of worker nodes, but ALBs, idle tasks, networking, RDS and duplicate tasks during a rollout cost money. Start with one region and a shared ALB per environment with per-app host rules and target groups. Limit the pilot to its rule and target-group capacity. Revisit dedicated infrastructure for stronger isolation or growth. Keep local and sandbox runs short and separate.

## Portal design

The interface uses the [Next.js App Router](https://nextjs.org/docs/app/getting-started/installation), [shadcn/ui](https://ui.shadcn.com/docs/installation/next) components checked into the project and [Tailwind CSS](https://tailwindcss.com/docs/installation/framework-guides/nextjs). Use server components for the shell, client components for the release review, timeline and interactive controls, and generated FastAPI types at the HTTP boundary. Keep team-specific responses out of shared caches.

- **Hierarchy.** Team and app locate the user. The live version, candidate and action come first. Put provider identifiers and logs behind evidence links.
- **Visual system.** Geist for interface text, Geist Mono for references and technical values. Use neutral surfaces, violet for primary actions and consistent semantic colors paired with text or icons. Support keyboard navigation, light and dark themes, and a stacked phone layout.
- **Interaction.** Direct actions open an accessible review dialog. Render exposure steps from the API. The server owns eligibility and confirmation.
- **Delivery.** Build and type-check the portal independently. Regenerate the API contract after Python response or command changes. Avoid duplicating rollout rules in Next.js route handlers or server actions.

## Diagnose a deployment

| Portal view | Source | What the user can verify |
| --- | --- | --- |
| My apps | Catalog and Access | Ownership, team access and read-only collaborations. |
| Environment | Runtime observations and the last verified release | Which revision is serving, the time of the observation and whether it is still fresh. |
| Operation | Delivery activity and the recorded checks | Which candidate failed, how much traffic it received and whether the previous route was restored. |
| Compare changes | Immutable release snapshots | Changes to the commit, image, settings and secret version references. |
| Review | Delivery planner and Access | Eligible strategy, exposure, checks, recovery target and who can confirm the plan. |

Keep historical evidence separate from current status. For example, the operation can show that #42 failed its private check while the production panel shows #41 serving requests. A later successful probe does not change the record of the failure. Current routing becomes unknown when its observation expires. A preview starts no work. Confirmation rechecks permissions and current state before committing a job.

## Internal model

These are logical records and views. The environment view combines facts from several [owning contexts](state-management.md#who-owns-each-fact) through their public contracts.

| Record | Key fields and constraints |
| --- | --- |
| Team and membership | Company identity subject, team and role. A user may belong to several teams. No public tenant registration. |
| App | Team, immutable source ID, tracked branch and build settings. One stateless service per repository for the pilot. |
| Environment | Unique app and name, provider binding, desired generation, active operation, observed revision, routing, health and observation time. This is the equivalent of a Fury scope. |
| Build | Source SHA, spec hash, attempt, build ID, registry, digest and trust domain. Only verified AWS builds can be promoted on AWS. |
| Config version | Immutable settings, port, health path, resource limits and approved versioned secret references. |
| Release | Environment, image digest, config version and runtime template version. Retain the full resolved non-secret specification. |
| Plan | Action, actor, target, baseline, candidate, resolved rollout strategy, gate policy version, policy evidence, expiry and hash. Single use. |
| Rollout checkpoint | Operation, step, provider deployment and hook IDs, desired and observed routing, version-specific samples, gate result and deadline. Persist each provider decision once. |
| Operation and step | Generation, prior release, phase, attempt, lease, provider identity, next check and result. One active mutation per target. |
| Event | Append-only actor, source, app, environment, release, time, request, decision, observation and evidence ID. |

Git supplies source identity. The registry identifies image content. PostgreSQL owns desired state and history. The runtime owns observed routing. Show a timestamp and “unknown” when current health cannot be verified. Never replace an observed release with the requested release just because a job started.

## Release protocol

### Build and stage

1. Verify [GitHub webhook signatures and delivery IDs](https://docs.github.com/en/webhooks/using-webhooks/best-practices-for-using-webhooks). Match installation, repository and branch. Persist before acknowledging. Periodically re-read the tracked head so missing or delayed events cannot rewind staging.
2. Resolve a pinned SHA and the required CI checks for that SHA. Serialize intent generation per app. Use a platform-managed CodeBuild project with an authorized GitHub connection, a fixed build recipe and a per-app build role. Supply the exact [source version](https://docs.aws.amazon.com/codebuild/latest/APIReference/API_StartBuild.html). Run repository code only in the build environment. Keep deployment credentials and production secrets out of it.
3. Check the resolved source, success, expected ECR repository and image digest for the unique build. Retain eligible images. An older build finishing late becomes superseded. Resolve the newest eligible image with staging's config. Record the exact release that passed staging.
4. Local tests use the same records and checks with a local Git fixture and registry. The [testing plan](testing.md) separates real local container behavior from AWS SDK emulation.

### Review and confirm

A promotion combines the selected staging digest with **production's** versioned settings. A retry pins the failed release's exact inputs and requires fresh checks. A rollback selects an earlier verified release of the same target. The review shows current and proposed code, configuration changes, secret reference versions, blocking checks, actor and recovery point. Show “no previous release” on first deploy.

Recheck permission, policy, baseline, settings, evidence and expiry at confirmation and before execution. Reject a stale plan. Never replace it with a new plan silently. In one transaction reserve the environment generation, consume the plan, create the operation and record the actor. A confirmation retry with the same request key returns the same operation.

### Deploy and observe

The [strategy catalog](deployment-strategies.md) defines the local and ECS implementations for code and configuration changes. The plan determines the sequence of checkpoints. For traffic shifts repeat the check, shift and observation loop for each approved weight. A Rolling Update observes healthy tasks by revision instead. Report both serving versions during mixed traffic. Initial and Migration have separate preconditions.

```mermaid
stateDiagram-v2
    [*] --> Preparing
    Preparing --> Checking
    Checking --> Rejected: Unhealthy candidate
    Checking --> Switching: Checks pass
    Switching --> Verifying
    Verifying --> Checking: Another planned step
    Verifying --> Holding: Insufficient samples
    Holding --> Verifying: New observations
    Holding --> Restoring: Approved timeout action
    Verifying --> Succeeded: Route and endpoint verified
    Verifying --> Restoring: Confirmed failure with safe baseline
    Restoring --> Recovered: Prior release verified
    Switching --> Reconciling: Unknown outcome
    Verifying --> Reconciling: Missing observation
    Restoring --> Reconciling: Restore uncertain
    Reconciling --> Verifying: Candidate serving
    Reconciling --> Recovered: Restore verified
    Reconciling --> Blocked: Conflicting state
    Verifying --> Blocked: No safe recovery target
```

The following example shows the Blue-Green path.

| Step | Local implementation | AWS implementation |
| --- | --- | --- |
| Prepare | Start a private candidate container with the pinned image and settings. | Register the task definition for that digest and settings. Request an ECS-managed blue/green update for the service. Record deployment ARN and expected revision. |
| Check | Probe the candidate through the private Docker network. | Wait for target health. Use the restricted ALB test route and an ECS pause hook at `POST_TEST_TRAFFIC_SHIFT` with timeout action `ROLLBACK`. Verify the candidate before continuing. |
| Activate or reject | Switch the stable proxy route atomically on success. Otherwise keep the previous route. | Continue or roll back the paused deployment by deployment ARN and hook ID. ECS owns the listener shift. The worker never competes with ECS by editing listener weights. |
| Observe | Confirm the stable URL returns the candidate marker. | Inspect ECS deployment and task state, ALB routing and target health, then smoke-test the stable endpoint. Show “verifying” during the bake window. |
| Recover | Switch to a verified retained container or recreate it. | During an eligible deployment use native rollback. After completion, deploy the previous pinned task specification as a new, checked release. |

AWS documents [native blue/green deployments](https://docs.aws.amazon.com/AmazonECS/latest/developerguide/deployment-type-blue-green.html), [pause hooks](https://docs.aws.amazon.com/AmazonECS/latest/developerguide/pause-lifecycle-hooks.html) and [continuing or rolling back a paused deployment](https://docs.aws.amazon.com/AmazonECS/latest/APIReference/API_ContinueServiceDeployment.html). Verify these in the selected region and SDK version before committing to the pilot. Test traffic needs its own restricted network path. A special HTTP header alone does not authorize a caller.

**First deployment** has no prior revision. Bootstrap with the stable route restricted to the verifier. Release access only after health and endpoint verification. On failure keep access closed. Test this path separately from a blue/green update.

**Recovery limits.** Keep the current and previous known-good image, template and config snapshots. Recheck the availability of pinned secret versions. An unavailable dependency blocks restoration. Reverting an app cannot undo data writes, incompatible schema changes or messages sent to external systems.

### Failure handling

- Claim short leases on due steps, commit and release the database lock before cloud calls. Save the provider operation ID and a due time for the next observation. Reclaim expired leases. Use one active mutation per environment.
- Use stable correlation IDs and provider idempotency support where available. Recheck generation and lease before each write. A lease alone cannot fence an external API call. After a timeout, inspect named tasks, deployments and actual traffic. Block ambiguous changes instead of blindly replaying them.
- A periodic reconciliation pass refreshes observations, resumes unfinished operations and identifies manual cloud drift. A newer build can supersede a queued intent. Once a switch starts, settle it before starting another. Coordinate any recovery with ECS's own rollback state.
- Back up PostgreSQL. Rehearse a read-only restore and reconcile before enabling writes. Alert on stuck changes, stale observations and failed recovery.

## API and permissions

Use JSON over HTTPS. Scope every lookup by team. Require an idempotency key for mutations, bound to actor, route and body hash. Return the original result for an identical retry and reject conflicting reuse.

| Request | Result |
| --- | --- |
| `GET /v1/apps` and `GET /v1/apps/{id}` | Visible apps, actual and pending releases, owner, timestamps and permitted actions. |
| `POST /v1/apps` | Validate team and repo entitlements, branch, Dockerfile, port, health path and quota. Create targets and request the first stage. |
| `GET /v1/operations/{id}` | Step timeline, authorized evidence links, observed outcome and next actions. |
| `POST /v1/environments/{id}/configs` | Save a validated immutable settings draft. |
| `GET /v1/environments/{id}/strategies` | Compute allowed presets and explain prerequisites from target capabilities, policy and the viewer's role. |
| `POST /v1/environments/{id}/plans` | Compile a stage, retry, promotion, config change or rollback plan. Include strategy, exposure steps, gates, hash, expiry, blockers and diff. |
| `POST /v1/plans/{id}/confirm` | Human-only confirmation. Return 202 with operation URL, 403 for denial or 409 for stale or busy targets. |
| `POST /integrations/github/webhook` | Verify and deduplicate signed deliveries, then synchronize the branch. |

Viewers can read their team's apps and inspect authorized release evidence. An explicit collaboration grant gives read access to a specific app across teams. Developers can also import and change staging. Maintainers can review and confirm production changes. Platform operators provision guardrails. That role alone grants no production confirmation permission. Enforce the same checks on API requests and direct evidence URLs. Protect browser mutations against CSRF.

Use infrastructure as code for accounts, networking, cluster, baseline IAM, ALB, DNS and reusable app resources. Automate per-app provisioning through a constrained template. Keep ECS in charge of live traffic. Separate staging and production accounts where available. Use scoped task execution, app, build and deployment roles. Pin [Secrets Manager version IDs in task definitions](https://docs.aws.amazon.com/AmazonECS/latest/developerguide/secrets-envvar-secrets-manager.html). Keep secrets out of plans, telemetry and activity records.
