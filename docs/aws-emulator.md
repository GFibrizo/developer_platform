# M3 local AWS verification

[Implementation plan](implementation-plan.md#m3-deliver-to-aws) · [Test strategy](testing.md#keep-local-testing-local) · [Existing local portal](local-development.md)

## Run the local checks

From the repository root, run `make test-aws` with Docker and Make. The first build downloads the Linux base image, Boto3 and the official AWS Emulator package. The three suites run in fresh containers, with up to two active at once. Allow up to 4 GiB of memory or run them individually. The tests leave the existing Compose workspace and its volumes alone.

| Command | What it checks |
| --- | --- |
| `make test-aws-sandbox` | Apply the minimal stack, check settings and role decisions, delete the stack and compare inventories. |
| `make test-aws-contracts` | Run the SDK fixtures and emulator probes. Stop the emulator while keeping a signed client alive and verify connection failure. |
| `make test-aws-strategies` | Check the ECS eligibility policy and collect service, listener, hook and rollback observations. Allow at least one minute for the timeout. |
| `make aws-sandbox-template` | Print the generated local CloudFormation JSON for inspection with Python 3.11 or later. No network calls. |
| `make test` | Run the existing Python and PostgreSQL regression suite separately. |

These tests have no host AWS credential mounts, Docker socket, host ports or external network. The [launcher](../infra/aws/emulator.py) checks that only loopback is up, clears AWS and proxy settings, disables metadata and telemetry, and uses the credentials and CA generated for this run. Boto3 receives an explicit `https://127.0.0.1:9297` endpoint, region and TLS bundle. The test has one attempt per call. The [Make targets](../Makefile) run non-root with a read-only filesystem, scratch space in memory and a ten-minute process deadline. A failed test exits nonzero. Repeating the command starts clean.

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
