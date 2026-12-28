import hashlib
import hmac
import unittest

from sarab import instant_scan


class InstantScanTests(unittest.TestCase):
    def test_clean_diff_passes_fast(self):
        result = instant_scan.scan_files(
            [('app.py', 'print("hello")\n'), ('README.md', '# hi\n')])
        self.assertEqual(result['verdict'], 'PASS')
        self.assertFalse(result['should_block'])
        self.assertEqual(result['files_scanned'], 2)

    def test_secret_blocks_and_value_never_reported(self):
        canary = 'canary-value-not-real-1234567890'
        # Rule fires on shape; placeholder words would exempt it, so use
        # a neutral name with a long quoted value.
        line = 'api' + '_key = "Zq9x8w7v6u5t4s3r2q1p0o9n8m7l6k5j"'
        result = instant_scan.scan_files([('config.py', line + '\n')])
        self.assertEqual(result['verdict'], 'FAIL')
        self.assertTrue(result['should_block'])
        self.assertNotIn('Zq9x8w7v', str(result))
        self.assertNotIn(canary, str(result))

    def test_env_file_committed_blocks(self):
        result = instant_scan.scan_files([('.env', 'A=1\n')])
        self.assertEqual(result['findings'][0]['rule'],
                         'dangerous_file_committed')

    def test_placeholder_not_flagged(self):
        result = instant_scan.scan_files(
            [('example.py', 'api_key = "your_example_key_here_1234"\n')])
        self.assertEqual(result['verdict'], 'PASS')

    def test_webhook_signature(self):
        body = b'{"zen":"ok"}'
        sig = 'sha256=' + hmac.new(b's3cret', body,
                                   hashlib.sha256).hexdigest()
        self.assertTrue(
            instant_scan.verify_webhook_signature('s3cret', body, sig))
        self.assertFalse(
            instant_scan.verify_webhook_signature('wrong', body, sig))
        self.assertFalse(
            instant_scan.verify_webhook_signature('s3cret', body, None))

    def test_parse_events(self):
        pr = instant_scan.parse_event({
            'repository': {'full_name': 'a/b'},
            'pull_request': {'number': 7, 'head': {'sha': 'h'},
                             'base': {'sha': 'b'}}})
        self.assertEqual((pr['event'], pr['number']), ('pull_request', 7))
        push = instant_scan.parse_event({
            'repository': {'full_name': 'a/b'}, 'commits': [],
            'before': 'b', 'after': 'h'})
        self.assertEqual(push['event'], 'push')


if __name__ == '__main__':
    unittest.main()


class EvasionRegressionTests(unittest.TestCase):
    """2026-12-24 adversarial round: 17/30 + 2/15 names before fix."""

    V = 'Q7mZ2xKp' + '9vR4tN8w' + 'Ld3Hs6Yb' + '1Cf5Gj0x'

    def test_encoded_and_assembled_secrets_block(self):
        lines = [
            'token = bytes.fromhex("' + '736b2d70' * 6 + '").decode()',
            'password = "".join(map(chr,[81,55,109,90,50,120,75,112]))',
            'secret = "-".join(["Q7mZ2xKp","9vR4tN8w","Ld3Hs6Yb"])',
            'url = "https://x.test/?api_key=' + self.V + '"',
            'h = {"Authorization": "Token ' + self.V + '"}',
            '<password>' + self.V + '</password>',
            'password=' + self.V,
        ]
        for line in lines:
            result = instant_scan.scan_files([('src/app.py', line)])
            self.assertEqual(result['verdict'], 'FAIL', line[:40])
            self.assertNotIn(self.V, str(result))

    def test_provider_shapes_block(self):
        lines = [
            'k = "SG.' + self.V[:20] + '.' + self.V + '"',
            'b = "7312456890:AA' + self.V + '"',
            'h = "https://discord.com/api/webhooks/'
            '731245689012345678/' + self.V + '"',
        ]
        for line in lines:
            self.assertEqual(
                instant_scan.scan_files(
                    [('src/app.py', line)])['verdict'], 'FAIL')

    def test_twisted_dangerous_names_block(self):
        for name in ('.envrc', 'prod.env', 'credentials.yml',
                     'service-account.json', 'keystore.jks',
                     '.aws/credentials', 'private.key.txt',
                     'backup.pem.bak', 'id_ecdsa', '.netrc',
                     'secrets.yaml', 'wallet.dat'):
            self.assertEqual(
                instant_scan.scan_files([(name, 'x=1')])['verdict'],
                'FAIL', name)

    def test_near_clean_stays_clean(self):
        lines = [
            'api_key = os.environ["API_KEY"]',
            'token = os.getenv("TOKEN")',
            'digest = "9f86d081884c7d659a2feaa0c55ad015a3bf4f1b"',
            'request_id = "550e8400-e29b-41d4-a716-446655440000"',
            'token_count = 12345678',
        ]
        for line in lines:
            self.assertEqual(
                instant_scan.scan_files(
                    [('src/app.py', line)])['verdict'], 'PASS', line)


class BilingualCommentTests(unittest.TestCase):
    def test_pass_and_fail_are_arabic_and_english(self):
        ok = instant_scan.comment_bilingual(
            instant_scan.scan_files([('a.py', 'x = 1\n')]))
        self.assertIn('فحص لحظي نظيف', ok)
        self.assertIn('instant scan clean', ok)
        bad = instant_scan.comment_bilingual(
            instant_scan.scan_files([('.env', 'A=1\n')]))
        self.assertIn('أوقف الدمج', bad)
        self.assertIn('blocked the merge', bad)
        self.assertIn('Rotate any exposed secret', bad)


class PublicIdentifierTests(unittest.TestCase):
    def test_public_mint_addresses_pass(self):
        lines = [
            'USDC_MINT = "EPjFWdd5AufqSSqeM2qN1xzybapC8G4wEGGkZwyTDt1v"',
            'USDT_MINT = "Es9vMFrzaCERmJfrF4H2FYD4KCoNkY11McCe8BenwNYB"',
        ]
        for line in lines:
            self.assertEqual(
                instant_scan.scan_files(
                    [('sarab/payment_verify.py', line)])['verdict'],
                'PASS', line)

    def test_unknown_high_entropy_still_fails(self):
        line = 'value = "Xk9Qm2Zp7Rv4Tn8Wb3Yc6Hs1Jd5Fg0La"'
        result = instant_scan.scan_files([('src/app.py', line)])
        self.assertEqual(result['verdict'], 'FAIL')
        self.assertEqual(result['findings'][0]['rule'],
                         'high_entropy_string')
