import json
import tempfile
import unittest
from datetime import date
from pathlib import Path

from sarab import brain, prospecting as P, quality as Q


def draft(company="مصنع", signal="expansion", offer="security",
          host="x.ps"):
    return {"company": company, "host": host, "signal": signal,
            "offer": offer, "body": "نص", "sent": False,
            "evidence": "دليل", "evidence_url": "https://x.ps/",
            "email": "info@x.ps", "email_source": "https://x.ps/",
            "score": 80}


EMAIL = {"email": "info@x.ps", "source_url": "https://x.ps/"}


class QualityRulesTest(unittest.TestCase):
    def test_seven_rules_present(self):
        self.assertEqual(len(Q.RULES), 7)
        self.assertEqual(Q.RULES[6][0], "fierce_critic")

    def test_unknown_explicit_not_guessed(self):
        u = Q.unknown("budget never guessed")
        self.assertTrue(Q.is_unknown(u))
        self.assertIsNone(u["value"])
        self.assertIn("معرفش", u["label"])

    def test_fact_needs_link_and_date_expectation_labeled(self):
        with self.assertRaises(ValueError):
            Q.claim("رقم بلا دليل", kind="fact")
        fact = Q.claim("فرع جديد", kind="fact",
                       evidence_url="https://x.ps/news",
                       on="2026-12-24")
        self.assertEqual(fact["kind"], "fact")
        exp = Q.claim("ممكن يردوا", kind="expectation")
        self.assertEqual(exp["kind"], "expectation")

    def test_brief_no_filler_max_three_reasons(self):
        text = Q.brief("الخلاصة بسطر", ["أ", "ب", "ج", "د"],
                       "اعمل كذا")
        self.assertEqual(text.count("\n- "), 3)
        self.assertIn("الترشيح: اعمل كذا", text)

    def test_plain_explanation_daily_analogy(self):
        self.assertIn("قفل", Q.plain("insecure_http"))
        self.assertIn("معرفش", Q.plain("nonexistent-term"))

    def test_self_correction_fixes_before_judge(self):
        signals = [{"kind": "expansion",
                    "evidence": "مقتطف خام طويل من موقع الشركة "
                                "لا يجب أن يظهر بالرسالة أبداً",
                    "evidence_url": "https://x.ps/"}]
        bad = draft()
        bad["body"] = ("مرحباً " + signals[0]["evidence"]
                       + " في 3 صفحة مفحوصة "
                       + P.OFFER_CLOSINGS["website"])
        fixed, fixes = Q.self_correct_draft(
            bad, signals, P.OFFER_CLOSINGS)
        self.assertNotIn(signals[0]["evidence"], fixed["body"])
        self.assertNotIn("صفحة مفحوصة", fixed["body"])
        self.assertIn(P.OFFER_CLOSINGS["security"], fixed["body"])
        self.assertEqual(len(fixes), 3)

    def test_fierce_critic_three_objections_strong(self):
        critic = Q.fierce_critic({"name": "مصنع", "host": "x.ps"},
                                 [], EMAIL, draft())
        self.assertEqual(len(critic["objections"]), 3)
        self.assertEqual(critic["tier"], "strong")
        self.assertFalse(critic["fatal"])

    def test_fierce_critic_http_alone_is_weak(self):
        critic = Q.fierce_critic(
            {"name": "شركة", "host": "x.ps"}, [], EMAIL,
            draft(signal="insecure_http"))
        self.assertEqual(critic["tier"], "weak")
        self.assertIn("https", critic["objections"][0]["objection"])

    def test_fierce_critic_adham_lesson_fatal(self):
        critic = Q.fierce_critic(
            {"name": "ADHAM Inc.", "host": "adham.ps"}, [], EMAIL,
            draft(company="ADHAM Inc.", signal="online_sales_gap",
                  offer="website", host="adham.ps"),
            profile={"is_tech": True, "public_sales": False})
        self.assertEqual(critic["tier"], "reject")
        self.assertTrue(critic["fatal"])

    def test_fierce_critic_enterprise_gap_fatal(self):
        critic = Q.fierce_critic(
            {"name": "الشركة العمانية لإنتاج الذخائر",
             "host": "ompc.om"}, [], EMAIL,
            draft(company="الشركة العمانية لإنتاج الذخائر",
                  signal="online_sales_gap", offer="website",
                  host="ompc.om"),
            profile={"is_tech": False, "public_sales": True})
        self.assertEqual(critic["tier"], "reject")

    def test_rescreen_splits_strong_weak_fallen(self):
        report = {"drafts": [
            draft(),
            draft(company="شركة http", signal="insecure_http",
                  host="y.ps"),
            draft(company="بروة العقارية",
                  signal="online_sales_gap", offer="website",
                  host="barwa.com.qa")],
            "results": [
                {"host": "x.ps", "profile": {}},
                {"host": "y.ps", "profile": {}},
                {"host": "barwa.com.qa",
                 "profile": {"public_sales": True}}]}
        screened = P.rescreen_drafts(report)
        self.assertEqual(len(screened["strong"]), 1)
        self.assertEqual(len(screened["weak"]), 1)
        self.assertEqual(len(screened["fallen"]), 1)
        self.assertTrue(screened["fallen"][0]["fall_reason"])


