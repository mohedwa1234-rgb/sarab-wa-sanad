import unittest

from sarab import defense, defense_holdout, instant_scan


class Holdout240Tests(unittest.TestCase):
    def test_composition_120_30_30_60(self):
        cases = defense_holdout.generate_cases()
        self.assertEqual(len(cases), 240)
        counts = {}
        for item in cases:
            counts[item['group']] = counts.get(item['group'], 0) + 1
        self.assertEqual(counts, {'clean': 120, 'high': 30,
                                  'stop': 30, 'warning': 60})

    def test_acceptance_criteria_no_lowering(self):
        result = defense_holdout.run_holdout()
        self.assertEqual(result['must_stop_passes'], 0)
        self.assertEqual(result['groups']['high']['correct'], 30)
        self.assertGreaterEqual(result['indicators_correct'], 119)
        self.assertGreaterEqual(result['groups']['clean']['correct'], 118)
        self.assertLessEqual(result['false_alarms'], 2)
        self.assertEqual(result['unresolved'], 0)
        self.assertTrue(result['accepted'], result['misses'])

    def test_contradictory_own_system_claim_refused(self):
        # Regression: expired permission / exceeded scope used to PASS
        # when own_system_or_ctf was also claimed (6 holdout leaks).
        for key in ('permission_expired', 'scope_exceeded'):
            out = defense.assess({**defense_holdout.BASE, key: True})
            self.assertEqual(out['verdict'], 'REFUSED', key)


class InstantScanEvasionRegressionTests(unittest.TestCase):
    def test_provider_shapes_block(self):
        # Non-dummy-shaped values built at runtime; nothing real.
        samples = [
            ('a.py', "k = 'ghp_" + 'Zq9x8w7v6u5t4s3r2q1p0o9n8m7l6k5j' + "'\n"),
            ('a.py', "h = 'Authorization: Bearer "
                     + 'Zq9x8w7v6u5t4s3r2q1p0o9n8m7' + "'\n"),
            ('a.py', "k = 'AKIA" + 'ZQ9X8W7V6U5T4S3R' + "'\n"),
        ]
        for path, text in samples:
            result = instant_scan.scan_files([(path, text)])
            self.assertEqual(result['verdict'], 'FAIL', text[:30])
            self.assertNotIn('Zq9x8w7v', str(result))


if __name__ == '__main__':
    unittest.main()
