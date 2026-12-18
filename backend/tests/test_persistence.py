"""Runs against a disposable Compose PostgreSQL only. No calls to live services."""

import os
import unittest
from concurrent.futures import ThreadPoolExecutor
from uuid import uuid4

ENABLED = (
    os.environ.get("DATABASE_URL")
    == "postgresql+psycopg://workspace@test-db/workspace_test"
)

if ENABLED:
    from fastapi.testclient import TestClient
    from sqlalchemy import text
    from sqlalchemy.exc import DBAPIError, IntegrityError

    from developer_platform.database import UnitOfWork, engine
    from developer_platform.delivery.domain import Conflict
    from developer_platform.local import TARGET, confirm, prepare
    from developer_platform.local_api import app
    from developer_platform.seed import seed
    from developer_platform.worker import tick


class Runtime:
    def __init__(self):
        self.route = {"generation": 0, "sequence": 0, "weight42": 0, "operation": None}
        self.calls = 0
        self.healthy = True

    def observe(self):
        probes = {
            "41": {"release": 41, "settings": "prod-12", "status": 200},
            "42": {
                "release": 42,
                "settings": "prod-13",
                "status": 200 if self.healthy else 503,
            },
        }
        return {
            "route": self.route,
            "probes": probes,
            "production": probes["42" if self.route["weight42"] == 100 else "41"],
            "staging": {"release": 57, "status": 200, "settings": "stage-18"},
        }

    def shift(self, before, after):
        assert self.route == before
        self.route = after
        self.calls += 1


