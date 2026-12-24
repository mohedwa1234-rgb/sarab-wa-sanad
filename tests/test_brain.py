import json
import tempfile
import unittest
from pathlib import Path

from sarab import brain, knowledge as K


class BrainTest(unittest.TestCase):
    def test_knowledge_blocks_used(self):
        self.assertEqual(K.OFFERS["near_secrets_scan_usdc"], 5)
        self.assertEqual(K.OFFERS["full_scan_usdc"], 15)
        self.assertEqual(K.OFFERS["protection_monthly_official_usdc"], 200)
        self.assertEqual(K.OFFERS["protection_monthly_launch_usdc"], 90)
        self.assertEqual(K.OFFERS["price_cap_usdc"], 300)  # يغطي اشتراك الأمن 300
        self.assertNotIn("protection_ladder", K.OFFERS)
        self.assertIn("purple gradients", K.DESIGN["banned"])
        self.assertEqual(sum(K.SALES["scoring_weights"].values()), 100)

    def test_rasid_accepts_qualified(self):
        scored = brain.rasid_score(brain.DUMMY_ACCEPT)
        self.assertTrue(scored["eligible"], scored)
        self.assertEqual(scored["score"], 100)

    def test_rasid_rejects_offensive_and_unpaid(self):
        scored = brain.rasid_score(brain.DUMMY_REJECT)
        self.assertFalse(scored["eligible"])
        self.assertTrue(any("offensive" in r
                            for r in scored["rejects"]))

    def test_human_platform_rejected(self):
        opp = dict(brain.DUMMY_ACCEPT, agent_allowed=False)
        self.assertFalse(brain.rasid_score(opp)["eligible"])

    def test_draft_bilingual_honest(self):
        scored = brain.rasid_score(brain.DUMMY_ACCEPT)
        draft = brain.saigh_draft(brain.DUMMY_ACCEPT, scored)
        self.assertTrue(draft["bilingual"])
        self.assertIn("لا مراقبة 24/7", draft["body"])
        self.assertEqual(draft["amount_usdc"], 5)

    def test_mizan_accept_and_reject(self):
        scored = brain.rasid_score(brain.DUMMY_ACCEPT)
        draft = brain.saigh_draft(brain.DUMMY_ACCEPT, scored)
        self.assertEqual(
            brain.mizan_judge(brain.DUMMY_ACCEPT, scored, draft)[0],
            "accept")
        bad = brain.rasid_score(brain.DUMMY_REJECT)
        self.assertEqual(
            brain.mizan_judge(brain.DUMMY_REJECT, bad, draft)[0],
            "reject")

    def test_sanad_scan_hash_only(self):
        done = brain.sanad_execute(brain.DUMMY_ACCEPT)
        self.assertEqual(done["verdict"], "FAIL")
        self.assertNotIn("X9f8e7d6c", done["report"])
        self.assertIn("Proven", done["report"])

    def test_rtl_execute(self):
        opp = {"deliverable": "rtl",
               "files": [["a.html", "<html><body>x</body></html>"]]}
        done = brain.sanad_execute(opp)
        self.assertEqual(done["verdict"], "FAIL")
        self.assertEqual(len(done["issues"]), 2)

    def test_proof_cycle_end_to_end(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "work").mkdir()
            # integrity verify reads manifest from real repo default;
            # cycle on tmp root needs manifest present there
            import shutil
            src = Path(brain.ROOT) / "work"
            shutil.copy(src / "integrity_manifest.json",
                        root / "work" / "integrity_manifest.json")
            shutil.copy(src / "defense_ledger.jsonl",
                        root / "work" / "defense_ledger.jsonl")
            shutil.copy(src / "queue.json", root / "work" / "queue.json")
            for rel in json.loads(
                    (src / "integrity_manifest.json").read_text(
                        encoding="utf-8"))["files"]:
                target = root / rel
                target.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy(Path(brain.ROOT) / rel, target)
            cycle = brain.proof_run(root)
            self.assertTrue(cycle["integrity_ok"], cycle)
            self.assertEqual(cycle["summary"],
                             {"intake": 2, "accepted": 1,
                              "rejected": 1, "returned": 0})
            accepted = cycle["processed"][0]
            self.assertTrue(accepted["delivery"]["prepared"])
            self.assertFalse(accepted["delivery"]["sent"])
            log = (root / "work" / "learning_log.jsonl").read_text(
                encoding="utf-8")
            entry = json.loads(log.strip().splitlines()[0])
            for field in K.SELF_DEV["professionalism_from_rejection"]:
                self.assertIn(field, entry)

    def test_advisor_fallback_honest(self):
        status = brain.advisor_status({})
        self.assertEqual(status["groq_teacher"], "no_key")
        self.assertEqual(status["gemini_judge"], "no_key")
        self.assertIn("deterministic", status["fallback"])


if __name__ == "__main__":
    unittest.main()
