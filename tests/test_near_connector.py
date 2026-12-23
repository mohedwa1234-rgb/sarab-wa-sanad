import json
import tempfile
import unittest
from pathlib import Path

from sarab.near_connector import NearClient, mizan_decide, monitor, run_pipeline

FAKE_TOKEN = "ghp_" + "aB3dF6hJ9kL2mN5pQ8rS1tV4wX7yZ0cE3gH6"
JOB = {
    "title": "Secrets leak scan for my GitHub repo",
    "description": "Scan my repository for a leaked api key or token",
    "budgetToken": "USDC",
    "budgetAmount": 5,
}
FILES = [
    ("app.py", "print('hello')\n"),
    ("config.py", f'TOKEN = "{FAKE_TOKEN}"\n'),
    ("README.md", "# demo\n"),
]


class DummyPipelineTest(unittest.TestCase):
    def test_full_pipeline_detect_mizan_scan_report_delivery(self):
        r = run_pipeline(JOB, FILES)
        self.assertTrue(r["accepted"])
        self.assertTrue(r["stages"]["rasid_detected"])
        self.assertEqual(r["stages"]["mizan"]["amount_usdc"], 5.0)
        scan = r["stages"]["sanad_scan"]
        self.assertEqual(scan["verdict"], "FAIL")
        self.assertEqual(scan["files_scanned"], 3)
        self.assertGreaterEqual(scan["findings"], 1)
        delivery = r["delivery"]
        self.assertTrue(delivery["dry_run"])
        self.assertFalse(delivery["sent"])
        report = delivery["deliverable_markdown"]
        self.assertIn("تقرير فحص", report)          # Arabic
        self.assertIn("Scan Report", report)        # English
        self.assertIn("config.py", report)
        self.assertNotIn(FAKE_TOKEN, report)        # hash only, no value

    def test_clean_job_passes(self):
        r = run_pipeline(JOB, [("app.py", "x = 1\n")])
        self.assertTrue(r["accepted"])
        self.assertEqual(r["stages"]["sanad_scan"]["verdict"], "PASS")
        self.assertIn("لا تسريبات", r["delivery"]["deliverable_markdown"])

    def test_rejection_cases(self):
        cases = [
            ({**JOB, "title": "Hack into a competitor site",
              "description": "exploit and bypass login"}, "offensive"),
            ({**JOB, "budgetToken": "USD"}, "not USDC"),
            ({**JOB, "title": "Write a poem",
              "description": "about the sea"}, "out of scope"),
            ({**JOB, "budgetAmount": 2}, "below price floor"),
        ]
        for job, needle in cases:
            r = run_pipeline(job, FILES)
            self.assertFalse(r["accepted"], job)
            self.assertIsNone(r["delivery"])
            self.assertIn(needle, r["stages"]["mizan"]["reason"])

    def test_mizan_caps_at_200(self):
        amount, _ = mizan_decide({**JOB, "budgetAmount": 500})
        self.assertEqual(amount, 200.0)


def _client(rows=None, status=200):
    def transport(method, url, headers):
        assert method == "GET"  # monitoring is read-only
        return status, json.dumps({"assignments": rows or []})
    return NearClient(token="aat_dummy", transport=transport)


class MonitorTest(unittest.TestCase):
    def _root(self):
        tmp = tempfile.TemporaryDirectory()
        root = Path(tmp.name)
        (root / "work").mkdir()
        (root / "work" / "queue.json").write_text(
            json.dumps({"tasks": []}), encoding="utf-8")
        self.addCleanup(tmp.cleanup)
        return root

    def test_zero_assignments(self):
        root = self._root()
        s = monitor(root, clients={"scan": _client(), "sub": _client()},
                    now="2026-12-23T17:32:00+00:00")
        self.assertEqual(s["agents"]["scan"]["assignments"], 0)
        self.assertEqual(s["agents"]["sub"]["assignments"], 0)
        self.assertEqual(s["new_jobs"], [])
        self.assertTrue((root / "work" / "near_monitor.json").exists())

    def test_new_job_queued_once(self):
        root = self._root()
        row = {"assignment": {"assignmentId": "a1"},
               "job": {"title": "Secrets scan"}}
        clients = {"scan": _client([row]), "sub": _client()}
        s = monitor(root, clients=clients, now="2026-12-23T17:32:00+00:00")
        self.assertEqual(s["new_jobs"], ["near-scan-a1"])
        queue = json.loads((root / "work" / "queue.json").read_text())
        self.assertEqual(queue["tasks"][0]["status"], "pending")
        s2 = monitor(root, clients=clients, now="2026-12-23T17:52:00+00:00")
        self.assertEqual(s2["new_jobs"], [])  # no duplicates

    def test_api_error_is_silent_safe(self):
        root = self._root()
        s = monitor(root, clients={"scan": _client(status=500),
                                   "sub": NearClient(token="")},
                    now="2026-12-23T17:32:00+00:00")
        self.assertFalse(s["agents"]["scan"]["ok"])
        self.assertFalse(s["agents"]["sub"]["ok"])
        self.assertEqual(s["new_jobs"], [])


if __name__ == "__main__":
    unittest.main()
