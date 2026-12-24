"""اشتراك الأمن السيبراني المنفصل 150/300 — قرار محمد 2026-12-24."""
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

from sarab import brain, knowledge as K
from sarab.access_keys import AccessKeyError, AccessKeyStore, PLANS
from sarab.referral import ReferralError, ReferralStore, commission_cents

NOW = datetime(2026, 12, 24, tzinfo=timezone.utc)


class SecurityPlansTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.store = AccessKeyStore(Path(self.tmp.name) / 'keys.json')

    def tearDown(self):
        self.tmp.cleanup()

    def test_prices_points_service(self):
        self.assertEqual(PLANS['security_launch'],
                         {'price_usdt': 150, 'points': 1500,
                          'service': 'cybersecurity'})
        self.assertEqual(PLANS['security_official'],
                         {'price_usdt': 300, 'points': 3000,
                          'service': 'cybersecurity'})
        # اشتراك حماية الكود باقٍ كما هو
        self.assertEqual(PLANS['launch']['price_usdt'], 90)
        self.assertEqual(PLANS['official']['price_usdt'], 200)

    def test_issue_only_after_payment_and_dies_in_30_days(self):
        with self.assertRaises(AccessKeyError):
            self.store.issue('a@company.com', 'Co', 'security_launch',
                             'tx1', payment_confirmed=False, now=NOW)
        raw, info = self.store.issue(
            'a@company.com', 'Co', 'security_launch', 'tx1',
            payment_confirmed=True, now=NOW)
        self.assertEqual(info['service'], 'cybersecurity')
        self.assertEqual(info['points_balance'], 1500)
        out = self.store.spend(raw, 'firewall_audit', now=NOW)
        self.assertEqual(out['points_balance'], 1400)
        later = NOW + timedelta(days=31)
        self.assertEqual(self.store.verify(raw, now=later)['status'],
                         'expired')
        with self.assertRaises(AccessKeyError):
            self.store.spend(raw, 'deception_check', now=later)

    def test_official_points_and_no_double_payment_ref(self):
        raw, info = self.store.issue(
            'b@company.com', 'Co', 'security_official', 'tx2',
            payment_confirmed=True, now=NOW)
        self.assertEqual(info['points_balance'], 3000)
        with self.assertRaises(AccessKeyError):
            self.store.issue('c@company.com', 'Co', 'security_launch',
                             'tx2', payment_confirmed=True, now=NOW)


class SecurityReferralTest(unittest.TestCase):
    def test_commission_45_and_90(self):
        self.assertEqual(commission_cents(15000), 4500)
        self.assertEqual(commission_cents(30000), 9000)

    def test_self_referral_still_blocked(self):
        with tempfile.TemporaryDirectory() as tmp:
            store = ReferralStore(Path(tmp) / 'ref.json')
            code = store.add_partner('Acme', contact='hi@acme.com')
            with self.assertRaises(ReferralError):
                store.attribute_client(code, 'client1', 150,
                                       client_email='ceo@acme.com')


class SecurityBrainTest(unittest.TestCase):
    def test_knowledge_cap_covers_300(self):
        self.assertEqual(K.OFFERS['security_monthly_launch_usdc'], 150)
        self.assertEqual(K.OFFERS['security_monthly_official_usdc'], 300)
        self.assertGreaterEqual(K.OFFERS['price_cap_usdc'], 300)

    def test_offer_ar_en_separate_blocks_honest(self):
        text = brain.security_offer_text()
        ar, en = text.split('\n\n', 1)
        self.assertIn('150', ar)
        self.assertIn('300', ar)
        self.assertIn('Cloudflare', en)
        self.assertIn('no promise to stop every attack', en)
        self.assertIn('لا إلغاء ولا استرجاع', ar)

    def test_saigh_and_mizan_accept_300_security(self):
        opp = {'title': 'Cybersecurity firewall subscription',
               'description': 'defensive cybersecurity service',
               'amount': 300, 'agent_allowed': True,
               'payout': 'usdc', 'deadline_hours': 48}
        scored = brain.rasid_score(opp)
        draft = brain.saigh_draft(opp, scored)
        self.assertEqual(draft['amount_usdc'], 300)
        self.assertIn('اشتراك الأمن السيبراني الدفاعي', draft['body'])
        verdict, _ = brain.mizan_judge(opp, scored, draft)
        self.assertEqual(verdict, 'accept')


if __name__ == '__main__':
    unittest.main()
