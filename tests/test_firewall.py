import json
import unittest

from sarab import firewall as fw
from sarab import live_defense as ld


class RuleGeneratorTests(unittest.TestCase):
    def test_profiles_tune_sensitive_paths_and_limits(self):
        shop = fw.generate_rules('shop', 'block')
        api = fw.generate_rules('api', 'block')
        shop_expr = ' '.join(r['expression']
                             for r in shop['custom_rules'])
        self.assertIn('/checkout', shop_expr)
        self.assertIn('/login', shop_expr)
        api_limits = {r['name']: r['requests_per_period']
                      for r in api['rate_limiting_rules']}
        shop_limits = {r['name']: r['requests_per_period']
                       for r in shop['rate_limiting_rules']}
        self.assertGreater(api_limits['sarab-api-flood-limit'],
                           shop_limits['sarab-api-flood-limit'])
        self.assertLessEqual(shop_limits['sarab-login-guessing-limit'],
                             10)

    def test_monitor_mode_only_logs_then_block_enforces(self):
        monitor = fw.generate_rules('company', 'monitor')
        actions = {r['action'] for r in monitor['custom_rules']}
        self.assertEqual(actions, {'log'})
        self.assertTrue(all(r['action'] == 'log'
                            for r in monitor['rate_limiting_rules']))
        block = fw.generate_rules('company', 'block')
        block_actions = {r['name']: r['action']
                         for r in block['custom_rules']}
        self.assertEqual(block_actions['sarab-forbidden-paths'],
                         'block')
        self.assertEqual(
            block_actions['sarab-sensitive-paths-challenge'],
            'managed_challenge')

    def test_allowlist_first_and_validated(self):
        rules = fw.generate_rules(
            'company', 'block', allowlist_ips=['203.0.113.7/32'],
            allowlist_paths=['/health'])
        first = rules['custom_rules'][0]
        self.assertEqual(first['name'], 'sarab-allowlist-first')
        self.assertEqual(first['action'], 'skip')
        self.assertIn('203.0.113.7/32', first['expression'])
        with self.assertRaises(ValueError):
            fw.generate_rules('company', 'block',
                              allowlist_ips=['not-an-ip'])
        with self.assertRaises(ValueError):
            fw.generate_rules('company', 'block',
                              allowlist_paths=['bad"path'])
        with self.assertRaises(ValueError):
            fw.generate_rules('nope')
        with self.assertRaises(ValueError):
            fw.generate_rules('company', 'destroy')

    def test_rules_json_importable_and_terraform(self):
        rules = fw.generate_rules('shop', 'block')
        json.dumps(rules)  # must serialize for import
        self.assertTrue(rules['api_instructions'])
        tf = fw.terraform_snippet('shop', 'block')
        self.assertIn('cloudflare_ruleset', tf)
        self.assertIn('http_request_firewall_custom', tf)
        self.assertIn('sarab-forbidden-paths', tf)


class AuditTests(unittest.TestCase):
    FULL = {'proxied': True, 'origin_hidden': True,
            'ssl_mode': 'full_strict', 'always_https': True,
            'headers': {'Strict-Transport-Security': 'max-age=1',
                        'Content-Security-Policy': "default-src 'self'",
                        'X-Content-Type-Options': 'nosniff'},
            'waf_rules_active': True, 'dnssec': True}

    def test_full_config_scores_100_no_gaps(self):
        result = fw.audit_config(dict(self.FULL))
        self.assertEqual(result['score'], 100)
        self.assertEqual(result['gaps'], [])
        self.assertEqual(result['grade'], 'strong')

    def test_empty_config_exposed_with_bilingual_gaps(self):
        result = fw.audit_config({})
        self.assertEqual(result['score'], 0)
        self.assertEqual(result['grade'], 'exposed')
        self.assertEqual(result['gaps'][0]['weight'], 20)
        text = fw.audit_bilingual(result, 'client.example')
        self.assertIn('تدقيق جدار الحماية', text)
        self.assertIn('firewall audit', text)
        for gap in result['gaps']:
            self.assertTrue(gap['gap_ar'] and gap['gap_en'])
            self.assertTrue(gap['fix_ar'] and gap['fix_en'])

    def test_partial_and_bad_input(self):
        result = fw.audit_config({'proxied': True,
                                  'ssl_mode': 'flexible'})
        self.assertEqual(result['score'], 20)
        self.assertIn('ssl_strict',
                      [g['check'] for g in result['gaps']])
        with self.assertRaises(ValueError):
            fw.audit_config('not-a-dict')


class GuideTests(unittest.TestCase):
    def test_guide_arabic_then_english_with_rollback(self):
        guide = fw.install_guide('client-shop.example.com', 'shop')
        self.assertLess(guide.index('دليل تركيب'),
                        guide.index('install guide'))
        for needle in ('خوادم الأسماء', 'أخفوا الأصل', 'التراجع الآمن',
                       'nameservers', 'Hide the origin',
                       'Safe rollback', 'Cloudflare'):
            self.assertIn(needle, guide)
        with self.assertRaises(ValueError):
            fw.install_guide('bad domain; rm')


class AlertLinkTests(unittest.TestCase):
    def test_block_on_sensitive_path_critical_ip_hash_only(self):
        alert = fw.firewall_event_to_alert(
            {'action': 'block', 'domain': 'client.example',
             'path': '/login', 'rule': 'sarab-login-guessing-limit',
             'ip': '198.51.100.9'}, now=1)
        self.assertEqual(alert['severity'], 'critical')
        self.assertEqual(alert['type'], 'firewall_attack')
        self.assertNotIn('198.51.100.9', str(alert))
        text = ld.alert_bilingual(alert)
        self.assertIn('تنبيه دفاع لحظي', text)
        self.assertIn('live defense alert', text)
        sealed = ld.seal_evidence(alert)
        self.assertTrue(ld.verify_chain([sealed]))

    def test_allowed_and_malformed_stay_quiet(self):
        alert = fw.firewall_event_to_alert(
            {'action': 'allow', 'path': '/'}, now=1)
        self.assertEqual(alert['severity'], 'info')
        self.assertIsNone(fw.firewall_event_to_alert({'action': 'x'}))
        self.assertIsNone(fw.firewall_event_to_alert('nope'))

    def test_burst_escalates(self):
        events = [{'action': 'block', 'domain': 'client.example',
                   'path': '/', 'rule': 'flood',
                   'ip': f'198.51.100.{i % 250}'}
                  for i in range(60)]
        summary = fw.summarize_events(events, burst_threshold=50,
                                      now=1)
        self.assertEqual(summary['counts']['block'], 60)
        self.assertEqual(summary['burst_alert']['severity'],
                         'critical')
        quiet = fw.summarize_events(events[:3], burst_threshold=50)
        self.assertIsNone(quiet['burst_alert'])


if __name__ == '__main__':
    unittest.main()
