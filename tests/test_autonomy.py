"""Autonomy fixes approved 2026-12-27. Mock/dry-run only."""
import json
import tempfile
import unittest
from datetime import date
from pathlib import Path

from sarab import brain, near_connector as N, payment_verify as PV
from sarab import sender

JOB = {"jobId": "j1", "title": "Secrets leak scan",
       "description": "security audit", "budgetToken": "USDC",
       "budgetAmount": 50}


def batch(root, n=3):
    msgs = [{"to": f"c{i}@example.com", "subject": "s", "body": "b"}
            for i in range(n)]
    return sender.approve_batch(root, "b1", msgs, approval_ref="card-1")


class AutonomyTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(tempfile.mkdtemp())

    def test_intake_reads_new_radar_rows(self):
        results = self.root / "work" / "results"
        results.mkdir(parents=True)
        (results / "github-radar-latest.md").write_text(
            "- [NEW 70] [[Bounty $50] Arabic docs]"
            "(https://github.com/x/y/issues/1) — paid signal\n"
            "- [70] [Old row](https://github.com/x/y/issues/2)"
            " — agents explicitly allowed\n", encoding="utf-8")
        opps = brain.intake(self.root)
        self.assertEqual(len(opps), 2)
        self.assertTrue(opps[1]["agent_allowed"])

    def test_sender_requires_approval_ref(self):
        with self.assertRaises(ValueError):
            sender.approve_batch(self.root, "b", [], approval_ref="")

    def test_sender_limits(self):
        batch(self.root, 3)
        sent = []
        out = sender.run_due(self.root, today=date(2026, 12, 28),
                             transport=lambda *a: sent.append(a) or True)
        self.assertEqual(len(out["sent"]), 2)
        self.assertIn("limit", out["skipped"][0]["reason"])
        self.assertTrue(all(a[0] == sender.FROM_MAILBOX for a in sent))

    def test_sender_stop_and_tamper(self):
        batch(self.root, 2)
        sender.record_stop_signal(self.root, "c0@example.com", "refusal")
        p = self.root / "work" / "sender_queue.json"
        data = json.loads(p.read_text())
        data["batches"][0]["messages"][1]["body"] = "tampered"
        p.write_text(json.dumps(data))
        out = sender.run_due(self.root, today=date(2026, 12, 28),
                             transport=lambda *a: True)
        self.assertEqual(out["sent"], [])
        self.assertEqual(len(out["skipped"]), 2)

    def test_sender_dry_run(self):
        batch(self.root, 1)
        out = sender.run_due(self.root, today=date(2026, 12, 28))
        self.assertFalse(out["live"])
        self.assertTrue(out["sent"][0]["dry_run"])

    def test_near_bid_dry_run_and_cap(self):
        out = N.place_bid(JOB)
        self.assertFalse(out["placed"])
        self.assertEqual(out["payload"]["amountUsdc"], 50)
        self.assertEqual(N.bid_decide({**JOB, "budgetAmount": 9999})[0], 200)

    def test_near_bid_rejects_unproven(self):
        for job in ({**JOB, "budgetToken": None},
                    {**JOB, "budgetAmount": 0},
                    {**JOB, "budgetAmount": 3},
                    {**JOB, "title": "pentest hack into site"}):
            self.assertIsNone(N.bid_decide(job)[0])

    def test_brain_judge_tightens_only(self):
        opp = {"id": "o1", "title": "Secrets scan", "amount": 15,
               "payout": "USDC", "agent_allowed": True,
               "description": "security audit"}
        scored = brain.rasid_score(opp)
        draft = brain.saigh_draft(opp, scored)
        env = {"GEMINI_API_KEY": "x"}
        reject = lambda *a, **k: ({"verdict": 2}, "selected:gemini")
        accept = lambda *a, **k: ({"verdict": 0}, "selected:gemini")
        self.assertEqual(brain.mizan_judge(
            opp, scored, draft, env=env, picker=reject)[0], "reject")
        self.assertEqual(brain.mizan_judge(
            opp, scored, draft, env=env, picker=accept)[0], "accept")
        bad = {**opp, "agent_allowed": False}
        self.assertEqual(brain.mizan_judge(
            bad, brain.rasid_score(bad), draft, env=env,
            picker=accept)[0], "reject")
        self.assertEqual(brain.mizan_judge(
            opp, scored, draft, env={})[0], "accept")

    def test_payment_verify_mock(self):
        addr = "ReceiveAddr111"
        tx = {"result": {"meta": {"err": None,
              "preTokenBalances": [{"owner": addr, "mint": PV.USDC_MINT,
                                    "uiTokenAmount": {"uiAmount": 10}}],
              "postTokenBalances": [{"owner": addr, "mint": PV.USDC_MINT,
                                     "uiTokenAmount": {"uiAmount": 160}}]}}}
        out = PV.verify_receipt("sig", 150, receive_address=addr,
                                transport=lambda p: tx)
        self.assertTrue(out["ok"])
        self.assertEqual(out["received_usd"], 150)
        self.assertFalse(PV.verify_receipt(
            "sig", 150, receive_address="",
            transport=lambda p: tx)["ok"])


if __name__ == "__main__":
    unittest.main()
