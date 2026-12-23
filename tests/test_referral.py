import tempfile
import unittest
from pathlib import Path

from sarab import referral


class ReferralTests(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.store = referral.ReferralStore(
            Path(self.dir.name) / 'referral.json')

    def tearDown(self):
        self.dir.cleanup()

    def test_unique_code_and_personal_link(self):
        a = self.store.add_partner('Baraa Mohamed')
        b = self.store.add_partner('Baraa Mohamed')
        self.assertEqual(a, 'baraa-mohamed')
        self.assertNotEqual(a, b)
        self.assertTrue(self.store.link(a).endswith('?ref=baraa-mohamed'))

    def test_permanent_commission_no_time_limit(self):
        code = self.store.add_partner('Channel One')
        self.store.attribute_client(code, 'client-1', 90)
        # شهر بعد سنوات طويلة: العمولة ما زالت 30% كاملة
        entry = self.store.record_payment('client-1', 90, '2035-01')
        self.assertEqual(entry['commission_cents'], 2700)
        entry2 = self.store.record_payment('client-1', 200, '2040-06')
        self.assertEqual(entry2['commission_cents'], 6000)

    def test_self_referral_and_duplicates_blocked(self):
        code = self.store.add_partner('Channel One', 'owner@example.com')
        with self.assertRaises(referral.ReferralError):
            self.store.attribute_client(code, code, 90)
        with self.assertRaises(referral.ReferralError):
            self.store.attribute_client(code, 'owner@example.com', 90)
        self.store.attribute_client(code, 'client-1', 90)
        other = self.store.add_partner('Channel Two')
        with self.assertRaises(referral.ReferralError):
            self.store.attribute_client(other, 'client-1', 200)
        self.store.record_payment('client-1', 90, '2027-01')
        with self.assertRaises(referral.ReferralError):
            self.store.record_payment('client-1', 90, '2027-01')

    def test_clicks_unknown_code_ignored(self):
        code = self.store.add_partner('Channel One')
        self.assertTrue(self.store.record_click(code))
        self.assertFalse(self.store.record_click('nobody'))

    def test_stats_and_persistence(self):
        code = self.store.add_partner('Channel One')
        self.store.record_click(code)
        self.store.record_click(code)
        self.store.attribute_client(code, 'c1', 90)
        self.store.attribute_client(code, 'c2', 200)
        self.store.record_payment('c1', 90, '2027-01')
        self.store.deactivate_client('c2')
        self.store.save()
        reopened = referral.ReferralStore(self.store.path)
        s = reopened.stats(code)
        self.assertEqual(s['clicks'], 2)
        self.assertEqual(s['clients_total'], 2)
        self.assertEqual(s['clients_active'], 1)
        self.assertEqual(s['monthly_commission_usdc'], 27.0)
        # أول عمولة معلّقة للمراجعة، ليست مستحقة بعد
        self.assertEqual(s['commission_due_usdc'], 0.0)
        self.assertEqual(s['commission_pending_usdc'], 27.0)
        self.assertIn('27.00 USDC', reopened.stats_text(code))

    def test_self_referral_bypass_attempts_blocked(self):
        code = self.store.add_partner(
            'Acme Security', 'owner@acme.example',
            payout_wallet='0xABC123')
        # اسم مختلف لكن نفس نطاق إيميل الشركة
        with self.assertRaises(referral.ReferralError):
            self.store.attribute_client(
                code, 'other-person', 90,
                client_email='billing@acme.example')
        # نفس الاسم بعد التطبيع (لاحقة شركة وعلامات)
        with self.assertRaises(referral.ReferralError):
            self.store.attribute_client(
                code, 'c-x', 90, client_name='ACME Security Ltd.')
        # نفس محفظة القبض رغم اختلاف الاسم والإيميل
        with self.assertRaises(referral.ReferralError):
            self.store.attribute_client(
                code, 'c-y', 90, client_name='Different Co',
                client_email='hi@different.example',
                client_wallet='0xabc123')
        # عميل حقيقي مختلف يمر، وبريد عام مشترك لا يُحسب ذاتياً
        code2 = self.store.add_partner('Creator', 'creator@gmail.com')
        self.store.attribute_client(
            code2, 'real-client', 90, client_name='Real Client Co',
            client_email='boss@gmail.com', client_wallet='0x999')

    def test_first_commission_pending_until_approved(self):
        code = self.store.add_partner('Channel One')
        self.store.attribute_client(code, 'c1', 90)
        entry = self.store.record_payment('c1', 90, '2027-01')
        self.assertEqual(entry['commission_status'], 'pending')
        s = self.store.stats(code)
        self.assertEqual(s['commission_due_usdc'], 0.0)
        self.assertEqual(s['commission_pending_usdc'], 27.0)
        # الاعتماد اليدوي يجعلها مستحقة، والدفعات التالية مستحقة مباشرة
        self.store.approve_client_commission('c1', 'verified different party')
        s = self.store.stats(code)
        self.assertEqual(s['commission_due_usdc'], 27.0)
        self.assertEqual(s['commission_pending_usdc'], 0.0)
        entry2 = self.store.record_payment('c1', 90, '2027-02')
        self.assertEqual(entry2['commission_status'], 'due')

    def test_rejected_commission_never_due(self):
        code = self.store.add_partner('Channel One')
        self.store.attribute_client(code, 'c1', 90)
        self.store.record_payment('c1', 90, '2027-01')
        with self.assertRaises(referral.ReferralError):
            self.store.reject_client_commission('c1', '')
        self.store.reject_client_commission('c1', 'self-referral proven')
        s = self.store.stats(code)
        self.assertEqual(s['commission_due_usdc'], 0.0)
        self.assertEqual(s['commission_pending_usdc'], 0.0)
        entry = self.store.record_payment('c1', 90, '2027-02')
        self.assertEqual(entry['commission_status'], 'rejected')

    def test_commission_floor_cents(self):
        self.assertEqual(referral.commission_cents(999), 299)
        with self.assertRaises(referral.ReferralError):
            referral.commission_cents(-1)


if __name__ == '__main__':
    unittest.main()
