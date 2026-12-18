# MVP and pilot

[Overview](../README.md) · [Try the portal](portal.html) · [Architecture](architecture.md) · [Test strategy](testing.md)

## What should feel different

A developer opens **My apps**, finds a service they own or collaborate on, sees what is running and inspects a failed deployment. The portal presents the checks, release comparison and available actions together. A maintainer reviews a proposed change before confirming it. These workflows use the platform's own records and require no AI service.

**Available now** — The [local MVP](local-development.md#import-and-promote-a-service) runs with Docker Compose, trusted Git fixtures and synthetic users. The shared company pilot adds GitHub, company sign-in and AWS deployment. [AI assistance](deferred/ai.md) is deferred until after the MVP.

**First product test.** Show a maintainer a healthy production app and a failed candidate. Without coaching, can they distinguish the two, explain the failed check and prepare an appropriate next step within a minute? Test this locally before building the full cloud integration.

## Scope

- One company and several engineering teams. Start the pilot with two, including one outside the platform group. Company sign-in and team roles. No separate tenant onboarding.
- One stateless HTTP service per trusted GitHub repository. Root Dockerfile, configurable port, a side-effect-free health endpoint and existing CI checks. Infer these inputs where possible and show the defaults before running anything.
- Two environments per app, Staging and Production. The workspace is either a local Docker deployment or a shared AWS installation. Keep data and credentials separate. Local releases can never be promoted into AWS.
- One AWS region. Validate production behavior first in disposable accounts or isolated sandbox resources. Use private network access and the company's existing identity provider.
- [Deployment strategies](deployment-strategies.md) cover automatic Initial, Blue-Green, Canary and Rolling Update in the pilot. Support the three update methods for settings-only releases. Require the monitored Canary-Safe preset for automatic progressive production promotion. Follow with Linear, Safe Deployment, disposable All-In and operator-led Migration.

## The portal

Keep navigation to a team app list and an app detail page. Show the current workspace and team. Review changes in context and give each operation a durable link. Technical evidence is one click away. Keep cloud names and IDs out of the default navigation.

| Surface | Primary behavior | What makes it useful |
| --- | --- | --- |
| My apps | Filter by ownership or collaboration, search by team or repository, or import an app. | Each row shows ownership, live health and changes needing attention. A failed candidate and an outage have distinct labels. |
| Import | Select team and repository. Confirm inferred branch, port and health path. | Preview the result. Explain blockers before starting a build. Show the staging URL as soon as it is verified. |
| App | See staging and production, current version, pending change, freshness and timeline. | A recent failure is visible alongside the release still serving. |
| Review | Compare code, settings and secret references. Preview the rollout, checks, exposure and recovery point. | A changed baseline, strategy or exposure requires a fresh review. |
| Activity | Build status, checks, deployments, config changes, actor, timestamps and scoped log links. | An engineer can share the exact evidence with an authorized teammate. Missing or stale observations are marked explicitly. |

### Example interaction

1. In **My apps**, open **orders-api**. Production shows #41 serving 100% of traffic. The deployment of #42 was rejected.
2. In **Release summary**, inspect the recorded HTTP 503 and follow its link to the activity event. The private probe failed before traffic moved. The response alone does not establish a root cause.
3. Expand **Compare changes** to inspect the commits and settings. Once the underlying problem is fixed, use **Review retry**. With #41 already serving traffic, there is nothing to roll back.
4. If #42 was promoted and verified, use **Review rollback** to inspect the prior image and settings. A maintainer confirms the reviewed change. If the current route is unknown, refresh the evidence first.

## Delivery sequence

Use the [MVP implementation plan](implementation-plan.md) to track individual tasks, dependencies, suggested leads and acceptance criteria. This roadmap defines the product outcomes and pilot targets.

Milestone 1 introduces [durable state and resumable work](state-management.md). Use the [state and recovery drills](testing.md#state-and-recovery-drills) to verify what survives process restarts before enabling cloud deployment.

| Milestone | Deliverable | Exit test |
| --- | --- | --- |
| 0 · Test the experience | [Offline example](portal.html) with a failed probe, a release comparison and an explicit confirmation. | An engineer can explain what failed, open the evidence and distinguish retry from rollback. |
| 1 · Make it real locally | Compose workspace, seeded Git app, local registry, PostgreSQL, Python modular monolith with FastAPI and a private worker, Next.js portal using shadcn/ui and Tailwind CSS, proxy, health checks, timeline, role fixtures and explicit review. | Deploy A, reject an unhealthy B, retry after recovery, restore A and verify both image and config markers. Kill the worker during a switch and resume. |
| 3 · Deliver to AWS | OIDC, GitHub App, automatic staging, CodeBuild, ECR, Fargate, ALB, Secrets Manager, CloudWatch and repeatable infrastructure. | Import a repository, stage a merge and promote the same digest. Validate the private probe, production review, rollback and audit history in the AWS sandbox. |
| 4 · Run the pilot | Two teams, several low-risk apps, permission checks, onboarding and support notes. | Run the drills, measure the experience against today's workflow and record reasons for intervention. |

**Local evidence** — The [M1 verification report](m1-verification.md) records the release and recovery checks. The uncoached M0.03 study remains open. The original M2 IDs are reserved in the deferred backlog.

## Quality gates

| Drill | Expected result |
| --- | --- |
| Healthy live version, failed candidate | Display the current traffic split and the failed check separately. Link the historical probe to its event. |
| Stale evidence or missing logs | Show what is unknown and the last observation time. Never infer health from an old success. |
| Unauthorized app or operation link | Enforce team membership and explicit read grants. Deny unauthorized access and hide secret values. |
| Missing target or confirmation | No change starts. A double submission of the same confirmed plan starts one operation. |
| Commit race, replayed webhook or interrupted worker | The latest eligible intent wins. Inspect provider state before replay. No duplicate traffic change. |
| Changed baseline, revoked permission or missing prior secret | Reject stale or unsafe confirmation. Explain what must be refreshed or fixed. |
| Broken candidate, lost response, then recovery | Preserve or reconcile the verified route. Distinguish rejection before the switch from recovery after it. Test real IAM and ALB behavior on AWS. |
| Canary receives too few requests or error rates regress | Hold on insufficient data. Stop and verify recovery on a confirmed breach. Keep planned and observed percentages separate. |
| Config-only deployment and a rolling update | Keep the image digest fixed for a settings change. During incremental replacement report healthy task counts for each revision. |
| Rollback after code and settings both changed | Restore both. Preserve history and warn that external state and database changes are outside rollback. |
| Control plane down | Existing services keep responding. On recovery refresh live state and resume incomplete work. |

## Pilot decision

Measure the existing process first. These are proposed targets for small services, still to be validated.

- **Usability.** At least 4 of 5 first-time users correctly identify the failed step, live version and next action within 60 seconds.
- **Self-service.** At least 4 of 5 deploy a supported repo to a usable staging URL in 10 minutes, including build time and retries, without operator assistance.
- **Recovery.** Rehearse both warm rollback and rebuilding a previous revision from its retained image. Aim for 2 minutes to verified traffic on the warm path. Measure cold recovery separately. Require correct settings and audit evidence on every run.
- **Cost.** Track idle AWS spend, build minutes, and per-app operator time. Review these with the teams before expanding.

## What waits

Defer self-service databases and queues, temporary preview environments, additional workload shapes, Kubernetes, another cloud, custom CI, a separate CLI and autonomous remediation. Revisit the most frequent source of developer friction after the pilot.
