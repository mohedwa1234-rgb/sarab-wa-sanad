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
