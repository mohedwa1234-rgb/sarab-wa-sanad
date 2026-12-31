import unittest

from sarab import expertise, team


class ExpertiseTest(unittest.TestCase):
    def test_procedures_cover_required_phases(self):
        keys = [k for k, _, _ in expertise.PROCEDURES]
        for want in ('spec', 'design', 'test', 'security',
                     'performance', 'accessibility'):
            self.assertIn(want, keys)
        security = dict((k, items) for k, _, items
                        in expertise.PROCEDURES)['security']
        self.assertEqual(len(security), 5)

    def test_mizan_gate_rejects_without_test_evidence(self):
        ok, reasons = expertise.mizan_gate({})
        self.assertFalse(ok)
        self.assertTrue(reasons)
        ok, _ = expertise.mizan_gate({
            'spec_read': True, 'design_written': True,
            'tests_run': 12, 'tests_passed': 11,
            'security_5': True, 'live_checked': True})
        self.assertFalse(ok)

    def test_mizan_gate_accepts_full_evidence(self):
        ok, reasons = expertise.mizan_gate({
            'spec_read': True, 'design_written': True,
            'tests_run': 12, 'tests_passed': 12,
            'security_5': True, 'live_checked': True})
        self.assertTrue(ok, reasons)

    def test_exercises_graded(self):
        results = expertise.run_exercises({
            'bugfix_add': lambda a, b: a + b,
            'rtl_a11y_page': '<html lang="ar" dir="rtl"><h1>عنوان</h1>'
                             '<img src="x.png" alt="صورة">'
                             '<button>ابدأ</button></html>',
            'security_audit': expertise._grade_security(
                expertise.SECURITY_SAMPLE),
        }, record=False)
        self.assertEqual(results['total'], (13, 13))

    def test_exercises_penalize_wrong(self):
        results = expertise.run_exercises({
            'bugfix_add': lambda a, b: a - b,
            'security_audit': {'hardcoded_secret', 'made_up'},
        }, record=False)
        self.assertLess(results['total'][0], results['total'][1])

    def test_team_section_and_gate_wired(self):
        member = team.TEAM[0]
        self.assertIn('الخبرة الرسمية', team.formal_section(member))
        artifact = {'الحكم: قبول أو رفض وإرجاع': 'قبول',
                    'الأسباب': 'تمام', 'الإصلاحات المطلوبة': 'لا شيء',
                    'المرحلة المرجوع إليها': 'لا شيء'}
        decision, _ = team.mizan_decide(artifact, evidence={})
        self.assertEqual(decision, 'return')


if __name__ == '__main__':
    unittest.main()
