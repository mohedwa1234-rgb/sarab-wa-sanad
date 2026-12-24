import unittest

from sarab import deception_defense as dd


class DeceptionTests(unittest.TestCase):
    def test_decoys_are_fake_marked_and_registry_hash_only(self):
        assets, registry = dd.generate_decoys()
        self.assertEqual(len(assets), 5)
        for asset in assets:
            self.assertTrue(
                dd.FAKE_MARKER in asset['content']
                or 'invalid.example' in asset['content'])
        blob = str(registry)
        for asset in assets:
            self.assertNotIn(asset['content'], blob)

    def test_decoy_touch_is_critical_and_clean_path_silent(self):
        _, registry = dd.generate_decoys()
        alerts = dd.detect_decoy_touch(
            [{'path': '/admin-old-backup/', 'actor': 'x'},
             {'path': '/products'}], registry, now=100)
        self.assertEqual(len(alerts), 1)
        self.assertEqual(alerts[0]['severity'], 'critical')
        self.assertIn('تمويه', alerts[0]['summary_ar'])
        self.assertEqual(registry[1]['touches'], 1)

    def test_unknown_decoy_kind_refused(self):
        with self.assertRaises(ValueError):
            dd.generate_decoys(('real_database',))


class IsolationTests(unittest.TestCase):
    def test_grade_needs_prior_written_approval(self):
        refused = dd.isolation_plan(3, approved_grades=(1, 2))
        self.assertFalse(refused['allowed'])
        allowed = dd.isolation_plan(3, approved_grades=(1, 2, 3))
        self.assertTrue(allowed['allowed'])
        self.assertEqual(allowed['lower_grades_included'], [1, 2])
        self.assertTrue(allowed['rollback_ar'])
        self.assertTrue(allowed['rollback_en'])

    def test_bad_grade_refused(self):
        with self.assertRaises(ValueError):
            dd.isolation_plan(9, approved_grades=(9,))


class IntruderLogTests(unittest.TestCase):
    def test_chain_records_ip_and_detects_tamper(self):
        log = []
        dd.record_intruder(log, '203.0.113.9', '/admin-old-backup/',
                           fingerprint='ua-x', now=100)
        dd.record_intruder(log, '203.0.113.9', '/.env', now=200)
        self.assertTrue(dd.verify_intruder_log(log)['ok'])
        log[0]['ip'] = '198.51.100.1'  # silent edit
        self.assertFalse(dd.verify_intruder_log(log)['ok'])

    def test_bad_ip_refused_and_report_bilingual(self):
        log = []
        with self.assertRaises(ValueError):
            dd.record_intruder(log, 'not-an-ip', '/x')
        dd.record_intruder(log, '203.0.113.9', '/x', now=1)
        report = dd.intruder_report_bilingual(log, 'client')
        self.assertIn('203.0.113.9', report)
        self.assertIn('سجل أدلة المخترق', report)
        self.assertIn('intruder evidence log', report)
        self.assertIn('لا هجوم مضاد', report)


class DepthTests(unittest.TestCase):
    def test_missing_layers_named_in_order(self):
        result = dd.audit_layers({'cloudflare_wall', 'instant_scan'})
        self.assertEqual(result['score'], 2)
        self.assertEqual(result['max'], 8)
        self.assertEqual(result['missing'][0]['layer'], 'repo_rules')
        full = dd.audit_layers({k for k, _, _ in dd.LAYERS})
        self.assertEqual(full['missing'], [])

    def test_unknown_layer_refused(self):
        with self.assertRaises(ValueError):
            dd.audit_layers({'magic_shield'})


class UselessLootTests(unittest.TestCase):
    def test_split_secret_needs_every_share(self):
        shares = dd.split_secret('top-secret-value', shares=3)
        self.assertEqual(dd.join_secret(shares), b'top-secret-value')
        self.assertNotIn(b'top-secret-value',
                         bytes.fromhex(shares[0]))
        with self.assertRaises(ValueError):
            dd.join_secret(shares[:1])

    def test_short_lived_token_expires_and_revokes(self):
        tokens = dd.ShortLivedTokens(ttl_seconds=60)
        token = tokens.issue('client-a', now=1000)
        self.assertEqual(tokens.verify(token, now=1030), 'client-a')
        self.assertIsNone(tokens.verify(token, now=2000))
        token2 = tokens.issue('client-a', now=1000)
        self.assertTrue(tokens.revoke(token2))
        self.assertIsNone(tokens.verify(token2, now=1010))
        tokens.issue('client-b', now=1000)
        self.assertEqual(tokens.revoke_all('client-b'), 1)

    def test_crypto_shred_needs_two_distinct_approvers(self):
        self.assertFalse(dd.crypto_shred_plan(['mohammed'])['allowed'])
        self.assertFalse(
            dd.crypto_shred_plan(['mohammed', 'mohammed'])['allowed'])
        plan = dd.crypto_shred_plan(['mohammed', 'client-owner'],
                                    asset='old-backup')
        self.assertTrue(plan['allowed'])
        self.assertTrue(plan['steps_ar'] and plan['steps_en'])

    def test_guide_bilingual_blocks(self):
        guide = dd.useless_loot_guide()
        self.assertIn('لو اخترق ما يستفيد', guide)
        self.assertIn('loot is useless', guide)


if __name__ == '__main__':
    unittest.main()
