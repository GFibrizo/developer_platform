"""Real PostgreSQL companion to the isolated RDS control-plane rehearsal."""

import importlib
import os
import secrets
import subprocess
import sys
import unittest

import psycopg
from fastapi.testclient import TestClient
from psycopg import sql

OWNER = "postgresql+psycopg://platform_owner@db/platform"


class PilotMigrations(unittest.TestCase):
    def test_reapply_and_start(self):
        self.assertEqual(os.environ["DATABASE_URL"], OWNER)
        upgrade = [
            sys.executable,
            "-m",
            "alembic",
            "-c",
            "backend/alembic.ini",
            "upgrade",
            "head",
        ]
        subprocess.run(upgrade, check=True)
        password = secrets.token_hex(24)
        with psycopg.connect(OWNER.replace("+psycopg", ""), autocommit=True) as db:
            self.assertEqual(
                db.execute("SELECT count(*) FROM access.members").fetchone(), (0,)
            )
            db.execute("INSERT INTO delivery.targets VALUES ('pilot.staging', 7, 3)")
            subprocess.run(upgrade, check=True)
            self.assertEqual(
                db.execute("SELECT * FROM delivery.targets").fetchall(),
                [("pilot.staging", 7, 3)],
            )
            db.execute(
                sql.SQL("CREATE ROLE platform_app LOGIN PASSWORD {}").format(
                    sql.Literal(password)
                )
            )
            db.execute("GRANT USAGE ON SCHEMA delivery TO platform_app")
            db.execute("GRANT SELECT, UPDATE ON delivery.outbox TO platform_app")
            db.execute("GRANT SELECT ON delivery.events TO platform_app")
            db.execute("GRANT INSERT ON delivery.activity TO platform_app")
            db.execute("""
                WITH plan AS (
                    INSERT INTO delivery.plans
                        (id,target,actor,generation,baseline,candidate,strategy,expires_at,review,hash)
                    VALUES (gen_random_uuid(),'pilot.staging','system',2,6,7,'rolling',now(),'{}','probe')
                    RETURNING id
                ), operation AS (
                    INSERT INTO delivery.operations
                        (id,plan_id,target,generation,actor,request_key,phase,finished)
                    SELECT gen_random_uuid(),id,'pilot.staging',3,'system','probe','verified',true FROM plan
                    RETURNING id
                ), event AS (
                    INSERT INTO delivery.events (operation,kind,payload)
                    SELECT id,'Verified','{}' FROM operation RETURNING id
                )
                INSERT INTO delivery.outbox (event) SELECT id FROM event
            """)

        os.environ.update(
            DATABASE_URL=OWNER.replace("platform_owner@", "platform_app@"),
            PGPASSWORD=password,
        )
        for module in ("developer_platform.api", "developer_platform.local_api"):
            with self.assertRaises(RuntimeError):
                importlib.import_module(module)

        from developer_platform.pilot import app, publish
        from developer_platform.seed import seed
        from developer_platform.worker import main

        with self.assertRaisesRegex(RuntimeError, "disabled in pilot"):
            seed(None)
        with self.assertRaisesRegex(RuntimeError, "disabled in pilot"):
            main()

        with TestClient(app) as api:
            self.assertEqual(api.get("/healthz").json(), {"ready": True})
            for path in ("/v1/demo", "/v1/apps", "/docs", "/openapi.json"):
                self.assertEqual(api.get(path).status_code, 404)
            for headers in ({"x-local-actor": "maintainer"}, {"x-workspace": "local"}):
                self.assertEqual(api.get("/healthz", headers=headers).status_code, 403)
            self.assertEqual(api.post("/v1/demo/reset").status_code, 404)
        publish()
        publish()
        with psycopg.connect(os.environ["DATABASE_URL"].replace("+psycopg", "")) as db:
            self.assertEqual(
                db.execute(
                    "SELECT published_at IS NOT NULL FROM delivery.outbox"
                ).fetchall(),
                [(True,)],
            )
            with self.assertRaises(psycopg.errors.InsufficientPrivilege):
                db.execute("DELETE FROM delivery.targets")
