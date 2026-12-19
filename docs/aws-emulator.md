# M3 local AWS verification

[Implementation plan](implementation-plan.md#m3-deliver-to-aws) · [Test strategy](testing.md#keep-local-testing-local) · [Existing local portal](local-development.md)

## Run the local checks

From the repository root, run `make test-aws` with Docker Compose, Make, OpenSSL and a locally cached `postgres:17-alpine` image. The first build downloads the Linux base image, Boto3 and the official AWS Emulator package. The four suites run in fresh containers, with up to two active at once. Allow up to 4 GiB of memory or run them individually. The tests leave the existing Compose workspace and its volumes alone.

| Command | What it checks |
| --- | --- |
| `make test-aws-sandbox` | Apply the minimal stack, check settings and role decisions, delete the stack and compare inventories. |
| `make test-aws-contracts` | Run the SDK fixtures and emulator probes. Stop the emulator while keeping a signed client alive and verify connection failure. |
| `make test-aws-strategies` | Check the ECS eligibility policy and collect service, listener, hook and rollback observations. Allow at least one minute for the timeout. |
| `make test-aws-pilot` | Apply the pilot twice in one emulator, then run the real Alembic migrations twice in a separate disposable PostgreSQL project. |
| `make test-pilot-portal` | Build Next.js in pilot mode and test the HTTP boundary inside a container with only loopback. Run separately from `make test-aws`. |
| `make aws-pilot-template` | Print the foundational pilot template. The workload template uses physical IDs and a generated secret version from the first stack. |
| `make aws-sandbox-template` | Print the generated local CloudFormation JSON for inspection with Python 3.11 or later. No network calls. |
| `make test` | Run the existing Python and PostgreSQL regression suite separately. |

The emulator containers have no host AWS credential mounts, Docker socket, host ports or external network. The [launcher](../infra/aws/emulator.py) checks that only loopback is up, clears AWS and proxy settings, disables metadata and telemetry, and uses the credentials and CA generated for this run. Boto3 receives an explicit `https://127.0.0.1:9297` endpoint, region and TLS bundle. The test has one attempt per call. The [Make targets](../Makefile) run non-root with a read-only filesystem, scratch space in memory and a ten-minute process deadline. A failed test exits nonzero. Repeating the command starts clean.

The [image](../infra/aws/Dockerfile) pins the base digest and checks the Debian package SHA-256 for arm64 and amd64. Use the [AWS versioned package instructions](https://docs.aws.amazon.com/emulator/latest/userguide/versioning.html) for upgrades. Review the two checksums, package version, SDK pins, expected outcomes and this table together. The isolated SDK environment follows the [AWS Emulator setup](https://docs.aws.amazon.com/emulator/latest/userguide/getting-started-docker.html). The portal still uses its existing local runtime for real HTTP deployments.

## M3.01 sandbox record

The [fixture](../infra/aws/local.json) is deliberately synthetic. The [template](../infra/aws/template.py) creates just one empty ECS cluster, one log group and three task roles. No task, service, load balancer, external login, repository installation or build is provisioned by this stack.

| Input | Local rehearsal | Required before real AWS verification |
| --- | --- | --- |
| Account and region | `000000000000` in `us-east-1` | Confirm the disposable account and one allowed region. |
| Identity and source | `https://identity.example.invalid` and `fixture-fulfillment` | Supply the company issuer and permitted GitHub installation and repositories. |
| Owner and budget | `platform-fixtures` and USD 0 in AWS spend | Name the responsible team, approved budget, alert destination and resource limits. |
| Lifetime | Ten minutes from start, UTC expiry printed at runtime. Log retention is one day. | Record the hard teardown time, cleanup owner, retention and independent cleanup procedure. |

The [rehearsal](../infra/aws/sandbox.py) checked all five resources for project, owner and expiry tags. It checked zero tasks and services, one-day retention and the following twelve IAM decisions. The update is scoped to the `orders-api` service in the sandbox cluster and the `platform-m3-sandbox-orders` task family. The worker does not get a general ECS grant. An authorized plan and deployment checkpoint remain application responsibilities. These are task roles, separate from the stack provisioner and any future task execution role.

| Simulated principal | Matching update | Different service | Different task family | Delete service |
| --- | --- | --- | --- | --- |
| Portal | Denied | Denied | Denied | Denied |
| API | Denied | Denied | Denied | Denied |
| Worker | Allowed | Denied | Denied | Denied |

The local run reported `CREATE_COMPLETE` and no extra roles, clusters or log groups after deletion. The full inventories equaled their starting sets, including any preexisting emulator roles. Teardown runs in a `finally` block. The expiry tag documents the deadline. The container timeout bounds the local run.

**Real AWS gate remains open.** Review the generated template for the approved account before any cloud use. The checked-in launcher accepts only the emulator account. Verify actual role boundaries with separate task identities and collect allow and deny request IDs, stack events, the inventory difference, actual spend and teardown time. A tag alone cannot enforce cleanup. The local simulation cannot establish effective live permissions. See [AWS IAM policy simulator limits](https://docs.aws.amazon.com/IAM/latest/UserGuide/access_policies_testing-policies.html) and [ECS task role guidance](https://docs.aws.amazon.com/AmazonECS/latest/developerguide/task-iam-roles.html).

## M3.02 strategy prerequisites

**Local result on 2026-12-16** — AWS Emulator 1.0.1289 with Boto3 and Botocore 1.45.2 in an isolated Linux container. The [recorded run](m302-emulator.json) includes the service and deployment ARNs, revision and hook IDs, deadlines, listener rules, target groups and rejection reasons. Regenerate a separate JSON report with `make -s test-aws-strategies > /tmp/m302.json`. Check the command exit status before using the report. IDs and timestamps can change.

The [probe](../infra/aws/test_strategies.py) creates three Fargate service definitions with controller `ECS` and two task revisions. First it requests **zero tasks** to exercise deployment transitions without a workload. Each revision uses the same synthetic image digest with a different settings marker. It then requests **four tasks per service** and inspects the service and target groups. Each returned zero running tasks and zero registered targets. No HTTP request reached a deployed application. The emulator process and its in-memory resources disappear with the container.

| Pilot path | Observations in the emulator | What still blocks a pilot |
| --- | --- | --- |
| Initial | Started from absent services with restricted ingress. A subsequent Initial request against an existing service was rejected. | Verify a real first task privately and keep failed candidates inaccessible. |
| Blue-Green | A `PRE_PRODUCTION_TRAFFIC_SHIFT` hook waited for action. The ordinary rule pointed to blue and the test rule to green. After one minute the hook reported `TIMED_OUT`, deployment `ROLLBACK_SUCCESSFUL` and the original revision and task definition returned. | Verify healthy targets, private connectivity and a real switch with recovery. |
| Canary | One explicit `ROLLBACK` at the pause restored the original revision. On a different deployment, `CONTINUE` produced `SUCCESSFUL` and requested 100% with only one hook ID. The ordinary rule still pointed entirely to blue. | No observed 5% pause, dwell or routed requests. Require two distinct pause IDs on one deployment and independent route evidence. |
| Canary-Safe | Shares Canary's configuration. The policy rejected absent metrics. | Also require fresh aligned per-revision request counts, errors and p95. |
| Rolling Update | ECS preserved the 100% minimum and 125% maximum. Four replicas allow one extra task. A one-replica fixture failed the capacity check. | Observe real batch health and recovery by revision. |
| Settings only | All three update strategies used `prod-13` → `prod-14` with a pinned image. The two rollback checks restored the original task definition. | Verify the running marker and restoration through the endpoint for each strategy. |
| Linear, Safe Deployment, All-In, Migration | Direct requests failed the pilot allowlist in the policy tests. | Outside the pilot. |

The [Delivery policy](../backend/developer_platform/delivery/ecs.py) returns peak task capacity or raises a conflict with a reason. The [six fixture tests](../backend/tests/test_ecs.py) supply known healthy and invalid cases, including missing or duplicated pauses and mismatched deployments. The probe uses observed data and a fixture capacity limit of eight tasks. It never treats a zero-task deployment as a healthy baseline. The existing portal continues to deploy through its local driver.

### Separate topology review

The [network fixture](../infra/aws/strategy_fixture.py) uses two subnets, an internal application load balancer, default 404 responses and a source security group limited to probes on ports 80 and 8081. Rolling has one IP target group. Each paired service has two IP target groups, separate ordinary and test listener rules, and a routing role. The emulator lacked the managed routing policy, so the fixture grants describe access and scopes rule changes to this load balancer. These checks verify configuration only.

For a topology change, review the [ECS migration prerequisites](https://docs.aws.amazon.com/AmazonECS/latest/developerguide/migrate-deployment-strategies.html) separately. Provision the target groups, private route and role, verify listener associations and access, then reassess capacity and the controller before reviewing an app release. The planner never rewrites the topology. The one-minute [pause timeout](https://docs.aws.amazon.com/AmazonECS/latest/developerguide/pause-lifecycle-hooks.html) is a test setting. The configured ten-minute Canary dwell and bake windows remain unverified.

**Cloud validation deferred** — After M3.01, repeat these observations in the approved sandbox with real tasks and independent routing checks. The [M3.08 and M3.09 drills](implementation-plan.md#required-strategy-coverage) still require end-to-end proof.

## M3.03 operation coverage

Verified on 2026-12-16, macOS arm64 host and Linux arm64 containers. AWS Emulator **1.0.1289** (Debian `1.0.1289-1`), Boto3 **1.45.2** and Botocore **1.45.2**. The [contract suite](../infra/aws/test_contracts.py) uses the same [read-only ECS adapter](../backend/developer_platform/runtime/aws.py) for fixture and emulator observations. The adapter is an optional runtime dependency. The application does not select an AWS endpoint when serving the local workspace.

| Service | SDK operations | Observed locally |
| --- | --- | --- |
| STS | `GetCallerIdentity` | Emulator account returned despite conflicting ambient test settings. One loopback request after shutdown failed with no fallback. |
| CloudFormation | `ListStacks`, `CreateStack`, `DescribeStacks`, `ListStackResources`, `DeleteStack` | Empty initial stack inventory, five complete resources, deletion confirmed. |
| IAM | `ListRoles`, `GetRole`, `ListRoleTags`, `SimulatePrincipalPolicy` | Tags, role ARNs and the decision matrix above. |
| Logs | `DescribeLogGroups`, `ListTagsForResource` | Expected retention, tags and cleanup. |
| EC2 | `CreateVpc`, `CreateSubnet` | Synthetic subnet used for ECS request validation. |
| ECS | `CreateCluster`, `ListClusters`, `DescribeClusters` | Cluster identity, active state, tags and empty task counts. |
| ECS | `RegisterTaskDefinition`, `DescribeTaskDefinition` | The Fargate request preserved the supplied synthetic image digest and revision. |
| ECS | `CreateService`, `DescribeServices`, `UpdateService`, `ListServiceDeployments` | Zero desired and running tasks. Verified service identity, task definition and deployment association. Missing service returned an HTTP 200 envelope with a `MISSING` failure. |
| ECR | `CreateRepository`, `DescribeImages` | Missing repository error and empty image list after creation. |
| Secrets Manager | `CreateSecret`, `DescribeSecret` | Missing reference and current version metadata for a dummy secret. No value retrieval. |
| ELBv2 | `DescribeTargetHealth` | Missing target group returned `TargetGroupNotFound`. Positive routing remains a sandbox test. |
| CodeBuild | `BatchGetBuilds` | Absent build ID appeared in `buildsNotFound`. |
| CloudWatch | `GetMetricStatistics` | No samples returned an empty set of data points. |
| Botocore fixtures | `DescribeServices` | Valid response, wrong service, malformed response, denial, missing cluster or service, server failure, read timeout and unsupported HTTP 501. |

No observed emulator call in this matrix returned 501. The unsupported case is an injected fixture. If an operation stops working, keep the red test visible until a fixture or explicit sandbox check covers the gap. The contract container discards its separate in-memory state on exit. It cannot prove task startup, image pulls, live traffic percentages, actual hook behavior, deployment rollback or real IAM enforcement. The [M3.02 report](#m302-strategy-prerequisites) separates control-plane observations from the remaining live drills.

## M3.04 pilot infrastructure

**Local evidence** — On the M3.04 working tree based on `f009853`, AWS Emulator 1.0.1289 and Boto3/Botocore 1.45.2 accepted the two [stack definitions](../infra/aws/pilot_template.py). The [rehearsal](../infra/aws/pilot.py) extends M3.01 in a fresh container with the zero-budget account and a ten-minute deadline. A second apply 30 seconds later on the test clock checked the stored templates and reused both stacks. The test also rejects an expired rehearsal. A template change requires a fresh rehearsal. There is no automatic replacement path.

| Area | Observed in the emulator |
| --- | --- |
| Reapply | All 46 CloudFormation resource IDs, three ECS deployment lists, the RDS instance ID and endpoint, a committed SQL row and the application secret version survived. |
| Network | Two private subnets in different availability zones, no default internet route, five interface endpoints and an S3 gateway endpoint. Security group checks restrict HTTP to the client group, the portal and API to the internal ALB, and PostgreSQL to the API and worker. The worker has no inbound rule or listener. |
| Ingress | A private Route 53 zone contains an ALB alias and an emulator-only database record. The host `platform.pilot.internal` serves the portal root and Next.js assets. The API rule rewrites `/api/v1/*` to `/v1/*`. Other paths default to 404. Only rule configuration was observed. |
| Tasks and roles | One desired Fargate task per service, all without public IPs. The API and worker share a backend digest. The portal has a separate image and no database settings. IAM simulation allowed only the worker to update the scoped orders service with the matching task family. Only the backend execution role could retrieve the pinned application secret. No task, execution or build role could read the owner secret. |
| Delivery | Three immutable ECR repositories, a private unprivileged CodeBuild project with one concurrent build and a five-minute timeout, one-day logs and an API target health alarm. The project has no source and intentionally fails if started. No build ran. Tests rejected local image references, tags, incorrect accounts and incorrect repositories. |

**Provider limits and local checks**

- The emulator lacks CloudFormation handlers for the RDS subnet group and DNS records and rejected listener transforms in the template. The rehearsal uses the isolated RDS, Route 53 and ELBv2 clients for those operations and checks the saved configuration.
- The emulated PostgreSQL wire endpoint supports simple SQL over TLS on a generated loopback port. It rejected SQLAlchemy's isolation-level query and PostgreSQL schema creation. The [migration check](../infra/aws/test_migrations.py) uses [PostgreSQL 17](../infra/aws/pilot-postgres.yaml) on a separate internal Docker network. It runs Alembic against an empty database and again with an existing target, then exercises the API and worker with a restricted login. It creates no fixture users. The emulator and database containers discard their state on exit. This does not test cloud deletion.
- Until M3.05, the [pilot API](../backend/developer_platform/pilot.py) exposes only database readiness and refuses local actor headers. The worker projects committed outbox events without starting the fixture deployment loop. The portal explains that access is closed. Build it with `--build-arg PLATFORM_MODE=pilot` to omit the local proxy. The [portal test](../infra/aws/check-portal.mjs) verifies the app and demo URLs return 404.
- **Live checks remain open.** The image digests are fixtures. ECS reported zero running tasks and the ALB reported no targets. The HTTP listener, loopback database address and generated credentials belong only to this rehearsal. Real private DNS, TLS, image pulls, migration execution on RDS, task startup and role enforcement, network reachability, traffic, alarms and teardown need separate sandbox evidence. Do not use these fixtures to provision AWS.
