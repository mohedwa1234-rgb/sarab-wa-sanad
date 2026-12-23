import tempfile, unittest
from pathlib import Path
from sarab.github_radar import run, score

def issue(title, body='', labels=(), url='https://github.com/x/y/issues/1', comments=0):
    return {'title': title, 'body': body, 'labels': [{'name': l} for l in labels],
            'html_url': url, 'comments': comments, 'created_at': '2026-12-23T00:00:00Z'}

class Radar(unittest.TestCase):
    def test_paid_agent_allowed_qualifies(self):
        s, _ = score(issue('$50 bounty: Arabic RTL documentation fix', 'AI agents welcome'))
        self.assertGreaterEqual(s, 70)
    def test_offensive_and_barred_rejected(self):
        self.assertEqual(score(issue('$100 bounty exploit this site'))[0], 0)
        self.assertEqual(score(issue('$100 bounty docs', 'humans only, no AI'))[0], 0)
    def test_run_dedupes(self):
        items = [issue('$50 bounty Arabic translation', 'agents allowed')]
        with tempfile.TemporaryDirectory() as d:
            r1 = run(Path(d), fetcher=lambda q, t=None: items)
            r2 = run(Path(d), fetcher=lambda q, t=None: items)
            self.assertEqual((r1['qualified'], r1['new']), (1, 1))
            self.assertEqual(r2['new'], 0)
            self.assertTrue((Path(d)/'work/results/github-radar-latest.md').exists())

if __name__ == '__main__':
    unittest.main()
