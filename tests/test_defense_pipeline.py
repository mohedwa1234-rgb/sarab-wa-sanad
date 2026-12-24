import unittest

from sarab import deception_defense as dd
from sarab import live_defense as ld
from sarab.defense_pipeline import run_pipeline


def full_bundle(approved=(1, 2, 3)):
    _, decoy_registry = dd.generate_decoys()
    return {
        'client': 'client-co',
        'diff_files': [('app.py',
                        'API_KEY = "sk-' + 'live-9f8e7d6c5b4a3210fedcba98"\n')],
        'github_events': [('member', {
            'action': 'added', 'member': {'login': 'x'},
            'repository': {'full_name': 'client-co/repo'}})],
        'firewall_events': [{'action': 'block', 'path': '/.env',
                             'ip': '203.0.113.9'}],
        'decoy_events': [{'path': '/admin-old-backup/',
                          'ip': '203.0.113.9'}],
        'decoy_registry': decoy_registry,
        'approved_isolation_grades': approved,
        'installed_layers': ['cloudflare_wall', 'instant_scan',
                             'deception'],
    }


class PipelineTests(unittest.TestCase):
    def test_full_client_event_end_to_end(self):
        r = run_pipeline(full_bundle(), now=1000)
        severities = [a['severity'] for a in r['alerts']]
        self.assertIn('critical', severities)
        self.assertEqual(r['scan']['verdict'], 'FAIL')
        self.assertEqual(len(r['intruder_log']), 2)
        self.assertTrue(r['intruder_chain_ok'])
        self.assertEqual(r['intruder_log'][0]['ip'], '203.0.113.9')
        self.assertEqual(r['isolation']['grade'], 3)
        self.assertTrue(r['isolation']['allowed'])
        self.assertEqual(r['layers']['score'], 3)
        self.assertTrue(ld.verify_chain(r['sealed_alerts']))
        self.assertIn('تنبيه', r['report_ar'])
        self.assertIn('alert', r['report_en'])

    def test_isolation_waits_without_approval(self):
        r = run_pipeline(full_bundle(approved=()), now=1000)
        self.assertEqual(r['isolation']['grade'], 3)
        self.assertFalse(r['isolation']['allowed'])

    def test_quiet_bundle_no_alerts(self):
        r = run_pipeline({'client': 'c'}, now=1000)
        self.assertEqual(r['alerts'], [])
        self.assertEqual(r['isolation']['grade'], 0)
        self.assertTrue(r['intruder_chain_ok'])


if __name__ == '__main__':
    unittest.main()
