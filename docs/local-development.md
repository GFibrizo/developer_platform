# Run and test the local workspace

[Overview](../README.md) · [Task tracker](implementation-plan.md) · [State and recovery](state-management.md) · [Fixture baseline](pilot-baseline.md)

## Start from a checkout

Install Docker with Compose and Make. Start Docker Desktop or the local Docker engine. From the repository root run:

```sh
make up
```

This builds the services, resolves the local image IDs, applies Alembic migrations, seeds missing fixture data and waits for startup. The first build needs access to package and image registries. The workspace runs without GitHub credentials, AWS credentials or AI services. Use `make up` on subsequent runs too. The wrapper reuses the two pinned sample images and passes their IDs to Compose.

| Local address | What to look for |
| --- | --- |
| [Portal](http://127.0.0.1:3000/) | My apps, search, ownership filters, local identity menu and import |
| [Stable HTTP endpoint](http://127.0.0.1:8088/) | Release number, settings marker, health and local image ID |
| [Observed proxy route](http://127.0.0.1:8088/route) | Weight assigned to 42, owning operation and generation |
| [Fixture API](http://127.0.0.1:8000/docs) | Application list, snapshots, operation history and commands |

Only loopback ports are published. To use different ports, run `PORTAL_PORT=3300 API_PORT=8300 ROUTE_PORT=8388 APP_PORT=8390 make up`. The portal uses `X-Local-Actor` for development. Anyone with local access can switch identities. Keep this workspace local.

## Import and promote a service

1. Open [My apps](http://127.0.0.1:3000/). Search by name, repository or team. **Owned** means you are the recorded owner. **Collaborating** includes other services on your team and explicit read-only grants. The default `maintainer` owns **orders-api** and has a grant for **status-api**, a Platform catalog entry without a runtime.
2. Use the top-right identity menu to select `developer`. Select **Import app** and choose **fulfillment/shipping-api**. Keep `main`, port 8080, `/healthz` and four replicas. The other Fulfillment fixtures are **inventory-api** and **pricing-api**. The `platform` identity manages **metrics-api** and **reports-api**. The `viewer` and `operator` identities can inspect Fulfillment releases.
3. Watch **Builds**, then **Staging**. **Open staging** requests the running [service](http://127.0.0.1:8090/shipping-api/staging). Check its digest and `stage-1`. The Git fixture runs entirely in Compose. The worker checks main about every two seconds and stages the newest successful build automatically. The first build can take longer while the compiler warms up.
4. Switch to `maintainer` and open **Collaborating → shipping-api**. Select **Promote staging → Review plan**. Inspect Initial, the pinned image, `prod-1` and the absence of a prior release. Confirm, then open [production](http://127.0.0.1:8090/shipping-api/production). Check that the digest matches staging and that **Builds** still has one entry.
5. Run `make merge APP=shipping-api`. Wait for verified staging #2. Run `make exercise APP=shipping-api MODE=probe NUMBER=2` to fail the private production probe. Promote using Blue-Green and confirm the rejection. Production should still serve #1. Run `make exercise APP=shipping-api MODE=clear`, then **Retry release**. Review and confirm. **Roll back** restores #1 and its settings.
6. Use **Change settings** to deploy a different non-secret marker with the same image. Review code, settings, secret version reference, gates, capacity and recovery. Editing requires a fresh plan. Bookmark the operation URL or select **Release history** after restarting. The rollback restores release settings and image only. External writes and database migrations have their own recovery procedures.

### Test different strategies

| Strategy or drill | Expected result |
| --- | --- |
| Initial | Private until readiness succeeds. The first release has no recovery target. |
| Blue-Green | Keep the baseline while testing a replacement pool, then switch and verify the endpoint. |
| Canary | Pause at 5%. A maintainer approves 100%. Restart the worker during the pause with `make restart-worker`. |
| Canary-Safe | When analyzing, run `make exercise APP=shipping-api MODE=load`. The runner sends 240 requests through the route. The local policy waits four seconds and needs five samples per pool. It recovers if evidence is missing at 45 seconds, errors increase by more than 0.5 percentage points or p95 exceeds the larger of 25 ms and 125% of baseline. These are accelerated fixture thresholds. |
| Rolling Update | Four replicas allow one extra slot at the 125% limit. Watch counts by revision. For a failed second replacement run `make exercise APP=shipping-api MODE=batch NUMBER=2` before confirmation. |
| Failed build | Run `make break-build APP=shipping-api`. Both live releases stay intact. A normal `make merge APP=shipping-api` provides the next valid commit. |
| Recovery prerequisites | Use `make exercise APP=shipping-api MODE=evict NUMBER=1` when #1 is inactive to stop that pool. Rollback recreates it. Modes `artifact` and `secret` simulate missing dependencies by release number. Mode `errors` injects HTTP 503 responses for a revision. |

Use `make exercise APP=shipping-api MODE=clear` after each fault. Replace the app and release numbers with those visible in your workspace. `batch` uses a one-based replacement slot. Only the local CLI exposes these fault controls.

## Exercise a real traffic switch

1. Open [orders-api](http://127.0.0.1:3000/apps/orders-api). On first startup the worker records actual HTTP probes for both production revisions and staging. Wait for **Rejected**. Production 41 serves `prod-12`. Candidate 42 returns HTTP 503 because its synthetic dependency is offline. Staging 57 uses the candidate image with different settings. In **Release summary**, follow **Inspect probe** to the event. Expand **Compare changes** to check the two commits and settings. Compare the recorded traffic split with the current production panel and stable endpoint.
2. Run `make healthy`. Wait for the portal to show `prod-13 · 200`. This changes the synthetic dependency without modifying the release. Choose **Canary · 5%**, **Review retry**, then **Confirm deployment**.
3. Wait for **Paused**. Check the route for `weight42` equal to 5. Individual requests are randomly distributed. Five percent is a routing weight, not a promise about a small sample.
4. Run `make restart-worker` or refresh the browser. The operation ID and traffic split should stay the same. Choose **Approve 100% traffic**. Wait for **Verified** and check that the endpoint returns 42 and `prod-13`.
5. Select **Blue-Green**, then **Review rollback** and **Confirm deployment**. The endpoint returns 41 and `prod-12` after verification. Use a link in **Recent operations** to inspect the previous attempt.
6. To test automatic recovery, repeat the Canary retry from 41 and run `make fail` while paused at 5%. The worker should restore the old route and verify it before reporting **Recovered**. Run `make healthy` before another healthy retry. Use `make fail` only while 41 is the baseline. It makes the 42 fixture unhealthy immediately.

### Inspect and stop

```sh
make logs
docker compose exec -T db psql -U workspace -d workspace -c 'SELECT target, stable, generation FROM delivery.targets'
docker compose exec -T db psql -U workspace -d workspace -c 'SELECT id, kind, operation FROM delivery.events ORDER BY id DESC LIMIT 10'
curl -s -H 'X-Local-Actor: viewer' http://127.0.0.1:8000/v1/apps
make down
```

`make logs` follows output until Ctrl+C. `make stop` stops the containers. `make down` removes them and preserves named volumes. `make up` restarts from those volumes. To intentionally erase only the default local project's fixture data and rebuild, use `make reset CONFIRM=developer-platform-local`. A changed sample image ID is rejected for an existing immutable release. Use a different Compose project with alternate ports to preserve an older workspace.

## Repeatable test commands

| Command | Dependencies and checks |
| --- | --- |
| `make test-aws` | Docker and Make. Runs the [three emulator suites](aws-emulator.md) with no host ports or AWS credentials. |
| `make test-aws-strategies` | Run the [ECS prerequisite checks](aws-emulator.md#m302-strategy-prerequisites) alone. Allow a minute for the pause to expire. |
| `make test` | Docker and Make. Runs Python tests with a separate in-memory-volume PostgreSQL service named `test-db`. Tests clear that test database's tables between cases. |
| `make bootstrap` | One-time setup for the browser and simulator suites. Requires Python 3.13 and Node with npm. Creates the project virtual environment and installs the locked packages and headless Chromium. |
| `make test-demo` | Runs strategy and simulator tests, compares both generated contracts, type-checks, builds Next.js and tests the offline HTML prototype and drives the in-memory portal at desktop and phone widths. Uses loopback ports 3100 and 8100. Run `make test` separately for the PostgreSQL cases. |
| `make test-live` | Runs the rollout matrix and browser tests in a disposable Compose project on 3310, 8310, 8311 and 8312. Requires Docker and the browser setup. The test stops its own API and worker. Cleanup removes only the temporary project and its volumes. |

Run the browser suites one at a time. The [live test](../frontend/e2e/local.spec.ts) starts from a failed preflight, restarts the API and checks the same operation ID. It runs a worker process which exits with code 86 immediately after the proxy acknowledges a 5% switch. The database still says `shifting`. A replacement waits for lease expiry and inspects the route before resuming. The test checks that the route identity is unchanged, then promotes, rolls back and reloads prior evidence.

The drill also takes a PostgreSQL backup before the canary and restores it into a second database after promotion. The [read-only inspection](../backend/developer_platform/inspect_restore.py) must report a mismatch without changing live traffic. To inspect the current workspace manually, run `docker compose exec -T worker python -m developer_platform.inspect_restore`. It compares each saved staging and production baseline for imported apps with the actual revision, settings, digest and replica counts. A rollout in progress also requires reconciliation.

## Implementation boundaries

- The [Unit of Work](../backend/developer_platform/database.py) opens a SQLAlchemy transaction with scoped repositories. Uncommitted work rolls back. The [ledger](../backend/developer_platform/delivery/repository.py) reserves a generation and saves the approval, job, domain event and outbox row in one commit. An identical key and actor can retrieve the existing operation. The outbox projects events into activity with a unique event ID.
- The [worker](../backend/developer_platform/worker.py) leases a due row for eight seconds, releases database locks before HTTP calls and checks ownership again before saving. The [proxy](../local/service.py) persists route changes separately using compare-and-set. A conflicting route blocks automation. Inspect the route and operation before resetting a disposable fixture. Missing observations expire after 15 seconds.
- **orders-api** uses two prebuilt Docker pools and staging. For imports, a [separate runner](../runner/serve.py) validates the bundled Git template and [builds a static Go sample](../runner/builds.py) into a scratch OCI image. It verifies the private registry digest, extracts the layer and runs replicas as processes inside its container. Each uses a private ephemeral port mapped by the runner, so a single host can test multiple services with the same declared port. Git, active routes, images and PostgreSQL data use named volumes. Fault flags and request samples reset on runner restart.
- The API and worker reach the runner on the control network. The worker and runner also reach the workload network. No service mounts the host Docker socket. This setup supports only the trusted fixtures. Secret availability uses synthetic version references. The release summary uses the recorded deployment events. See the [plan](implementation-plan.md) for company authentication and AWS execution.
