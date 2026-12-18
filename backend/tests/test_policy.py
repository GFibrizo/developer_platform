import unittest

from developer_platform.delivery.domain import Conflict
from developer_platform.delivery.policy import Window, baseline_matches, capacity


class PolicyTest(unittest.TestCase):
    def test_restored_intent_requires_a_matching_single_route(self):
        snap = {
            "number": 4,
            "digest": "sha",
            "settings": "prod-1",
            "revision": "commit",
        }
        live = {**snap, "release": 4, "status": 200}
        facts = {
            "generation": 7,
            "counts": {"4": 4},
            "healthy": {"4": 4},
            "production": live,
        }
        self.assertTrue(baseline_matches(facts, snap, 7, 4))
        self.assertFalse(baseline_matches(facts, snap, 6, 4))
        for mismatch in (
            {"counts": {"4": 4, "5": 4}},
            {"healthy": {"4": 3}},
            {"production": {**live, "revision": "other"}},
        ):
            self.assertFalse(baseline_matches({**facts, **mismatch}, snap, 7, 4))

    def test_canary_windows(self):
        window = Window()
        baseline = {"requests": 20, "errors": 0, "p95": 100}

        def decide(seconds, **sample):
            return window.evaluate(
                seconds, {"1": baseline, "2": {**baseline, **sample}}, 1, 2
            )

        self.assertEqual(window.evaluate(5, {}, 1, 2), "hold")
        self.assertEqual(decide(3.99), "hold")
        self.assertEqual(decide(4, requests=4), "hold")
        self.assertEqual(decide(4, p95=None), "hold")
        self.assertEqual(decide(4, requests=5, p95=125), "promote")
        self.assertEqual(decide(4, p95=126), "restore")
        self.assertEqual(decide(4, errors=1), "restore")
        self.assertEqual(decide(45, requests=0), "restore")

    def test_rolling_capacity(self):
        for n in (1, 2, 3):
            with self.assertRaises(Conflict):
                capacity("rolling", n)
        self.assertEqual(capacity("rolling", 4), 5)
