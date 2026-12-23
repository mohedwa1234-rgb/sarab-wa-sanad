import json
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

from sarab.access_keys import (SCAN_COSTS, AccessKeyError,
                               AccessKeyStore)

NOW = datetime(2026, 12, 23, tzinfo=timezone.utc)


class AccessKeyTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.path = Path(self.tmp.name) / 'access_keys.json'
        self.store = AccessKeyStore(self.path)

    def tearDown(self):
        self.tmp.cleanup()

    def issue(self, **kw):
        kw.setdefault('payment_confirmed', True)
        return self.store.issue('Client@Example.com', 'Acme', 'launch',
                                'tx-1', now=NOW, **kw)

    def test_issue_requires_confirmed_payment(self):
        with self.assertRaises(AccessKeyError):
            self.store.issue('a@b.com', 'A', 'launch', 'tx-x',
                             payment_confirmed=False, now=NOW)

    def test_issue_valid_30_days_with_points(self):
        raw, info = self.issue()
        self.assertTrue(raw.startswith('ss_live_'))
        self.assertEqual(info['status'], 'valid')
        self.assertEqual(info['points_balance'], 900)
        self.assertEqual(info['plan'], 'launch')
        self.assertEqual(info['email'], 'client@example.com')
        expires = datetime.fromisoformat(info['expires_at'])
        self.assertEqual(expires - NOW, timedelta(days=30))

    def test_raw_key_never_stored(self):
        raw, _ = self.issue()
        on_disk = self.path.read_text(encoding='utf-8')
        self.assertNotIn(raw, on_disk)
        data = json.loads(on_disk)
        self.assertEqual(len(data['keys']), 1)
        record = next(iter(data['keys'].values()))
        self.assertNotIn('key', record)

    def test_duplicate_payment_ref_rejected(self):
        self.issue()
        with self.assertRaises(AccessKeyError):
            self.issue()

    def test_verify_wrong_key_invalid(self):
        self.issue()
        self.assertEqual(self.store.verify('ss_live_wrong', now=NOW),
                         {'status': 'invalid'})

    def test_expired_after_month(self):
        raw, _ = self.issue()
        later = NOW + timedelta(days=30, seconds=1)
        self.assertEqual(self.store.verify(raw, now=later)['status'],
                         'expired')
        with self.assertRaises(AccessKeyError):
            self.store.spend(raw, 'light_scan', now=later)

    def test_revoke(self):
        raw, _ = self.issue()
        self.store.revoke(raw, 'chargeback', now=NOW)
        self.assertEqual(self.store.verify(raw, now=NOW)['status'],
                         'revoked')
        with self.assertRaises(AccessKeyError):
            self.store.spend(raw, 'light_scan', now=NOW)

    def test_spend_deducts_and_logs(self):
        raw, _ = self.issue()
        out = self.store.spend(raw, 'full_scan', now=NOW)
        self.assertEqual(out['cost'], SCAN_COSTS['full_scan'])
        self.assertEqual(out['points_balance'], 800)
        record = next(iter(json.loads(
            self.path.read_text(encoding='utf-8'))['keys'].values()))
        self.assertEqual([m['kind'] for m in record['movements']],
                         ['issue', 'spend'])

    def test_insufficient_points_no_negative(self):
        raw, _ = self.issue(points=50)
        with self.assertRaises(AccessKeyError):
            self.store.spend(raw, 'full_scan', now=NOW)
        self.assertEqual(
            self.store.verify(raw, now=NOW)['points_balance'], 50)

    def test_renew_extends_and_adds_points(self):
        raw, _ = self.issue()
        out = self.store.renew(raw, 'tx-2', payment_confirmed=True,
                               now=NOW + timedelta(days=10))
        expires = datetime.fromisoformat(out['expires_at'])
        self.assertEqual(expires - NOW, timedelta(days=60))
        self.assertEqual(out['points_balance'], 1800)

    def test_topup_points(self):
        raw, _ = self.issue()
        out = self.store.topup(raw, 15, 'tx-3',
                               payment_confirmed=True, now=NOW)
        self.assertEqual(out['points_balance'], 1050)


if __name__ == '__main__':
    unittest.main()
