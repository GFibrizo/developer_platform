import unittest
from dataclasses import replace

from developer_platform.delivery.domain import Conflict
from developer_platform.delivery.ecs import (
    Pause,
    Prerequisites,
    SettingsChange,
    validate_ecs_strategy,
)

FIRST = Pause("deployment-42", "preflight", 0)
SECOND = Pause("deployment-42", "after-dwell", 5)
CANARY = Prerequisites(
    controller="ECS",
    strategy="CANARY",
    replicas=4,
    running=4,
    task_limit=8,
    restricted=True,
    verified_baseline=True,
    paired_routing=True,
    pauses=(FIRST, SECOND),
    timeout_restores=True,
    canary=(5, 10),
)
BLUE = replace(CANARY, strategy="BLUE_GREEN", pauses=(FIRST,), canary=None)
ROLLING = Prerequisites(
    "ECS", "ROLLING", 4, 4, 5, verified_baseline=True, rolling=(100, 125)
)
INITIAL = Prerequisites("ECS", "ROLLING", 4, 0, 4, empty=True, restricted=True)


class EcsEligibility(unittest.TestCase):
    def blocked(self, strategy, target, reason, **changes):
        with self.assertRaisesRegex(Conflict, reason):
            validate_ecs_strategy(strategy, replace(target, **changes))

    def test_only_pilot_methods_and_native_controller(self):
        for key in (
            "linear",
            "safe",
            "safe-deployment",
            "all-in",
            "migration",
            "unknown",
        ):
            self.blocked(key, CANARY, "Unsupported")
        for controller in ("CODE_DEPLOY", "EXTERNAL", ""):
            self.blocked("canary", CANARY, "controller", controller=controller)
        self.blocked("canary", ROLLING, "separate service topology")
        self.blocked("rolling", BLUE, "separate service topology")

    def test_initial_requires_confirmed_absence_and_restricted_ingress(self):
        self.assertEqual(validate_ecs_strategy("initial", INITIAL), 4)
        self.blocked("initial", INITIAL, "empty", empty=False)
        self.blocked("initial", INITIAL, "empty", running=1)
        self.blocked("initial", ROLLING, "empty")
        self.blocked("initial", INITIAL, "restricted", restricted=False)
        self.blocked("rolling", INITIAL, "healthy baseline", task_limit=5)

    def test_verified_baseline_and_capacity_are_required(self):
        self.blocked("blue-green", BLUE, "healthy baseline", running=0)
        self.blocked("canary", CANARY, "healthy baseline", verified_baseline=False)
        self.blocked("blue-green", BLUE, "8 tasks", task_limit=7)
        self.blocked("rolling", ROLLING, "5 tasks", task_limit=4)
        self.blocked("rolling", ROLLING, "spare slot", replicas=1, running=1)
        self.blocked("rolling", ROLLING, "positive", replicas=0)
        self.blocked("rolling", ROLLING, "100%", rolling=(50, 200))
        self.assertEqual(validate_ecs_strategy("rolling", ROLLING), 5)

    def test_private_route_and_timeout_rollback(self):
        self.assertEqual(validate_ecs_strategy("blue-green", BLUE), 8)
        self.blocked("blue-green", BLUE, "paired", paired_routing=False)
        self.blocked("blue-green", BLUE, "private", restricted=False)
        self.blocked("blue-green", BLUE, "pause", pauses=())
        self.blocked("blue-green", BLUE, "rollback", timeout_restores=False)

    def test_canary_pause_identity_and_exposure(self):
        self.assertEqual(validate_ecs_strategy("canary", CANARY), 8)
        self.blocked("canary", CANARY, "dwell", canary=(10, 1))
        for pauses in (
            (FIRST,),
            (FIRST, replace(SECOND, hook=FIRST.hook)),
            (FIRST, replace(SECOND, hook="")),
            (FIRST, replace(SECOND, deployment="old")),
            (FIRST, replace(SECOND, exposure=100)),
            (SECOND, FIRST),
        ):
            self.blocked("canary", CANARY, "distinct pause", pauses=pauses)
        self.blocked("canary-safe", CANARY, "p95")
        self.assertEqual(
            validate_ecs_strategy(
                "canary-safe", replace(CANARY, revision_metrics=True)
            ),
            8,
        )

    def test_settings_changes_keep_the_digest_and_inherit_all_gates(self):
        digest = "sha256:" + "a" * 64
        change = SettingsChange(digest, digest, "prod-13", "prod-14")
        for method, target in (
            ("blue-green", BLUE),
            ("rolling", ROLLING),
            ("canary", CANARY),
        ):
            validate_ecs_strategy(method, target, settings=change)
            for bad in (
                replace(change, candidate_digest="other"),
                replace(change, previous_digest="latest", candidate_digest="latest"),
                replace(change, candidate_marker="prod-13"),
                replace(change, previous_marker=""),
            ):
                with self.assertRaises(Conflict):
                    validate_ecs_strategy(method, target, settings=bad)
        with self.assertRaisesRegex(Conflict, "previous release"):
            validate_ecs_strategy("initial", INITIAL, settings=change)
        with self.assertRaisesRegex(Conflict, "rollback"):
            validate_ecs_strategy(
                "canary", replace(CANARY, timeout_restores=False), settings=change
            )
