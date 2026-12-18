import ast
import unittest
from pathlib import Path

from fastapi.testclient import TestClient

from developer_platform.api import create_app
from developer_platform.releases.public import Release, ReleaseBook


class DeliveryTests(unittest.TestCase):
    def setUp(self):
        self.client = TestClient(create_app())
        self.view = self.client.get("/v1/demo").json()

    def send(self, route, code=200, **payload):
        data = {"revision": self.view["delivery"]["revision"], **payload}
        result = self.client.post("/v1/demo/" + route, json=data)
        self.assertEqual(result.status_code, code, result.text)
        if code == 200:
            self.view = result.json()
        return self.view["delivery"]

    def test_reject_hold_and_recover(self):
        self.send("confirm", strategy="canary-safe")
        result = self.send("check", signal="failed")
        self.assertEqual(result["stable"], 41)
        self.assertIn("rejected", result["history"][0]["title"])
        self.send("confirm", strategy="canary-safe")
        self.assertEqual(self.send("check", signal="healthy")["step"], 1)
        self.assertTrue(self.send("check", signal="missing")["held"])
        result = self.send("check", signal="failed")
        self.assertEqual(result["stable"], 41)
        self.assertIn("restored", result["history"][0]["title"])
        self.send("check", 409, signal="healthy")

    def test_stale_duplicate_invalid_and_disallowed_commands(self):
        for strategy in ("migration", "initial", "all-in", "unexpected"):
            self.send("confirm", 409, strategy=strategy)
        stale = self.view["delivery"]["revision"]
        self.send("confirm", strategy="rolling")
        self.send("confirm", 409, strategy="rolling", revision=stale)
        self.send("confirm", 409, strategy="blue-green")
        self.send("check", 422, signal="ignore")
        self.send("check", 409, signal="healthy", revision=stale)

    def test_every_production_path_requires_final_verification(self):
        for strategy in self.view["strategies"]:
            if not strategy["production_update"]:
                continue
            self.send("confirm", strategy=strategy["key"])
            for _ in strategy["steps"][:-1]:
                self.assertEqual(self.send("check", signal="healthy")["stable"], 41)
            self.assertEqual(self.send("check", signal="healthy")["stable"], 42)
            self.assertEqual(self.view["stable"]["settings"], "prod-13")
            self.send("confirm", strategy="blue-green")
            self.send("check", signal="healthy")
            self.send("check", signal="healthy")
            self.assertEqual(self.view["stable"]["settings"], "prod-12")
            self.assertEqual(self.view["staging"]["number"], 57)

    def test_release_evidence_is_available_without_a_chat_endpoint(self):
        self.assertNotIn("/v1/demo/ask", self.client.app.openapi()["paths"])
        self.assertEqual(self.client.post("/v1/demo/ask").status_code, 404)
        events = self.client.get("/v1/demo").json()["delivery"]["history"]
        self.assertIn("HTTP 200", events[0]["detail"])
        self.assertIn("HTTP 503", events[1]["detail"])
        self.assertEqual(self.view, self.client.get("/v1/demo").json())

    def test_release_identity(self):
        release = Release("x", "production", 1, "abc", "123", "version-1", 2)
        with self.assertRaises(ValueError):
            ReleaseBook([release, release])


class BoundaryTests(unittest.TestCase):
    def test_context_isolation(self):
        root = Path(__file__).resolve().parents[1] / "developer_platform"
        for file in root.glob("*/**/*.py"):
            depth = len(file.relative_to(root).parts) - 1
            for node in ast.walk(ast.parse(file.read_text())):
                if isinstance(node, ast.ImportFrom):
                    self.assertLessEqual(node.level, depth, file)
                    names = [node.module or ""]
                elif isinstance(node, ast.Import):
                    names = [alias.name for alias in node.names]
                else:
                    continue
                for name in names:
                    self.assertNotEqual(name.split(".")[0], "developer_platform", file)
                    if (
                        file.name in {"domain.py", "rollout.py"}
                        or "domain" in file.parts
                    ):
                        self.assertNotIn(
                            name.split(".")[0],
                            {"fastapi", "pydantic", "sqlalchemy", "boto3"},
                            file,
                        )
