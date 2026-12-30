import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from sarab.defense_checklist import (  # noqa: E402
    CHECKLIST, Consent, Finding, checklist_ids,
    contains_sensitive_data, evaluate_report_gate, get_class,
    require_consent,
)

TARGET = "client.example.com"
CONSENT = Consent(granted=True, scope=(TARGET,), method="click",
                  granted_at="2026-12-28")


def good_finding(**over):
    base = dict(
        class_id="xss", target=TARGET, title="مخرجات غير مهرّبة",
        evidence_ref="templates/profile.html:42 + test record T-1",
        evidence_reproducible=True,
        impact_ar="تنفيذ سكربت بمتصفح زائر مسجل على صفحة البروفايل",
        severity="high", theoretical_only=False,
        fix_ar="تهريب سياقي تلقائي وإلغاء الإخراج الخام",
        report_text="بصمة الدليل فقط، بلا أي قيمة سرية.",
        mizan_approved=True)
    base.update(over)
    return Finding(**base)


class ChecklistTest(unittest.TestCase):
    def test_24_classes_unique(self):
        ids = checklist_ids()
        self.assertEqual(len(ids), 24)
        self.assertEqual(len(set(ids)), 24)

    def test_every_class_complete(self):
        for row in CHECKLIST:
            entry = get_class(row[0])
            for key in ("name_ar", "name_en", "defensive_check_ar",
                        "evidence_required_ar", "fix_ar"):
                self.assertTrue(entry[key].strip(), (row[0], key))

    def test_core_classes_present(self):
        for cid in ("xss", "sql_injection", "ssrf",
                    "broken_access_control", "oauth", "jwt",
                    "file_upload", "secrets_exposure"):
            self.assertIsNotNone(get_class(cid), cid)

    def test_unknown_class(self):
        self.assertIsNone(get_class("not_a_class"))


class ConsentGateTest(unittest.TestCase):
    def test_valid_consent_passes(self):
        self.assertTrue(require_consent(CONSENT, TARGET))

    def test_no_consent_raises(self):
        with self.assertRaises(PermissionError):
            require_consent(None, TARGET)
        with self.assertRaises(PermissionError):
            require_consent(Consent(granted=False, scope=(TARGET,),
                                    method="click"), TARGET)

    def test_undocumented_method_raises(self):
        with self.assertRaises(PermissionError):
            require_consent(Consent(granted=True, scope=(TARGET,),
                                    method="verbal"), TARGET)

    def test_out_of_scope_raises(self):
        with self.assertRaises(PermissionError):
            require_consent(CONSENT, "other.example.com")


class ReportGateTest(unittest.TestCase):
    def test_good_finding_approved(self):
        verdict = evaluate_report_gate(good_finding(), CONSENT)
        self.assertTrue(verdict["approved"], verdict)
        self.assertEqual(verdict["failures"], [])

    def test_rejects_without_consent(self):
        verdict = evaluate_report_gate(good_finding(), None)
        self.assertFalse(verdict["approved"])

    def test_rejects_out_of_scope(self):
        verdict = evaluate_report_gate(
            good_finding(target="other.example.com"), CONSENT)
        self.assertFalse(verdict["approved"])

    def test_rejects_without_evidence(self):
        for over in (dict(evidence_ref=""),
                     dict(evidence_reproducible=False)):
            verdict = evaluate_report_gate(good_finding(**over), CONSENT)
            self.assertFalse(verdict["approved"], over)

    def test_rejects_theoretical_impact(self):
        for over in (dict(theoretical_only=True), dict(impact_ar=""),
                     dict(severity=""), dict(severity="huge")):
            verdict = evaluate_report_gate(good_finding(**over), CONSENT)
            self.assertFalse(verdict["approved"], over)

    def test_rejects_sensitive_data_in_report(self):
        verdict = evaluate_report_gate(
            good_finding(report_text="api_key = abcdefgh12345678"),
            CONSENT)
        self.assertFalse(verdict["approved"])

    def test_rejects_without_fix(self):
        verdict = evaluate_report_gate(good_finding(fix_ar=""), CONSENT)
        self.assertFalse(verdict["approved"])

    def test_rejects_without_mizan(self):
        verdict = evaluate_report_gate(
            good_finding(mizan_approved=False), CONSENT)
        self.assertFalse(verdict["approved"])

    def test_rejects_unknown_class(self):
        verdict = evaluate_report_gate(
            good_finding(class_id="zero_day_magic"), CONSENT)
        self.assertFalse(verdict["approved"])

    def test_sensitive_scanner(self):
        # Built dynamically so this fixture is not a literal key header
        # in the repo (the instant scanner rightly blocks those).
        fake_header = "-----BEGIN RSA " + "PRIVATE" + " KEY-----"
        self.assertTrue(contains_sensitive_data(fake_header))
        self.assertFalse(contains_sensitive_data(
            "بصمة السر: sha256:9f2c… فقط"))


if __name__ == "__main__":
    unittest.main()
