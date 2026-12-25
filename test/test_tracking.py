import unittest

import no_local_env  # noqa: F401
from demistify.feedback import MemoryBackend
from demistify.testing import ScenarioTracker


class TrackerTest(unittest.TestCase):
    def setUp(self):
        self.t = ScenarioTracker(MemoryBackend(), MemoryBackend())
        self.codes = [self.t.invite(n, ["en"]) for n in ("Ana", "Ben", "Cy", "Di")]

    def record(self, code, verdict="pass", scenario="Y1", note=""):
        self.t.record(code=code, scenario=scenario, verdict=verdict, note=note)

    def test_three_different_testers_pass(self):
        for _ in range(3):
            self.record(self.codes[0])
        self.assertEqual(self.t.status()["Y1"]["state"], "review")
        self.record(self.codes[1])
        self.record(self.codes[2])
        self.assertEqual(self.t.status()["Y1"]["state"], "passed")

    def test_a_fail_sticks_until_the_revision_changes(self):
        self.record(self.codes[0], "fail", note="wrong year")
        self.record(self.codes[0])
        for code in self.codes[1:]:
            self.record(code)
        self.assertEqual(self.t.status()["Y1"]["state"], "failed")
        next(s for s in self.t.scenarios if s["id"] == "Y1")["rev"] = 2
        self.assertEqual(self.t.status()["Y1"]["state"], "untested")

    def test_rules(self):
        with self.assertRaises(PermissionError):
            self.record("nope")
        with self.assertRaises(PermissionError):
            self.record(self.codes[0], scenario="E1")  # needs a Spanish reviewer
        with self.assertRaises(ValueError):
            self.record(self.codes[0], "fail")
