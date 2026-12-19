# MVP implementation plan

[Product scope](mvp.md) · [Architecture](architecture.md) · [Domain boundaries](bounded-contexts.md) · [State and recovery](state-management.md) · [Strategies](deployment-strategies.md) · [Test environments](testing.md)

**Goal** — An engineer imports a trusted HTTP service, gets a verified staging URL, promotes the same image through a reviewed production rollout, diagnoses a failed candidate and restores a verified release. Two teams at one company should be able to do this through the portal without a platform operator running commands for them.

**Current build** — All 18 M1 engineering tasks pass locally. [My apps](local-development.md#import-and-promote-a-service) lists services by ownership and team access. The [PostgreSQL ledger](../backend/developer_platform/delivery/repository.py) and [worker](../backend/developer_platform/worker.py) drive trusted Git imports, staging, promotion, settings changes, recovery and five rollout strategies. The [in-memory simulator](../backend/developer_platform/api.py) remains a separate mode. See the [local verification report](m1-verification.md).

## Milestones

| Milestone | Start when | Evidence required to exit |
| --- | --- | --- |
| [M0 · Validate the experience](#m0-validate-the-experience) | Now | A reproducible demo, a baseline and observed first-use results |
| [M1 · Deploy locally](#m1-deploy-locally) | M0.01 passes. Research can continue alongside engineering. | A real local deploy, failed candidate, retry, rollback and restart drill |
| [M3 · Deliver to AWS](#m3-deliver-to-aws) | M1 passes | A repeatable sandbox run from GitHub import through verified recovery |
| [M4 · Run the pilot](#m4-run-the-pilot) | M3 passes | Results from two teams and a recorded decision on expansion |

**Scope change** — The MVP uses deployment evidence, release comparisons and explicit review controls. [AI assistance](deferred/ai.md) moves after the MVP. Its original M2 identifiers are reserved so existing references to AWS and pilot tasks remain valid. No AI work blocks either milestone.

**Next work** — M3.03 passed. M3.01 and M3.02 passed their [local rehearsals](aws-emulator.md) and remain open for deferred AWS verification. M3.04 has a [local infrastructure rehearsal](aws-emulator.md#m304-pilot-infrastructure). Run `make test-aws` and `make test-pilot-portal` to repeat the checks. Live provisioning still depends on the sandbox and strategy checks. The uncoached M0.03 study and real M4.01 pilot measurements remain pending.

### Using this backlog

- Each checkbox names a task, a suggested lead and its prerequisites. A milestone number alone means its exit check passed. Tasks with satisfied prerequisites can run in parallel. A milestone closes when its tasks and exit check pass.
- The indented item under each task gives its acceptance criteria. Check the box only after attaching evidence to the task or its linked change. Record the revision, environment, command or drill, expected and observed result, and a link to a sanitized test report, trace or study note. Mark blocked tests as blocked.
- For each code change run the applicable [baseline checks](testing.md#check-the-current-implementation), add a regression test for the changed behavior and regenerate affected OpenAPI types. For persistence changes test migrations against both empty and previously seeded databases. For UI changes exercise the keyboard path, a phone viewport and desktop.
- Keep business rules in Python. Only the worker can execute approved runtime changes. Use the same backend package for API and worker, with separate entry points. A fixture, emulator or screenshot cannot close a task that calls for live provider evidence.

## M0 Validate the experience

- [x] **M0.01 · Make the demo reproducible** — Engineering · Start now
  - **Passed locally** — [Reproduction script](../scripts/check-demo.sh) on a clean source snapshot (no commits yet), Python 3.13 and Node 26. Six Python tests, five strategy tests, schema comparison, type check, build and [Chromium tests](../frontend/e2e/demo.spec.ts) at 1280 and 390 px passed. The offline prototype also exercises probe inspection, comparison, retry, rollback and reset.
  - From a clean checkout, run the documented Python and Node tests, regenerate the client contract with no diff, type-check and build the portal. Add a repeatable browser test that retries 42, holds at 5% on missing evidence, recovers 41 on failure and resets. Demonstrate the success and rollback path as well.

- [x] **M0.02 · Define the pilot and measurement protocol with local fixtures** — Product · Start now
  - **Fixture scope complete, real pilot pending** — [Synthetic teams and measurement protocol](pilot-baseline.md) are ready per the project owner. The real baseline is deferred to M4.01 and remains unmeasured.
  - Record two synthetic teams, including one outside the platform group, a service per team, a support role and rehearsal steps. Define start and stop events for staging time, diagnosis time, operator interventions and recovery. Mark all unavailable real-world measurements explicitly. The [pilot targets](mvp.md#pilot-decision) apply to real observations only.

- [ ] **M0.03 · Test the failed-release screen** — Product and Portal · After M0.01, M0.02
  - Give a first-time user the failed-release scenario without coaching. Record elapsed time, which release they think is live, the failed check and their next action. Show that an engineer can identify 41 as live, the failed probe on 42 and a safe next action within 60 seconds. If they cannot, fix the confusing interaction and repeat with a fresh participant. Reserve the five-person measurement for M4.

**Exit check** — Keep the anonymized observations, baseline and reproducible demo steps together. Confirm a maintainer can distinguish rejection before exposure from a rollback. Close M0 before signing off M1.

## M1 Deploy locally

### A. Persist and display real evidence

- [x] **M1.01 · Bootstrap the local workspace** — Platform · After M0.01
  - **Passed locally** — [Compose](../compose.yaml) and [Make targets](../Makefile) start a persistent workspace, an isolated runner and an opt-in simulator. [Disposable drill](../scripts/test-live.sh) starts with clean data and removes only its own volumes. No host Docker socket is mounted.
  - Provide documented start, stop and fixture-reset commands for Compose. Start Next.js, FastAPI, PostgreSQL with a persistent volume, a local registry, proxy and isolated runner. Health checks pass without GitHub or AWS credentials. Restart preserves data. Reset affects only the named demo workspace. Keep a separate opt-in simulation mode.

- [x] **M1.02 · Establish persistence and module boundaries** — Backend · After M1.01
  - **Passed locally** — [Alembic migration](../backend/migrations/versions/001_workspace.py), [Unit of Work](../backend/developer_platform/database.py) and [PostgreSQL tests](../backend/tests/test_persistence.py) cover fresh install, reopening seeded data, rollback and duplicate snapshots. Boundary tests now traverse nested modules.
  - Add context-owned migrations, SQLAlchemy repositories and a Unit of Work following the [ownership map](state-management.md#who-owns-each-fact). Migrate and reopen a seeded database without losing a record. Prove an exception rolls back all writes. Extend dependency tests to nested modules so domain code cannot import HTTP, ORM or provider adapters and contexts cannot access each other's internals.

- [x] **M1.03 · Implement Access with local identities** — Backend · After M1.02
  - **Passed for local fixtures** — [Role and direct evidence tests](../backend/tests/test_persistence.py) cover both teams and four roles. The fixture API requires local mode. Header-selected identities are a rehearsal aid only.
  - Seed two teams plus viewer, developer, maintainer and operator roles. Test the [permission matrix](architecture.md#api-and-permissions) through the API and direct evidence links. A viewer can read owned apps, a developer can change staging and only an authorized maintainer can confirm production. Operator status alone grants no production approval. Deny cross-team lookups without an explicit grant and reject demo identities outside local mode.

- [x] **M1.04 · Seed Catalog and Releases** — Backend · After M1.02
  - **Passed for local artifacts** — [Seed data](../backend/developer_platform/seed.py) and [immutable image bindings](../backend/migrations/versions/002_images.py) persist both environments. [Database tests](../backend/tests/test_persistence.py) reject edits and wrong artifact origins. AWS imports remain out of scope for the local API.
  - Register `orders-api`, its owner, staging and production. Save immutable releases 41 and 42 with image digests, settings, template and versioned secret references. The same release number may exist in another environment. Duplicate coordinates, edits to an existing snapshot and local artifacts presented as AWS builds are rejected.

- [x] **M1.05 · Build the controlled failure fixture** — Runtime · After M1.01
  - **Passed locally** — [Sample service and proxy](../local/service.py) use [pinned Docker images](../scripts/up.sh). The [live test](../frontend/e2e/local.spec.ts) checks the 503, healthy stable response, restored dependency and matching staging and candidate image IDs.
  - Run two pinned sample images behind the local proxy on an isolated network. The stable URL returns the release and configuration markers for 41. Candidate 42 passes staging and returns 503 on its private production probe while a synthetic dependency is unavailable. Restoring the dependency fixes the probe without modifying 42. The portal and sample apps have no Docker socket.

- [x] **M1.06 · Persist observations and expose queries** — Runtime and Backend · After M1.03, M1.04, M1.05
  - **Passed locally** — [Browser drill](../frontend/e2e/local.spec.ts) observes the real 503, stable 41 and the same operation after an API restart. The [database tests](../backend/tests/test_persistence.py) verify stale observations are reported as unknown.
  - Use the fixture runner to record a deployment attempt from the actual probe, route and response markers. Serve `GET /v1/apps`, `GET /v1/apps/{id}` and `GET /v1/operations/{id}` with evidence IDs and timestamps. Separate desired, observed and last verified state. A second API process reads the same failed attempt. Stale routing becomes unknown, while the verified baseline remains visible.

- [x] **M1.07 · Connect the release workspace** — Portal · After M1.06
  - **Passed locally** — [Browser tests](../frontend/e2e/home.spec.ts) covered owned and shared apps, deep links, access denial, offline, loading, empty and stale states in both themes. [The recovery test](../frontend/e2e/local.spec.ts) compared probe evidence and settings after the API restarted.
  - Use generated types in [the local portal](../frontend/src/components/local-workspace.tsx). From the team app list, open a deep link to the failed operation and compare code and settings. The release summary links to the recorded probe and shows the traffic split at that check. The production panel displays the latest observed route separately. Refresh after restarting FastAPI and see the same evidence. Test loading, empty, denied, stale and offline states in both themes.

**First demonstration** — Restart the API. Open the operation in a fresh browser. Show the private 503 for 42 and independently request the stable URL to verify 41. No manual simulation signal may supply either observation.

### B. Authorize and execute a release

- [x] **M1.08 · Compile immutable plans** — Delivery · After M1.07
  - **Passed locally** — [Planner](../backend/developer_platform/managed.py) and [local checks](../scripts/check-rollouts.py) cover all six actions, immutable reviews, incompatible methods, gating and confirmation replay.
  - Implement the environment `strategies` and `plans` endpoints. Preview Initial, staging, promotion, retry, configuration change and rollback through the same planner. Include the actor, target, baseline, candidate, settings diff, strategy, capacity, gates, recovery point, expiry and plan hash. Reject incompatible topology and unsupported strategies. Editing a reviewed input requires a new plan. Preview starts no job.

- [x] **M1.09 · Make confirmation atomic** — Delivery · After M1.08
  - **Passed locally** — [PostgreSQL tests](../backend/tests/test_persistence.py) exercise concurrency, commit rollback, idempotent replay, stale plans, permission changes and single-job scheduling. [Imported release checks](../scripts/check-rollouts.py) verify replay and [two independent tabs](../frontend/e2e/imports.spec.ts) exercise competing approvals.
  - Implement `POST /v1/plans/{id}/confirm`. Recheck authorization, baseline, generation, evidence freshness and expiry. Commit plan consumption, operation, first step, idempotency result and audit record together. Return 202 and an operation URL. Replaying the same request returns the same operation. Revocation returns 403. A competing or stale change returns 409. A failed commit leaves the plan usable and no job.

- [x] **M1.10 · Run durable jobs and dispatch events** — Backend · After M1.09
  - **Passed locally** — [Worker](../backend/developer_platform/worker.py) and [PostgreSQL tests](../backend/tests/test_persistence.py) exercise lease expiry, concurrent claims, another target, duplicate delivery and recovery after an external effect. Local event consumer materializes the activity timeline.
  - Start the private Python worker from the same backend image. Persist attempts, short leases, generation, provider correlation IDs, checkpoints, deadlines and next checks. Release database locks before external calls. Two workers cannot advance one step twice. A different environment continues independently. A transactional outbox redelivery produces one logical effect in the receiving context.

- [x] **M1.11 · Implement Initial and Blue-Green locally** — Runtime and Delivery · After M1.10
  - **Passed locally** — [Live rollout checks](../scripts/check-rollouts.py) observed a private rejection and HTTP 404 before Initial, a successful retry, digest reuse, blocked dependencies and a cold restoration. The seeded workspace exercises warm rollback.
  - The first deployment stays private until verified and reports no prior recovery target. For an update, keep 41 live when 42 fails preflight. Restore the dependency, retry the exact snapshot and verify the switch to 42. Restore 41 from its retained pool and again after recreating it. Check both image and settings markers each time. Block unsafe restoration when a required artifact or secret version is unavailable.

- [x] **M1.12 · Ship the review and activity flow** — Portal · After M1.11
  - **Passed locally** — [Two-tab test](../frontend/e2e/imports.spec.ts) verified one confirmation after a double click, a fresh review after a competing change and operation links across restart.
  - Show only eligible plans and explain blockers. Present exposure, checks, settings, recovery and an explicit confirmation. Poll the returned operation URL. A double click starts one deployment. A changed plan requires a fresh review. After closing and reopening the tab, the engineer can see progress and the verified result. Live mode exposes no demo check or reset controls.

### C. Build from source and stage automatically

- [x] **M1.13 · Import a local Git repository and build once** — Backend and Runtime · After M1.11
  - **Passed locally** — [PostgreSQL tests](../backend/tests/test_persistence.py) completed two builds out of order. [Import checks](../scripts/check-rollouts.py) exercised validation, Git merge, failed build validation, registry verification and reuse of the staging digest in production.
  - Implement `POST /v1/apps` using a trusted local Git fixture. Validate ownership, tracked branch, Dockerfile, port, health path and quota before building. Pin the SHA, record the build attempt and verify the published registry digest. A failed build leaves the live release intact. Two rapid commits completing out of order cannot return staging to the older revision.

- [x] **M1.14 · Complete self-service onboarding** — Portal · After M1.12, M1.13
  - **Passed locally** — [Browser drill](../frontend/e2e/imports.spec.ts) corrected an invalid path as a developer, verified staging, switched to a maintainer, promoted the exact digest and confirmed one build per merge.
  - A developer selects a team and repository, corrects inferred settings and sees build progress and a verified staging link. Invalid inputs identify the field to fix. A subsequent merge stages automatically under a narrow staging policy. A maintainer promotes that digest with production settings. The build ledger shows no rebuild for promotion.

### D. Cover pilot strategies and recovery

- [x] **M1.15 · Implement Canary and Canary-Safe** — Delivery and Runtime · After M1.11
  - **Passed locally** — [Clock-controlled policy tests](../backend/tests/test_policy.py) and [real traffic checks](../scripts/check-rollouts.py) covered approval replay, minimum samples, dwell, p95, errors, timeout, final verification and recovery.
  - Use a weighted proxy and count requests by revision. Test 0 → 5 → 100% with a controllable clock and real route observations. For ordinary production Canary, the proposed default is to pause for a maintainer decision before full exposure. Record that decision against the checkpoint and reject stale or repeated approvals. For automatic progression require Canary-Safe and the [approved policy](deployment-strategies.md#decide-whether-to-advance). Healthy samples advance only after the dwell time. Insufficient data holds, a breach or rollback deadline triggers recovery, and 100% still requires final verification.

- [x] **M1.16 · Implement Rolling Update** — Delivery and Runtime · After M1.11
  - **Passed locally** — [Capacity tests](../backend/tests/test_policy.py) reject one to three replicas. [Live checks](../scripts/check-rollouts.py) observed counts 0 through 4 without traffic weights and recovery on a failed replacement.
  - Replace healthy replicas in batches and report counts per revision. With a 100% minimum and 125% maximum, demonstrate progress on four tasks and reject a one-task plan with no spare slot. Fail a replacement probe and verify that progression stops and recovery restores the baseline. Never derive traffic percentages from task counts.

- [x] **M1.17 · Support settings-only releases** — Releases and Portal · After M1.12, M1.15, M1.16
  - **Passed locally** — [Live checks](../scripts/check-rollouts.py) verified settings-only Blue-Green, Canary, Rolling and Canary-Safe with identical image digests and restoration of the old marker. [Portal coverage](../frontend/e2e/imports.spec.ts) includes code and settings review, restart during a paused change and rollback.
  - Save a validated version through `POST /v1/environments/{id}/configs`. Show only non-secret differences and version references. Run Blue-Green, Canary and Rolling with an unchanged digest and a new settings marker. Verify rollback restores the old marker in each case. Warn that external writes and database migrations need separate recovery.

- [x] **M1.18 · Prove crash recovery and reconciliation** — Platform · After M1.14 and M1.17
  - **Passed locally** — The [database suite](../backend/tests/test_persistence.py) and [seeded crash drill](../frontend/e2e/local.spec.ts) cover the eight recovery cases. A worker exited between the 5% switch and checkpoint. Its replacement resumed at 5%. The read-only restore check flagged a newer route. [Imported settings changes](../frontend/e2e/imports.spec.ts) survived worker and API restarts and rolled back to the verified snapshot.
  - Automate all eight [state and recovery drills](testing.md#state-and-recovery-drills). Kill the worker just after a 5% shift, before its result is saved. The replacement observes the same rollout without issuing a second shift. Reject a stale worker write. Block ambiguous provider state. During a control-plane outage the stable URL keeps responding. Reconcile a restored database before allowing writes.

**Exit check** — From clean local volumes, repeat import → staging → production → failed update → retry → rollback through the portal. Attach the build digest, route observations, both settings markers, audit trail and recovery test report. Repeat the restart path with existing volumes. Run the [strategy matrix](#required-strategy-coverage) locally.

**Local exit evidence** — [Verification report](m1-verification.md) records the successful clean run, the restart on existing volumes, image digests, route checks and audit event IDs. The M0.03 first-use observation is still required for formal sign-off.

## M3 Deliver to AWS

Use one region and a disposable sandbox. The [AWS validation plan](testing.md#aws-check-before-the-pilot) defines required provider evidence. Keep the deployment, identity and recovery tests independent of any future add-ons.

### A. Establish provider capabilities and isolation

- [ ] **M3.01 · Prepare a bounded sandbox** — Platform · After M1
  - **Local rehearsal passed** — [CloudFormation template](../infra/aws/template.py) and [sandbox checks](../infra/aws/sandbox.py) created five tagged resources with zero running tasks and one-day log retention. IAM simulation allowed only the worker to update the intended service with a matching task family. The before and after inventories matched.
  - **AWS verification pending** — The [local record](../infra/aws/local.json) contains fixtures. Record real sandbox inputs, verify the roles with real task identities and retain cloud teardown evidence before closing M3.01 or running the cloud part of M3.02.
  - Record the account, region, identity provider, permitted GitHub installation, owner, budget and teardown deadline. Apply a minimal infrastructure template with tags, bounded resource counts and log retention. Verify that the portal and API cannot change runtime resources and that only the worker can apply authorized deployments. Demonstrate teardown on a disposable stack and inventory leftovers before provisioning the larger environment.

- [ ] **M3.02 · Validate ECS strategy prerequisites** — Runtime · After M3.01 in the same environment
  - **Local rehearsal passed** — `make test-aws-strategies` passed six [policy tests](../backend/tests/test_ecs.py) and the [emulator probe](../infra/aws/test_strategies.py). `make test-aws` passed all three suites. The [strategy matrix and topology review](aws-emulator.md#m302-strategy-prerequisites) link to the [recorded deployment and hook IDs](m302-emulator.json).
  - **Observed limits** — At zero tasks, a one-minute Blue-Green timeout and an explicit Canary rejection restored the original task definition. Continuing Canary produced no second observed pause at 5%. The ordinary rule stayed on blue. At four desired tasks per service the emulator returned zero running tasks and no registered targets. All eight release requests against these services were blocked with reasons.
  - **AWS verification deferred** — After M3.01, verify actual task capacity, ingress isolation, role permissions, distinct pauses, timeout and rollback with real workloads. Keep the affected pilot paths open through M3.08 and M3.09.
  - On a disposable service, record SDK version, controller, task count, target groups, private test route, pause and timeout behavior, deployment IDs, hook IDs and rollback observations. Record which [pilot paths](#required-strategy-coverage) the tested configuration can support. Leave end-to-end proof to M3.08 and M3.09. Document any prerequisite topology change separately. Block an unsupported plan with a reason. A missing pilot capability keeps the corresponding exit check open.

- [x] **M3.03 · Add repeatable provider contract tests** — Runtime · After M1
  - **Passed locally** — `make test-aws-contracts` passed nine [contract tests](../infra/aws/test_contracts.py) and the disconnected-client check on AWS Emulator 1.0.1289 with Boto3 and Botocore 1.45.2. The [versioned operation table](aws-emulator.md#m303-operation-coverage) separates emulated results, injected failures and checks reserved for the sandbox. The client attempted loopback once after shutdown and never reached AWS.
  - Test success, denial, timeout and missing-resource responses with fixtures. Probe supported SDK calls using the [emulator isolation rules](testing.md#keep-local-testing-local) and record a versioned coverage table. Unsupported calls get a stub or sandbox test. A disconnected emulator must never redirect calls to AWS. Floci is optional if it closes a demonstrated ECS coverage gap.

- [ ] **M3.04 · Provision the pilot infrastructure** — Platform · After M3.02
  - **Local rehearsal** — [Emulator checks](../infra/aws/test_pilot.py) applied the definitions twice and preserved the database row, secret version and three service deployments. [PostgreSQL migration checks](../infra/aws/test_migrations.py) and the [portal smoke test](../infra/aws/check-portal.mjs) run separately. See the [observations and limits](aws-emulator.md#m304-pilot-infrastructure).
  - **AWS verification deferred** — The emulator reported zero running tasks and zero registered targets. Verify actual private connectivity, images, TLS, task roles, migrations, healthy services, reapply and cleanup in an approved sandbox before closing this task.
  - Provision private networking, DNS, ingress, ECS on Fargate, ALB, RDS PostgreSQL, ECR, CodeBuild, Secrets Manager, CloudWatch and role bindings from versioned infrastructure definitions. Applying twice leaves the existing service and data intact. Deploy the portal, API and private worker, run migrations and demonstrate that only the worker can change runtime resources. Verify no demo endpoints, synthetic identities or local registry images are accepted.

- [ ] **M3.05 · Integrate company OIDC and environment permissions** — Access and Portal · After M3.04
  - Sign in with users from both teams and verify the M1.03 matrix on app, operation, evidence and confirmation routes. Test expired sessions, revoked rights between preview and execution, forged browser submissions and account separation. A staging identity cannot retrieve production secrets. Application roles cannot assume the deployment role. A direct URL cannot bypass a denial.

### B. Deliver the verified artifact

- [ ] **M3.06 · Connect repository import and synchronization** — Catalog · After M3.05
  - Import only repositories accessible to the GitHub App and user. Verify signed deliveries, persist delivery IDs before acknowledgement and reconcile the tracked branch head. Reject an invalid signature. Replay, delay and omit events in tests. Emit one staging request for the latest eligible head. A late event cannot supersede it.

- [ ] **M3.07 · Build with CodeBuild and publish to ECR** — Releases · After M3.06
  - Check required CI results and pin the commit and build recipe. Match the build ID, SHA, repository and digest to an authorized successful build. Reject a mismatched digest, wrong account or failed check. Retain current and previous verified artifacts and versioned secret references. A superseded build cannot replace a newer eligible revision.

- [ ] **M3.08 · Implement Initial and Blue-Green on ECS** — Runtime and Delivery · After M3.03, M3.07
  - Stage a merge automatically, confirm production and demonstrate the same digest with production settings. Initial stays restricted until verified. Fail the private candidate probe on an update and verify the ordinary listener still serves 41. Complete a healthy switch and exercise rollback both during and after the verification window. Correlate task revision, target health, observed route, stable response and audit record.

- [ ] **M3.09 · Verify progressive delivery and settings changes** — Runtime and Delivery · After M3.08
  - Run Canary, Canary-Safe, Rolling and all three settings-only paths on eligible AWS resources. For weighted shifts, record per-revision requests, errors and p95 latency over aligned windows. Replay a hook notification, withhold samples and inject a breach. Verify one decision per step, timeout behavior and recovery. For Rolling, show actual healthy counts and failed-batch recovery. ECS owns traffic changes.

- [ ] **M3.10 · Operate and recover the platform** — Platform · After M3.08
  - Correlate API requests, jobs, builds and runtime events by operation ID. Trigger alerts for stalled work, stale observations, failed recovery and unexpected infrastructure costs. Exercise lost provider responses, an expired worker lease and a read-only database restore. Verify route reconciliation before enabling changes. Write runbooks for stuck rollout, identity failure, recovery and cleanup.

- [ ] **M3.11 · Rehearse the complete sandbox pilot** — Platform and Product · After M3.09 and M3.10
  - Use OIDC to find an owned or shared app, import a repository and verify staging. Promote the pinned digest, inspect a failed candidate from its operation link, compare changes, retry and restore the prior release. Run the applicable [AWS drills](testing.md#aws-check-before-the-pilot), record links to provider observations and resolve every pilot-blocking failure. Destroy the test stack and verify tasks, routing, network resources, images and retained data against the cleanup manifest. Report actual spend.

**Exit check** — Recreate the sandbox from the documented definitions and demonstrate one imported repository through merge, staging, reviewed promotion and verified restoration. Confirm restricted access with another team. Retain the sanitized evidence bundle outside the disposable stack. Repeat cleanup. A passing emulator suite alone leaves this milestone open.

### Required strategy coverage

For each applicable row, record the environment, build digest, settings version, planned steps, observed exposure or task counts, final status and recovery evidence. Use the [strategy catalog](deployment-strategies.md#validation-before-confirmation) for prerequisites. Example thresholds in that document are test inputs. Review traffic volume and recovery policy per pilot service.

| Path | Local proof | AWS proof | Required outcome |
| --- | --- | --- | --- |
| Initial | M1.11 | M3.08 | Empty target only. Failed readiness keeps the first release private. |
| Blue-Green | M1.11 | M3.08 | Private rejection leaves the old route healthy. Successful switch and both warm and cold recovery are verified. |
| Canary | M1.15 | M3.09 | Observe partial exposure before the next decision. Missing evidence cannot advance a release. |
| Canary-Safe | M1.15 | M3.09 | Compare healthy, insufficient and failing samples. Require this preset for automatic progressive production promotion. |
| Rolling Update | M1.16 | M3.09 | Enforce viable batches, readiness and recovery by revision. |
| Settings only | M1.17 | M3.09 | Repeat Blue-Green, Canary and Rolling without changing the digest. Recover the original settings. |
| Linear, Safe Deployment, All-In, Migration | M1.08 | M3.02 | Keep these out of executable pilot choices. Reject unsupported direct requests. Real execution is deferred. |

## M4 Run the pilot

- [ ] **M4.01 · Prepare two teams** — Product and Platform · After M3
  - Replace the M0.02 fixtures with confirmed pilot teams, contacts and release procedures. Collect real baseline measurements before adoption. Provision the pilot installation separately from the disposable sandbox. Enroll both teams, confirm least-privilege access, select supported stateless services and document onboarding, strategy eligibility, support contacts and a fallback release procedure. Record service-specific thresholds and recovery policies. Rehearse pausing new changes without interrupting live traffic.

- [ ] **M4.02 · Measure first-use outcomes** — Product · After M4.01
  - Recruit five first-time participants across both teams who did not rehearse M0.03. Record unassisted diagnosis and onboarding separately. The proposed targets are at least four of five correct diagnoses within 60 seconds and at least four of five verified staging URLs within ten minutes, including builds and retries. Record every intervention and compare with the M0 baseline.

- [ ] **M4.03 · Measure reliability and cost** — Platform and team maintainers · After M4.01
  - Run agreed drills on low-risk pilot services. Time warm recovery from initiation to verified prior traffic against the two-minute target. Measure cold recovery separately. Every run must restore both image and settings with correct history. Capture idle infrastructure cost, build minutes and operator time per app. Compare with the baseline and budget.

- [ ] **M4.04 · Decide whether to expand** — Product and team maintainers · After M4.02, M4.03
  - Publish the [pilot scorecard](mvp.md#pilot-decision), unresolved issues and a decision to expand, iterate or stop. Assign an owner and retest condition to every miss. Block expansion for authorization failures, incorrect live status, unconfirmed changes or unverified recovery. If a usability, speed or cost target is missed, record the remediation or explicit decision to revise that target before expanding.

**Exit check** — Both teams can review the evidence and the next decision. Completing the evaluation is distinct from approving expansion. If the pilot stops, use the fallback procedure and verify ownership of running services before removing platform resources.

## Scope after the pilot

Keep [deferred product work](mvp.md#what-waits) and [deferred infrastructure choices](state-management.md#persistence-decisions-and-trade-offs) outside the MVP backlog. Revisit Linear and Safe Deployment first if teams need finer traffic increments. Restrict any future All-In implementation to disposable environments. Plan Migration as a separate operator workflow with a reversible destination and data compatibility checks.