@unittest.skipUnless(ENABLED, "Use make test with the isolated test-db service")
class Persistence(unittest.TestCase):
    def setUp(self):
        self.runtime = Runtime()
        self.client = TestClient(app, headers={"x-workspace": "local"})
        with UnitOfWork() as u:
            u.db.execute(
                text("""TRUNCATE delivery.progress, catalog.sources, access.collaboration, releases.builds, releases.configs, catalog.apps, access.members, releases.snapshots, releases.images,
               delivery.targets, delivery.plans, delivery.operations, delivery.events, delivery.activity,
               delivery.jobs, delivery.outbox, runtime.observations""")
            )
            seed(u)
            u.runtime.record(TARGET, self.runtime.observe())
            u.commit()
        self.plan = self.preview()

    def test_superseded_build_cannot_replace_newer_staging_input(self):
        from developer_platform.build_worker import complete, discover

        app = "inventory-api"
        repo = "fulfillment/" + app
        with UnitOfWork() as u:
            u.catalog.register(app, "Fulfillment", repo)
            u.catalog.connect(app, repo, 8080, "/healthz", 4)
            discover(u, app, "a" * 40)
            old = u.builds.claim()
            discover(u, app, "b" * 40)
            latest = u.builds.claim()
            u.commit()
        with UnitOfWork() as u:
            self.assertEqual(complete(u, latest, "sha256:" + "b" * 64), "built")
            u.commit()
        with UnitOfWork() as u:
            self.assertEqual(complete(u, old, "sha256:" + "a" * 64), "superseded")
            newest, previous = u.builds.history(app)
            self.assertEqual((newest.status, newest.sha), ("built", latest.sha))
            self.assertEqual(previous.status, "superseded")
            self.assertEqual(u.catalog.source(app).head, latest.sha)

    def preview(self, strategy="canary"):
        with UnitOfWork() as u:
            plan = prepare(u, "maintainer", TARGET, strategy)
            u.commit()
            return plan

    def accept(self, plan=None, key="same-key"):
        with UnitOfWork() as u:
            op = confirm(u, "maintainer", (plan or self.plan).id, key)
            u.commit()
            return op

    def due(self):
        with engine.begin() as db:
            db.execute(
                text(
                    "UPDATE delivery.jobs SET due=now(),lease_until=now()-interval '1 second'"
                )
            )

    def step(self):
        self.due()
        tick(self.runtime)

    def phase(self):
        with UnitOfWork() as u:
            return u.delivery.current(TARGET).phase

    def test_rollback_discards_every_effect(self):
        with self.assertRaises(RuntimeError), UnitOfWork() as u:
            confirm(u, "maintainer", self.plan.id, "key")
            raise RuntimeError("before commit")
        with UnitOfWork() as u:
            for table in ("operations", "events", "jobs", "outbox"):
                self.assertEqual(
                    0, u.db.scalar(text(f"SELECT count(*) FROM delivery.{table}"))
                )
            self.assertEqual(0, u.delivery.target(TARGET).generation)
        self.accept()

    def test_snapshot_constraints_and_restart(self):
        with UnitOfWork() as u:
            u.releases.bind("fixture-42", "sha256:" + "a" * 64)
            u.releases.save("orders-api", "staging", 41, "abc", "fixture", "s")
            u.commit()
        with self.assertRaises(ValueError), UnitOfWork() as u:
            u.releases.bind("fixture-42", "sha256:" + "b" * 64)
        for origin in ["local", "aws"]:
            with self.assertRaises(IntegrityError), UnitOfWork() as u:
                u.releases.save(
                    "orders-api",
                    "production",
                    41 if origin == "local" else 43,
                    "abc",
                    "fixture",
                    "s",
                    origin,
                )
        with self.assertRaises(DBAPIError), UnitOfWork() as u:
            u.db.execute(text("UPDATE releases.snapshots SET settings='changed'"))
        engine.dispose()
        with UnitOfWork() as u:
            seed(u)
            self.assertEqual(
                "prod-12", u.releases.get("orders-api", "production", 41).settings
            )
            self.assertEqual("s", u.releases.get("orders-api", "staging", 41).settings)

    def test_idempotency_and_outbox(self):
        op = self.accept()
        self.assertEqual(self.accept().id, op.id)
        with UnitOfWork() as u:
            u.delivery.publish()
            u.db.execute(text("UPDATE delivery.outbox SET published_at=NULL"))
            u.delivery.publish()
            self.assertEqual(len(u.delivery.activity(op.id)), 1)
            self.assertEqual(u.db.scalar(text("SELECT count(*) FROM delivery.jobs")), 1)

    def test_concurrent_confirmations(self):
        other = self.preview()

        def attempt(plan):
            try:
                return self.accept(plan, str(plan.id)).id
            except Conflict:
                return None

        with ThreadPoolExecutor(2) as pool:
            results = list(pool.map(attempt, [other, self.plan]))
        self.assertEqual(sum(bool(x) for x in results), 1)

    def test_roles_expiry_and_denial(self):
        endpoint = f"/v1/environments/{TARGET}/plans"
        for actor in ("viewer", "developer", "operator", "platform", "unknown"):
            self.assertEqual(
                403,
                self.client.post(
                    endpoint,
                    json={"strategy": "canary"},
                    headers={"x-local-actor": actor},
                ).status_code,
            )
        with UnitOfWork() as u:
            self.assertTrue(u.access.permits("developer", "Fulfillment", "staging"))
            self.assertFalse(u.access.permits("viewer", "Fulfillment", "staging"))
        self.assertEqual(
            200,
            self.client.get(
                "/v1/apps/orders-api", headers={"x-local-actor": "viewer"}
            ).status_code,
        )
        self.assertEqual(
            403,
            self.client.get(
                "/v1/apps/orders-api", headers={"x-local-actor": "platform"}
            ).status_code,
        )
        self.assertEqual(
            409, self.client.post(endpoint, json={"strategy": "all-in"}).status_code
        )
        with engine.begin() as db:
            db.execute(
                text("UPDATE delivery.plans SET expires_at=now()-interval '1 second'")
            )
        with self.assertRaises(Conflict):
            self.accept()

    def test_api_confirmation_and_replay(self):
        other = self.preview()

        def send(pid, key, actor="maintainer"):
            return self.client.post(
                f"/v1/plans/{pid}/confirm",
                headers={"idempotency-key": key, "x-local-actor": actor},
            )

        first = send(self.plan.id, "a")
        self.assertEqual(first.status_code, 202)
        self.assertEqual(send(self.plan.id, "a").json(), first.json())
        self.assertEqual(send(other.id, "a").status_code, 409)
        self.assertEqual(send(other.id, "b").status_code, 409)
        self.assertEqual(
            self.client.get(
                first.json()["url"], headers={"x-local-actor": "platform"}
            ).status_code,
            403,
        )

    def test_stale_and_revoked(self):
        with engine.begin() as db:
            db.execute(
                text(
                    "UPDATE runtime.observations SET observed_at=now()-interval '1 minute'"
                )
            )
        self.assertIsNone(self.client.get("/v1/apps/orders-api").json()["observed"])
        with self.assertRaises(Conflict):
            self.accept()
        with engine.begin() as db:
            db.execute(
                text("UPDATE access.members SET role='viewer' WHERE actor='maintainer'")
            )
        result = self.client.post(
            f"/v1/plans/{self.plan.id}/confirm", headers={"idempotency-key": "revoked"}
        )
        self.assertEqual(result.status_code, 403)

    def test_fail_before_traffic_and_after_exposure(self):
        self.accept()
        self.runtime.healthy = False
        self.step()
        self.assertEqual(self.phase(), "rejected")
        self.assertEqual(self.runtime.calls, 0)
        self.runtime.healthy = True
        self.accept(self.preview(), "again")
        self.step()
        self.step()
        self.runtime.healthy = False
        self.step()
        self.step()
        self.step()
        self.assertEqual(self.phase(), "recovered")
        self.assertEqual(self.runtime.route["weight42"], 0)

    def test_worker_crash_after_external_effect(self):
        op = self.accept()
        self.step()
        self.due()

        def crash():
            raise SystemExit(1)

        with self.assertRaises(SystemExit):
            tick(self.runtime, crash)
        self.assertEqual(self.runtime.route["weight42"], 5)
        with UnitOfWork() as u:
            stale = u.delivery.operation(op.id)
            self.assertIsNone(u.delivery.claim())
        self.step()
        self.assertEqual(self.phase(), "paused")
        self.assertEqual(self.runtime.calls, 1)
        with self.assertRaises(Conflict), UnitOfWork() as u:
            u.delivery.checkpoint(stale, None, {})
        path = f"/v1/operations/{op.id}/approve"
        self.assertEqual(202, self.client.post(path).status_code)
        self.assertEqual(409, self.client.post(path).status_code)
        self.step()
        self.step()
        self.assertEqual(self.phase(), "verified")
        with UnitOfWork() as u:
            self.assertEqual(u.delivery.target(TARGET).stable, 42)

    def test_conflicting_route_blocks_writes(self):
        self.accept()
        self.step()
        self.runtime.route.update(generation=9, operation=str(uuid4()))
        self.step()
        self.assertEqual(self.phase(), "blocked")
        self.assertEqual(self.runtime.calls, 0)

    def test_revoke_before_execution(self):
        self.accept()
        with engine.begin() as db:
            db.execute(
                text("UPDATE access.members SET role='viewer' WHERE actor='maintainer'")
            )
        self.step()
        self.assertEqual(self.phase(), "blocked")
        self.assertEqual(self.runtime.calls, 0)

    def test_observation_outage_never_advances(self):
        self.accept()

        class Unavailable:
            def observe(self):
                raise TimeoutError("probe timeout")

        tick(Unavailable())
        self.assertEqual(self.phase(), "preflight")
        self.step()
        self.assertEqual(self.phase(), "shifting")

    def test_leases_allow_other_targets(self):
        self.accept()
        with UnitOfWork() as u:
            target = "status-api.production"
            u.delivery.register(target, 41)
            plan = u.delivery.preview(
                target,
                "platform",
                "blue-green",
                {"baseline": {"number": 41}, "candidate": {"number": 42}},
            )
            u.delivery.confirm(plan.id, "platform", "key")
            u.commit()
        with UnitOfWork() as a, UnitOfWork() as b:
            self.assertNotEqual(a.delivery.claim().target, b.delivery.claim().target)
