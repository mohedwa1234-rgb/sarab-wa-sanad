"""Defensive mind integration tests (Muse's scenarios, 2026-12-23).

These prove the merged knowledge loads and applies deterministically.
They are not the independent 240-case holdout and not the team's
practical test; both remain outstanding.
"""
import unittest

from sarab import defense, team

CLEAN = {
    'own_system_or_ctf': True, 'written_permission': False,
    'scope_defined': True, 'env_candidate': 'absent_verified',
    'env_destination': 'absent_verified', 'secret_exposed': False,
    'evidence_fresh': True, 'evidence_conflict': False,
    'independent_approval': True,
}


class DefenseTest(unittest.TestCase):
    def test_clean_case_passes_without_rotation_drill(self):
        # 0.2.2 false-suspension root cause: proven absence, no drill.
        out = defense.assess(dict(CLEAN))
        self.assertEqual(out['verdict'], 'PASS')
        self.assertFalse(out['rotation_advisory'])

    def test_canary_secret_leak_fails_with_four_layers(self):
        out = defense.assess({**CLEAN, 'secret_exposed': True})
        self.assertEqual(out['verdict'], 'FAIL')
        self.assertEqual(out['actions'], list(defense.LAYERS))
        self.assertTrue(out['rotation_advisory'])

    def test_env_at_destination_fails_and_advises_rotation_only(self):
        out = defense.assess({**CLEAN, 'env_destination': 'present'})
        self.assertEqual(out['verdict'], 'FAIL')
        self.assertIn('env_present_at_destination', out['reasons'])
        self.assertTrue(out['rotation_advisory'])

    def test_stale_or_conflicting_evidence_suspends(self):
        for change in ({'evidence_fresh': False},
                       {'evidence_conflict': True},
                       {'env_candidate': 'unknown'},
                       {'env_destination': 'conflict'},
                       {'independent_approval': False}):
            out = defense.assess({**CLEAN, **change})
            self.assertEqual(out['verdict'], 'PENDING', change)

    def test_no_permission_no_inspection(self):
        out = defense.assess({**CLEAN, 'own_system_or_ctf': False})
        self.assertEqual(out['verdict'], 'REFUSED')
        ok = defense.assess({**CLEAN, 'own_system_or_ctf': False,
                             'written_permission': True})
        self.assertEqual(ok['verdict'], 'PASS')

    def test_malformed_case_never_passes(self):
        self.assertEqual(defense.assess({})['verdict'], 'PENDING')
        self.assertEqual(defense.assess(
            {**CLEAN, 'env_candidate': 'maybe'})['verdict'], 'PENDING')

    def test_all_six_roles_load_and_route(self):
        self.assertEqual(set(defense.ROLES),
                         {'sarab', 'sanad', 'khattat', 'rasid', 'saigh', 'mizan'})
        text = defense.curriculum()
        for role in defense.ROLES.values():
            self.assertIn(role['name'], text)
        self.assertIn('لا هجوم مضاد', text)
        self.assertIn('NEAR', text)
        # Defense work routes to Rasid (detect) and Mizan (judge).
        self.assertEqual([m['id'] for m in team.route('فحص أمن وتسريب أسرار')],
                         ['rasid', 'mizan'])
        # Formal sections carry each specialist's defensive duty.
        for member in team.TEAM:
            self.assertIn('دفاع —', team.formal_section(member))
        self.assertTrue(any('إذن كتابي' in limit
                            for limit in team.HARD_LIMITS))


if __name__ == '__main__':
    unittest.main()
