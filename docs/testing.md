# Local development and AWS validation

[Overview](../README.md) · [Architecture](architecture.md) · [MVP](mvp.md)

## Check the current implementation

Use the [local testing guide](local-development.md#repeatable-test-commands). From the repository root, run the database suite, install browser dependencies once, then run both browser suites.

```sh
make test
make bootstrap
make test-demo
make test-live
make test-aws
make test-pilot-portal
```

After changing a FastAPI contract, regenerate the portal types from the repository root and review the changes.

```sh
(cd backend && .venv/bin/python -c 'from developer_platform.api import app; import json; print(json.dumps(app.openapi()))') | frontend/node_modules/.bin/openapi-typescript -o frontend/src/lib/schema.ts
(cd backend && PLATFORM_MODE=local DATABASE_URL=postgresql+psycopg://localhost/workspace .venv/bin/python -c 'from developer_platform.local_api import app; import json; print(json.dumps(app.openapi()))') | frontend/node_modules/.bin/openapi-typescript -o frontend/src/lib/local-schema.ts
```

## Runtime recommendation

Run the app locally with real containers. Use **AWS Emulator** first for supported AWS API calls. Add **Floci** only when an ECS integration test needs container execution through an AWS-shaped API. Both are optional. Keep the common development loop independent of an AWS account and an emulator's coverage.

| Test target | What runs | What it proves | Where it stops |
| --- | --- | --- | --- |
| Portal prototype | [One offline page](portal.html), deterministic examples | Navigation, terminology, evidence and review interactions | No backend, deployments or durable data |
| Local simulation | Next.js and a single FastAPI process | HTTP contract, module boundaries, rollout decisions, stale revisions and retry or rollback interactions | Manual signals, simulated recovery, no timing or metrics evaluation, one fixed identity |
| Local workspace | Compose starts Next.js, the Python API, worker, Postgres, proxy, local registry, Git runner and two prebuilt fixture revisions. | Git import, digest reuse, HTTP routing, strategy checks, recovery and restarts | Trusted fixtures only. No cloud networking, IAM or scaling guarantees |
| AWS Emulator | [Three isolated suites](aws-emulator.md) with emulator-issued credentials and TLS | CloudFormation lifecycle, IAM policy simulation, SDK contracts and [ECS strategy checks](aws-emulator.md#m302-strategy-prerequisites) | In-memory state, varying fidelity, no proof of effective AWS permissions or task execution |
| Floci, optional | Isolated ECS tests with real Docker tasks or lightweight mocks | Judge whether our task definitions, task discovery and status parsing work against the implemented ECS subset | No assumption of native AWS blue/green, Fargate isolation, pause hooks or ALB behavior |
| AWS sandbox | An isolated account, a disposable app on real Fargate, ECR, ALB, IAM, Secrets Manager, CloudWatch | Actual permissions, network routes, health checks, task startup and service deployment semantics | Metered, slower and scoped to the tested region and configuration |

AWS describes [the emulator and its limits](https://docs.aws.amazon.com/emulator/latest/userguide/what-is-service.html), including the lack of an additional service fee or required AWS account. [AWS's launch notes](https://aws.amazon.com/about-aws/whats-new/2026/11/aws-emulator-now-available/) describe the 501 response for unsupported operations. [Floci](https://github.com/floci-io/floci) is MIT-licensed and its [ECS documentation](https://floci.io/floci/services/ecs/) describes both Docker task execution and mock mode. That makes it the free LocalStack alternative worth evaluating for this specific workload.

## Local workflow and remaining coverage

The [offline simulator](portal.html) has separate presentation and policy examples. The following describes the full target. The current [implementation plan](implementation-plan.md#m1-deploy-locally) identifies the remaining gaps.

1. Run `make up` and follow the [local walkthrough](local-development.md#import-and-promote-a-service). The [browser suite](../frontend/e2e/imports.spec.ts) uses a developer and a maintainer on the same team. [Catalog tests](../frontend/e2e/home.spec.ts) check read-only grants across teams.
2. The [rollout suite](../scripts/check-rollouts.py) builds a sample service, checks the private registry digest against the live URL, injects failures and exercises the five strategies and settings-only releases.
3. The seeded pools run in separate containers. Imported revisions run as separate processes behind the runner's private probes and public HTTP route. Verify cold restoration by evicting the old pool before rollback.
4. Seed a controlled failure. The candidate on staging is healthy but returns 503 with synthetic production settings. Confirm that the stable URL stays on release 41. Simulate recovery, recheck the candidate, then confirm a retry. Revert the successful release and verify both original markers.
5. Inject duplicate requests, a worker crash and a stale plan. Open an operation link, compare the commit and settings, inspect the check and confirm that the traffic split matches the event. Verify permission denials and use keyboard controls to review a retry. Reset only the isolated fixture data.

### State and recovery drills

The [database tests](../backend/tests/test_persistence.py) use a controllable runtime adapter. The [browser drill](../frontend/e2e/local.spec.ts) runs real HTTP services. Repeat provider-specific cases in the AWS sandbox.

| Injected condition | Evidence required |
| --- | --- |
| Roll back the confirmation transaction just before commit | The plan remains usable. No deployment, job, approval event or outbox message survives the failed transaction. |
| Lose the HTTP response after commit, then retry the same request | Return the original operation ID. Only one initial job and one approval record exist. A conflicting request using that key is rejected. |
| Two maintainers confirm different plans for the same generation | One operation starts. The other receives a stale or busy result. Another environment can still progress independently. |
| Restart the API and refresh the browser mid-rollout | A different API replica returns the same operation, approved target, baseline and checkpoint. Closing the browser has no effect on the worker. |
| Stop a worker after a 5% shift and before its result is saved | A replacement inspects routing after lease expiry and resumes the same checkpoint without a second shift. A late write by the original worker is rejected. |
| Return stale metrics, then an unidentifiable provider operation | Insufficient metrics hold promotion. An ambiguous operation blocks further changes. The portal distinguishes stale evidence from failure. |
| Deliver an outbox event twice after a dispatcher restart | The receiving context records one logical effect for that event ID. |
| Restore a database backup taken before the latest traffic switch | Existing traffic is independent of the platform. Reconcile saved intent with the live route before resuming writes. Do not replay an old switch automatically. |

### Keep local testing local

- Bind the developer portal and stable demo endpoints to loopback. Use synthetic secrets and an explicit local identity provider. Reject these identities and the local image registry in cloud mode.
- The local runner uses an internal registry and runs without Docker access. Never give the portal or sample workloads the host Docker socket. Use a disposable development VM or isolated engine when running Docker-backed emulators. Run trusted fixtures only.
- When testing the AWS SDK, require the configured emulator endpoint, its test credentials and the test CA where applicable. Disable ambient credential discovery and block outbound AWS access from that suite. Do not fall back to a real endpoint.
- Pin emulator builds. Maintain an operation-level matrix such as `RegisterTaskDefinition`, `DescribeServices`, `DescribeSecret` and `DescribeImages`. These are candidates to probe. Record supported success and failure cases for each pinned version. A 501 flags a coverage gap for a stub or sandbox test. Do not silently count it as a pass.
- Begin with one emulator per suite. Retain Floci only if it catches an integration problem the local runtime and AWS Emulator do not. Neither emulator needs to run on every developer laptop.

## AWS check before the pilot

Use the [implementation plan's strategy matrix](implementation-plan.md#required-strategy-coverage) to select the required cases for each release. The pilot verifies that deferred operations cannot execute. Run their positive execution drills when the corresponding feature is introduced.

Provision a tagged, short-lived stack from infrastructure as code. Use a separate sandbox account, one region, one service, bounded task counts and a pre-set teardown deadline. Limit build minutes, log retention and concurrent tests. Budget alerts alone do not stop spend. Verify that cleanup removes test resources, especially the load balancer, targets, tasks, networking and retained images. No free-tier assumption applies to this stack.

| Drill | Required evidence |
| --- | --- |
| First deployment and service update | Task definition, actual image digest, health, registered target and stable response agree. First deployment stays restricted until verified. |
| Candidate fails | The private test path fails. ECS keeps or restores the healthy revision. A request through the normal listener still reaches the previous release. |
| Successful update, rollback during and after the bake window | Observe the ECS deployment and ALB routing. Verify saved code and config both when the previous tasks still exist and when they must be recreated. Measure the two paths separately. |
| [Canary and Canary-Safe](deployment-strategies.md) | Observe each route weight and per-revision request count. Inject errors at partial exposure. Verify rollback. Simulate missing data and a duplicate hook delivery. The next step must wait for the correct evidence and hook ID. Repeat for Linear and Safe Deployment when introduced. |
| Rolling and configuration-only releases | Inspect readiness by revision. Reject impossible batch sizes. Test a settings change with the same image and verify its previous settings can be restored. |
| Initial and deferred operations | Deny Initial on an existing target and reject unsupported strategies. When All-In ships, verify downtime in a disposable test and deny production use. When Migration ships, require separate operator access and a verified reverse route for a stateless cluster move. |
| Wrong team, role or account | Real IAM denies the disallowed operation. App roles cannot assume worker or other teams' roles. A staging identity cannot read production secrets. |
| Network failure or stale worker | A lost response triggers inspection. A paused deployment times out safely. A stale confirmation cannot start a second change. |

The [M3 verification record](aws-emulator.md) reports the emulator runs. No cloud stack was created. Keep the live AWS drills open until the sandbox results are available.
