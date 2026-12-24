import unittest

from sarab import live_defense as ld


def payload(action=None, **extra):
    p = {'repository': {'full_name': 'client/repo'},
         'sender': {'login': 'someone'}}
    if action:
        p['action'] = action
    p.update(extra)
    return p


class EventClassificationTests(unittest.TestCase):
    def test_sensitive_events_classified_with_severity(self):
        cases = [
            ('secret_scanning_alert', 'created', 'critical'),
            ('deploy_key', 'created', 'high'),
            ('member', 'added', 'high'),
            ('member', 'edited', 'high'),
            ('branch_protection_rule', 'deleted', 'critical'),
            ('repository', 'publicized', 'critical'),
            ('repository', 'transferred', 'critical'),
            ('installation', 'created', 'high'),
        ]
        for event, action, severity in cases:
            alert = ld.classify_event(event, payload(action), now=1)
            self.assertIsNotNone(alert, (event, action))
            self.assertEqual(alert['severity'], severity, (event, action))
            self.assertTrue(alert['playbook']['ar'])
            self.assertTrue(alert['playbook']['en'])

    def test_push_and_force_push(self):
        normal = ld.classify_event('push', payload(forced=False), now=1)
        forced = ld.classify_event('push', payload(forced=True), now=1)
        self.assertEqual(normal['severity'], 'low')
        self.assertEqual(forced['severity'], 'high')

    def test_pull_request_merged_vs_opened(self):
        opened = ld.classify_event(
            'pull_request', payload('opened', pull_request={}), now=1)
        merged = ld.classify_event(
            'pull_request',
            payload('closed', pull_request={'merged': True}), now=1)
        self.assertEqual(opened['severity'], 'low')
        self.assertEqual(merged['severity'], 'medium')

    def test_unknown_event_is_silent_not_noise(self):
        self.assertIsNone(ld.classify_event('star', payload('created')))
        self.assertIsNone(ld.classify_event('push', 'not-a-dict'))
        self.assertIsNone(ld.classify_event('', payload()))

    def test_payload_value_never_stored_only_hash(self):
        secretish = 'value-that-must-not-appear-123456'
        alert = ld.classify_event(
            'deploy_key', payload('created', key={'key': secretish}),
            now=1)
        self.assertNotIn(secretish, str(alert))
        self.assertEqual(len(alert['evidence_sha256']), 16)

    def test_alert_bilingual_separate_blocks(self):
        alert = ld.classify_event('member', payload('added'), now=1)
        text = ld.alert_bilingual(alert)
        self.assertIn('تنبيه دفاع لحظي', text)
        self.assertIn('live defense alert', text)
        self.assertIn('خطوات الاستجابة', text)
        self.assertIn('Response steps', text)
        for line in text.splitlines():
            has_ar = any('\u0600' <= c <= '\u06ff' for c in line)
            has_en_word = 'Response' in line or 'Repository' in line
            self.assertFalse(has_ar and has_en_word, line)


class CanaryTests(unittest.TestCase):
    def test_canary_clearly_marked_and_unique(self):
        a, b = ld.generate_canary(), ld.generate_canary()
        self.assertTrue(a.startswith('SARAB-CANARY-TRAP-NOT-A-REAL-SECRET-'))
        self.assertNotEqual(a, b)

    def test_registry_is_hash_only(self):
        registry = []
        token = ld.generate_canary()
        entry = ld.register_canary(registry, token, 'repo/.env.trap',
                                   label='env-trap', now=1)
        self.assertNotIn(token, str(registry))
        self.assertEqual(len(entry['token_sha256']), 64)

    def test_register_rejects_real_looking_secret_and_duplicates(self):
        registry = []
        with self.assertRaises(ValueError):
            ld.register_canary(registry, 'sk-live-real-looking', 'x')
        token = ld.generate_canary()
        ld.register_canary(registry, token, 'x', now=1)
        with self.assertRaises(ValueError):
            ld.register_canary(registry, token, 'y', now=2)

    def test_touch_in_diff_alerts_without_value(self):
        registry = []
        token = ld.generate_canary()
        ld.register_canary(registry, token, 'repo/config.trap',
                           label='config', now=1)
        alerts = ld.detect_canary_touch(
            [('client/repo', f'copied key: {token}\n')], registry, now=2)
        self.assertEqual(len(alerts), 1)
        self.assertEqual(alerts[0]['severity'], 'critical')
        self.assertNotIn(token, str(alerts))
        self.assertEqual(registry[0]['touches'], 1)

    def test_unregistered_canary_and_clean_text_are_silent(self):
        registry = []
        ld.register_canary(registry, ld.generate_canary(), 'x', now=1)
        other = ld.generate_canary()
        self.assertEqual(ld.detect_canary_touch(
            [('r', other)], registry), [])
        self.assertEqual(ld.detect_canary_touch(
            [('r', 'ordinary code\n')], registry), [])


class EvidenceAndProcessTests(unittest.TestCase):
    def test_sealed_chain_verifies_and_tamper_breaks_it(self):
        a1 = ld.classify_event('member', payload('added'), now=1)
        a2 = ld.classify_event('deploy_key', payload('created'), now=2)
        r1 = ld.seal_evidence(a1)
        r2 = ld.seal_evidence(a2, r1['seal'])
        self.assertTrue(ld.verify_chain([r1, r2]))
        r2['alert']['severity'] = 'low'
        self.assertFalse(ld.verify_chain([r1, r2]))

    def test_process_event_combines_classification_and_canary(self):
        registry = []
        token = ld.generate_canary()
        ld.register_canary(registry, token, 'repo/trap', now=1)
        alerts = ld.process_event(
            'push', payload(forced=False, commits=[{'message': token}]),
            registry=registry, now=2)
        types = [a['type'] for a in alerts]
        self.assertIn('code_change', types)
        self.assertIn('canary_touched', types)
        self.assertNotIn(token, str(alerts))

    def test_every_playbook_has_arabic_and_english_steps(self):
        for name, book in ld.PLAYBOOKS.items():
            self.assertGreaterEqual(len(book['ar']), 2, name)
            self.assertEqual(len(book['ar']), len(book['en']), name)


if __name__ == '__main__':
    unittest.main()
