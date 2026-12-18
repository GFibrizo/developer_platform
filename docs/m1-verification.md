# M1 local verification

[Implementation plan](implementation-plan.md#m1-deploy-locally) · [Run it locally](local-development.md) · [Recovery cases](testing.md#state-and-recovery-drills)

Tested on 2026-12-16 in Docker Compose with PostgreSQL 17, schema `003_services` and Chromium. At verification time the repository had no committed revision. The sample Git revisions below identify the workloads. The tests use temporary projects, generated commit IDs and synthetic identities. Each run produces its own IDs. No AWS account, hosted Git provider or model is involved.

## Reproduce

Install Docker Compose, Make, Python 3.13 and Node with npm. From the repository root run `make bootstrap` once, then the following commands.

| Command | Observed result |
| --- | --- |
| `make test` | 23 passed with the isolated PostgreSQL database. Includes transaction rollback, competing confirmations, permissions, stale leases, duplicated events, out-of-order builds, Canary-Safe boundaries, capacity and restored route mismatches. |
| `make test-demo` | Five strategy tests, both OpenAPI comparisons, type checking, the Next.js production build and desktop and mobile Chromium checks passed. The simulator skips database-specific cases run by `make test`. |
| `make test-live` | [Strategy matrix](../scripts/check-rollouts.py), [catalog](../frontend/e2e/home.spec.ts), [onboarding](../frontend/e2e/imports.spec.ts) and [incident recovery](../frontend/e2e/local.spec.ts) passed. The suite starts twice on the same volumes, tests real local URLs and removes its own project. |
| `make up` | Existing local workspace migrated to `003_services`. The default maintainer saw one owned app and one read-only collaboration. The restore inspector reported verified #41, zero traffic on #42. |

## Release inspection without AI

The [local incident test](../frontend/e2e/local.spec.ts) checks the HTTP 503, the recorded 100% route to #41 and a link to the matching probe event. It opens **Compare changes** by keyboard and checks both commit IDs and settings. The [demo suite](../frontend/e2e/demo.spec.ts) checks the direct evidence controls in the offline prototype and both simulator layouts. The [API test](../backend/tests/test_platform.py) verifies that the retired question endpoint returns 404 and that inspecting the release leaves its state unchanged.

## Portal exit check

In a fresh disposable workspace a developer corrected an invalid health path and imported `fulfillment/shipping-api`. Verified staging returned `stage-1`. A maintainer promoted the digest to `prod-1`. A double click started one operation and another tab's competing confirmation required a fresh review. A new merge staged automatically. The private production probe failed, leaving the original production snapshot intact. A retry after clearing the fault succeeded and Blue-Green rollback restored the original snapshot.

The first successful portal run returned `sha256:38a3447a87306374bc2d671e2d5bb027da55e03c5b4ec16725f3d0d93e896bc2`. A settings release using `second-marker` paused at 5%. After a restart and approval, rollback operation `d157d1c3-ac3c-4a99-87ef-15a5e84fb0e1` verified the original digest and `prod-1`. The build ledger contained two builds for two commits.

## Strategy observations and audit trail

These are excerpts from one separate run of the same rollout matrix for `inventory-api`. Evidence IDs refer to records in that disposable PostgreSQL database. The suite checks responses against the actual snapshot at runtime. These identifiers are historical examples.

| Commit | Registry result |
| --- | --- |
| `391e48bad9c0239fd1e6240360f548a6886248d0` | `sha256:63a89e8713add9b4dc3e74d9f7b0789d17049565cc5a19ec6ad4e8a45f2d9d22` |
| `3121c349dddfdca314d06d582bfb0b58b80a0eff` | Invalid version failed validation. Existing production remained available. |
| `8946b07b709a541598973745d595779943640c80` | `sha256:5c30610381976babcc4dc604270942288e0326e30e0e8b0ed66cc0d48ec4c9b3` |

| Operation prefix | Evidence IDs | Outcome |
| --- | --- | --- |
| `ad257b6c`, `c570f737` | 11, 17, 18 | First private probe rejected. HTTP 404 persisted until a successful Initial retry verified #1. |
| `f484807c`, `de92a222` | 30, 33, 36, 39 | Blue-Green switched to #2. Both an unavailable image and a missing secret reference prevented unsafe rollback. After eviction the old pool was recreated and #1 verified. |
| `0b200b20` | 42, 43 | Blue-Green verified `marker-blue-green`. |
| `5bf599f1` | 53, 56, 57 | 5% exposure, approval event 36, 100% exposure and verification of `marker-canary`. A repeated approval returned 409. |
| `31bd6ce4` | 66, 69, 71, 75, 76 | New replica counts advanced from zero through four. Rolling verified `marker-rolling` without deriving traffic percentages. |
| `2bc73bee` | 85, 103, 106, 107 | Canary-Safe held without traffic, then passed after load and verified `marker-canary-safe`. |
| `eb82619b` | 117, 119, 120, 123 | A failed second replacement stopped progress. The old pool was restored and verified. |
| `35cb89a6` | 126, 142, 143, 144 | Candidate errors breached the gate at 5%. The original route returned and `prod-1` verified. |

The settings changes reused the first image digest. Each successful settings change was followed by a rollback to `prod-1`. The policy tests inject elapsed time for minimum dwell, sample requirements, latency and rollback deadline. Faults for artifact and secret availability use fixture flags.

## Recovery and remaining scope

The expanded [imported-app drill](../frontend/e2e/imports.spec.ts) stopped the worker immediately after a 5% switch for a settings release. The database still showed `shifting`. The replacement reached `paused` with the same operation ID, route start time and sequence. After a second restart of both API and worker, the bookmarked operation accepted approval. Rollback `41b35848-61d7-476e-801b-572d3b4c95ae` restored `prod-1` with `sha256:6a87dc7d54fcefcda5bc362fefd6c4f1b4a450c044f6c29d5cc3c4d1a7fb2e7c`.

The seeded drill interrupted the worker after the route accepted 5% and before the database checkpoint. After lease expiry the replacement read the same route. A separate database restored from an earlier backup reported a mismatch without altering live traffic. Warm rollback and a failing Canary restored #41 with `prod-12`. The stable endpoint still returned #41 during a portal, API, worker and database outage.

Only the bundled Git template is executable. The runner launches private processes from verified image layers inside one Docker container. These checks cover local execution, synthetic permissions and recovery. Company sign-in, AWS behavior and real pilot timings require separate validation. The uncoached M0.03 study remains open before formal milestone sign-off.