class AutonomousProspectingTest(unittest.TestCase):
    def test_due_logic_weekly_or_low_strong(self):
        today = date(2026, 12, 24)
        self.assertTrue(P.prospecting_due({}, today)[0])
        self.assertFalse(P.prospecting_due(
            {"last_run": "2026-12-23", "strong": 9}, today)[0])
        self.assertTrue(P.prospecting_due(
            {"last_run": "2026-12-23", "strong": 2}, today)[0])
        self.assertTrue(P.prospecting_due(
            {"last_run": "2026-12-16", "strong": 9}, today)[0])
        # Same day never reruns: no hammering company sites.
        self.assertFalse(P.prospecting_due(
            {"last_run": "2026-12-24", "strong": 0}, today)[0])

    def test_maybe_run_writes_state_and_never_sends(self):
        calls = []

        def runner():
            calls.append(1)
            return {"drafts": [draft()], "quality_brief": "خلاصة"}

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            first = P.maybe_run_autonomous(
                root, today=date(2026, 12, 24), runner=runner)
            second = P.maybe_run_autonomous(
                root, today=date(2026, 12, 24), runner=runner)
            state = json.loads((root / "work"
                                / "prospecting_state.json")
                               .read_text(encoding="utf-8"))
        self.assertTrue(first["ran"])
        self.assertFalse(second["ran"])
        self.assertEqual(len(calls), 1)
        self.assertEqual(first["sent"], 0)
        self.assertEqual(state["strong"], 1)

    def test_brain_cycle_calls_autonomous_prospecting(self):
        calls = []

        def runner():
            calls.append(1)
            return {"drafts": [draft()], "quality_brief": "خلاصة"}

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "work").mkdir()
            import shutil
            src = Path(brain.ROOT) / "work"
            for name in ("integrity_manifest.json",
                         "defense_ledger.jsonl", "queue.json"):
                shutil.copy(src / name, root / "work" / name)
            for rel in json.loads(
                    (src / "integrity_manifest.json").read_text(
                        encoding="utf-8"))["files"]:
                target = root / rel
                target.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy(Path(brain.ROOT) / rel, target)
            cycle = brain.run_cycle(
                root, opportunities=[], env={}, write=False,
                prospecting_runner=runner)
        self.assertEqual(len(calls), 1)
        self.assertTrue(cycle["autonomous_prospecting"]["ran"])
        self.assertEqual(cycle["autonomous_prospecting"]["sent"], 0)
        self.assertIn("أُرسل 0", cycle["quality_brief"])


if __name__ == "__main__":
    unittest.main()
