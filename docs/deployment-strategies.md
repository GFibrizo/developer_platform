# Deployment strategies

[Portal demo](portal.html) · [Architecture](architecture.md) · [Pilot](mvp.md) · [Tests](testing.md)

**Recommendation for the pilot.** Default to Blue-Green for services with little traffic. Offer Canary-Safe for busy production APIs that can support a meaningful comparison. Use Rolling Update where versions can coexist and capacity is limited. Let the platform select Initial for an empty environment. Show only compatible options on the release review.

The [Docker workspace](local-development.md#test-different-strategies) runs Initial, Blue-Green, Canary, Canary-Safe and Rolling against imported local services. It supports settings-only releases and rollback. The seeded orders-api incident keeps its focused Blue-Green and manual Canary choices. In the [separate Next.js simulator](../README.md#run-the-optional-in-memory-simulator), use **Strategies** to compare the options and **Review retry** to simulate one of the six production updates. Checks advance manually. A human supplies the result that a live runtime would derive from metrics and elapsed time. The separate [offline prototype](portal.html) includes **Explore rollouts** for all nine examples, including the three operations outside the production retry flow.

## What Mercado Libre has documented

Public articles describe overlapping sets of strategies. They do not establish a complete, current list of choices in every team's internal portal. The examples and defaults in the implementation column below are our decisions.

| Fury term | Published evidence | Our implementation |
| --- | --- | --- |
| Initial | [Mercado Libre's deployment overview](https://medium.com/mercadolibre-tech/30-000-deployments-per-day-heres-how-we-operate-without-losing-our-minds-0eddc0480fb9) describes bootstrapping a scope. | Automatically check the first private deployment, then open the environment. No rollback target. |
| Blue-Green | [The same overview](https://medium.com/mercadolibre-tech/30-000-deployments-per-day-heres-how-we-operate-without-losing-our-minds-0eddc0480fb9) describes preparing a replacement pool before switching requests. | Check a private candidate, switch 0 → 100%, retain the previous pool through verification. |
| Canary | [Mercado Libre's migration example](https://medium.com/mercadolibre-tech/upgrade-without-disruption-744fcebbc2b7) describes testing a release with a fraction of users. | Shift 5% of requests, observe for at least 10 minutes, then move the rest. Request weights do not guarantee fixed user cohorts. |
| Rolling Update | [Deployment overview](https://medium.com/mercadolibre-tech/30-000-deployments-per-day-heres-how-we-operate-without-losing-our-minds-0eddc0480fb9) describes progressive replacement of instances. | Show healthy task counts and readiness. Old and new versions may serve concurrently. |
| All-In | [Mercado Libre's Kubernetes article](https://medium.com/mercadolibre-tech/kubernetes-at-mercado-libre-ec331bea1866) and the deployment overview name it. The precise ordering and guarantees are unclear. | Disposable test environments only. Explicit stop, replace and restart with a visible outage warning. This is our interpretation. |
| Safe Deployment | [Kubernetes at Mercado Libre](https://medium.com/mercadolibre-tech/kubernetes-at-mercado-libre-ec331bea1866) describes a cautious Blue-Green variant with metric-driven rollback or recommendations. | Use parallel pools, 10% linear increments and comparative checks. The pace is our proposed preset. |
| Canary-Safe | [Deployment overview](https://medium.com/mercadolibre-tech/30-000-deployments-per-day-heres-how-we-operate-without-losing-our-minds-0eddc0480fb9) uses this name. It does not fully specify its relationship to Safe Deployment. | Apply the same comparative checks to the 5% Canary. Keep this as a preset, without inventing a separate provider strategy. |
| Migration | [Kubernetes at Mercado Libre](https://medium.com/mercadolibre-tech/kubernetes-at-mercado-libre-ec331bea1866) describes moving workloads across providers, regions or compute environments. | Separate platform-operator workflow. Keep the same release, change the destination, verify dependencies and move routing. Database migrations require a separate plan. |

**Configuration is also deployable.** [Mercado Libre's configuration team](https://medium.com/mercadolibre-tech/the-twelve-factor-app-in-practice-managing-app-configurations-in-fury-62d032a23078) describes Config Rolling Update, Config Blue Green and Config Canary. In this platform a config-only release pins the existing image and a new config snapshot. Reuse those three rollout choices, including rollback to the previous settings. The first implementation replaces tasks even for config-only changes. It does not patch running containers.

**Additional strategy.** Linear is a useful [native ECS option](https://docs.aws.amazon.com/AmazonECS/latest/developerguide/deployment-type-linear.html). The example moves 25% every five minutes until completion. I could not verify it as a separately named Fury option. Feature flags, traffic mirroring and A/B experiments also remain outside the confirmed list.

## One planner, several ways to deliver

A release records **what** runs. The plan describes **how** to get there. Store both the selected preset and its immutable resolved parameters on the plan and operation. Recompute the hash on any change. The portal shows the eligible plans and their checks. The API revalidates the review on confirmation and the worker enforces each checkpoint.

| Portal choice | Local driver | ECS on Fargate | Main trade-off |
| --- | --- | --- | --- |
| Blue-Green | Two pools and a single proxy switch | `BLUE_GREEN` | Fast traffic reversal while the previous pool exists. Temporary extra capacity. |
| Canary / Canary-Safe | Weighted proxy from 5/95 to 100/0 | `CANARY` with `canaryPercent` and `canaryBakeTimeInMinutes` | Small initial exposure, then a large jump. Needs sufficient requests. |
| Linear / Safe Deployment | Successive weighted proxy updates | `LINEAR` with `stepPercent` and `stepBakeTimeInMinutes` | Finer steps take longer and keep both pools allocated. |
| Rolling Update | Replace replicas in health-checked batches | `ROLLING` with `minimumHealthyPercent` and `maximumPercent` | Lower peak capacity with appropriate limits. Recovery may need another rollout. |
| Initial | Create, check and publish | Create a restricted service and verify before release | No prior healthy version to restore. |
| All-In | Stop the old pool before creating its replacement | Separate test-only orchestration. Stop scaling, drain to zero, deploy and restore desired count. | Outage and slower recovery. Never infer this exact order from rolling percentages. |
| Migration | Run the same image on two isolated networks | Separate source and destination services plus an independently managed front door | Ensure reversible routing and data compatibility. ECS service updates alone cannot move between clusters or regions. |

AWS documents the [four native strategies](https://docs.aws.amazon.com/AmazonECS/latest/developerguide/ecs_service-options.html), [deployment settings](https://docs.aws.amazon.com/AmazonECS/latest/APIReference/API_DeploymentConfiguration.html) and [canary behavior](https://docs.aws.amazon.com/AmazonECS/latest/APIReference/API_CanaryConfiguration.html). An arbitrary 1 → 5 → 25 → 100% progression is not one native ECS Canary. Reject unsupported sequences rather than approximating an approved plan.

### Validation before confirmation

1. Derive availability from the selected environment, first-release state, workload compatibility, permissions, current controller and configured routing. For a service without a baseline, select Initial automatically. Reserve All-In for disposable environments and Migration for operators.
2. Validate capacity, quotas, task readiness, observability, rollback snapshot and old/new protocol compatibility. For Rolling, verify the rounded healthy minimum and maximum leave room to start or stop a task. Four tasks with a 100% minimum and 125% maximum allow one extra task. One task with the same percentages cannot advance.
3. Pre-provision the required ALB rules, paired target groups and restricted test path for weighted or parallel traffic deployments. [Switching an existing ECS service between rolling and blue/green](https://docs.aws.amazon.com/AmazonECS/latest/developerguide/migrate-deployment-strategies.html) may require infrastructure changes. Surface a prerequisite plan. Never switch service topology implicitly in an app release.
4. Show the maximum initial exposure, dwell times, expected extra capacity, health criteria and recovery behavior. Preserve the reviewed settings with the actor, release ID, plan hash and expiry. An explicit new review is required if any of these change.

Example resolved plan for an application with sufficient traffic. All thresholds here are proposed test values. Tune them against each service's baseline and error budget before enabling automatic recovery.

```json
{
  "environment": "production",
  "release": "42",
  "baseline": "41",
  "preset": "canary-safe",
  "strategy": "CANARY",
  "canaryPercent": 5,
  "canaryBakeTimeInMinutes": 10,
  "bakeTimeInMinutes": 10,
  "analysis": {
    "policyVersion": "http-pilot-1",
    "minRequestsPerPool": 1000,
    "maxErrorIncreasePercentagePoints": 0.5,
    "maxP95Ratio": 1.25,
    "maxWaitMinutes": 20,
    "onTimeout": "ROLLBACK"
  }
}
```

### Decide whether to advance

- **Before exposure** check readiness, test route, verified task identity and baseline health. A failed candidate with no normal traffic is rejected. Record zero exposure only after confirming the route. Rolling updates use per-task readiness instead of a private second pool.
- **During exposure** store planned weight, observed route, request counts and per-revision metrics separately. Never label the candidate fully live at the first partial shift. For a monitored preset compare errors and p95 latency in aligned windows, using fresh data for both versions. A 5% share needs roughly 20,000 total requests to expect 1,000 candidate requests. Recommend Blue-Green with synthetic checks when that volume is unrealistic.
- **Pass** only after the minimum observation time and required evidence. At the first step there is no candidate production traffic yet, so use preflight checks. For subsequent shifts, evaluate the previous exposure window. [ECS pause hooks](https://docs.aws.amazon.com/AmazonECS/latest/developerguide/pause-lifecycle-hooks.html) at `PRE_PRODUCTION_TRAFFIC_SHIFT` run before each canary or linear step. Persist deployment ARN, hook ID, step, deadline and decision. Handle duplicate observations idempotently. ECS owns ALB weight changes.
- **Fail** on a confirmed hard health failure or policy breach. Stop advancing and trigger the approved recovery action. Track rollback until the previous version and stable endpoint are verified. For Rolling, report replacement progress. For Migration, reverse only if the source can safely resume writes.
- **Inconclusive** when data is stale, insufficient or missing. Hold, inspect and recheck until the approved deadline. Configure a rollback timeout for paused production shifts. Missing data never counts as success. A lost provider response requires inspection before any command is repeated.
- **After 100%** verify against absolute health limits, synthetic probes and the saved baseline window. The old pool may receive no requests. Keep the bake window distinct from the intermediate waits. If the prior pool has already been removed, redeploy its exact snapshot.

### Delivery boundaries

1. **Pilot** — Initial, Blue-Green, Canary, Rolling Update and the three corresponding config-only paths. Add Canary-Safe before piloting automatic promotion on a busy production API.
2. **Next** — Linear and Safe Deployment use the same gate evaluator. Add All-In only to explicitly disposable test environments. Verify each against real ECS before marking it supported.
3. **Operator release** — Migration starts with a reversible stateless move between two AWS clusters. Require a separate plan for cross-region data and cross-cloud dependencies.

The offline simulator covers every row. The [ECS prerequisite report](aws-emulator.md#m302-strategy-prerequisites) covers local control-plane checks. Live delivery and IAM verification remain open. The [implementation plan](implementation-plan.md#required-strategy-coverage) identifies the eligible environments and proof required before enabling each strategy.
