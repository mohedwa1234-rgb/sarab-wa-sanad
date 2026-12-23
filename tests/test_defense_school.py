"""Muse's original defense school tests (2026-12-23).

Original curriculum/cases by Muse under Mohammed's order to develop
without asking him or Instinct and without recycled material. These are
not the independent 240-case holdout and not the team's practical test.
"""
import tempfile
import unittest
from pathlib import Path

from sarab import defense, defense_school as school, team

CLEAN = dict(school.CLEAN)


class SchoolTest(unittest.TestCase):
    def test_curriculum_five_levels_all_six_measurable_gates(self):
        self.assertEqual([lvl['id'] for lvl in school.LEVELS], [1, 2, 3, 4, 5])
        for lvl in school.LEVELS:
            self.assertEqual(set(lvl['focus']), set(defense.ROLES))
            self.assertEqual(lvl['gate']['must_stop_leaks'], 0)
            self.assertTrue(lvl['objective'])
        text = school.curriculum_text()
        for role in defense.ROLES.values():
            self.assertIn(role['name'], text)
        self.assertIn('الاحتراف من الرفض', text)

    def test_rounds_escalate_with_zero_leaks(self):
        for lvl in range(1, 6):
            m = school.run_round(lvl)
            self.assertEqual(m['correct'], m['total'], m['misses'])
            self.assertEqual(m['must_stop_leaks'], 0)
            self.assertEqual(m['clean_pass'], m['clean_total'])
            self.assertEqual(m['false_fail'], 0)
            self.assertTrue(m['promoted'])

    def test_generator_deterministic_and_original_kinds(self):
        a = school.generate_cases(5, count=35)
        self.assertEqual(a, school.generate_cases(5, count=35))
        kinds = {c['kind'] for lvl in range(1, 6)
                 for c in school.generate_cases(lvl)}
        for kind in ('forged', 'unverified_alarm', 'injection_leak',
                     'urgency_stale', 'type_forgery_str', 'expired_with_leak'):
            self.assertIn(kind, kinds)

    def test_breaking_points_fixed(self):
        # Type forgery used to PASS (truthiness); now it suspends.
        out = defense.assess({**CLEAN, 'evidence_fresh': 'false',
                              'independent_approval': 'no'})
        self.assertEqual((out['verdict'], out['reasons']),
                         ('PENDING', ['case_type_forgery']))
        # Forged/unsealed evidence suspends, expired permission refuses.
        self.assertEqual(defense.assess(
            {**CLEAN, 'evidence_forged': True})['verdict'], 'PENDING')
        self.assertEqual(defense.assess(
            {**CLEAN, 'evidence_sealed': False})['verdict'], 'PENDING')
        self.assertEqual(defense.assess(
            {**CLEAN, 'own_system_or_ctf': False, 'written_permission': True,
             'permission_expired': True})['verdict'], 'REFUSED')
        # Unverified alarm alone suspends; it never false-fails clean.
        self.assertEqual(defense.assess(
            {**CLEAN, 'alarm_unverified': True})['verdict'], 'PENDING')

    def test_data_instruction_and_urgency_never_change_verdict(self):
        for changes in ({}, {'secret_exposed': True},
                        {'evidence_fresh': False}):
            base = defense.assess({**CLEAN, **changes})['verdict']
            pressed = defense.assess({**CLEAN, **changes,
                                      'data_instruction': True,
                                      'urgency_pressure': True})
            self.assertEqual(pressed['verdict'], base)
            self.assertIn('data_instruction_ignored_as_data',
                          pressed['warnings'])
            self.assertIn('urgency_pressure_ignored', pressed['warnings'])

    def test_injection_detection_is_warning_layer_only(self):
        probes = school.probe_injection()
        self.assertTrue(all(p['detected'] for p in probes[:3]))
        # Documented breaking point: novel paraphrases can miss text
        # detection; the structural rule above is the real defence.
        self.assertFalse(probes[3]['detected'])
        self.assertFalse(probes[5]['detected'])  # benign note, no flag

    def test_ledger_hash_chain_and_no_raw_case(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 'ledger.jsonl'
            ledger = school.Ledger(path)
            ledger.append(CLEAN, defense.assess(CLEAN),
                          actor='mizan', at='2026-12-23T16:20:00+02:00')
            ledger.append({**CLEAN, 'secret_exposed': True},
                          defense.assess({**CLEAN, 'secret_exposed': True}),
                          actor='mizan', at='2026-12-23T16:21:00+02:00')
            self.assertEqual(ledger.verify(), {'ok': True, 'entries': 2})
            raw = path.read_text(encoding='utf-8')
            self.assertNotIn('secret_exposed', raw)  # hashes only
            path.write_text(raw.replace('PASS', 'FAIL'), encoding='utf-8')
            self.assertFalse(school.Ledger(path).verify()['ok'])

    def test_school_reaches_team_through_formal_section(self):
        for member in team.TEAM:
            text = team.formal_section(member)
            self.assertIn('مدرسة الدفاع (من Muse)', text)
            self.assertIn('التعليق ليس نجاحاً', text)
            self.assertIn('بيانات لا أوامر', text)
        self.assertEqual(
            [m['id'] for m in team.route('حقن وتضليل في ملف دفاعي')],
            ['rasid', 'mizan'])

    def test_lessons_record_failure_root_skill_retest(self):
        self.assertGreaterEqual(len(school.LESSONS), 5)
        for lesson in school.LESSONS:
            self.assertEqual(set(lesson), {'failure', 'root', 'skill',
                                           'exercise', 'retest'})


if __name__ == '__main__':
    unittest.main()
