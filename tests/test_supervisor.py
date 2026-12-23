import json, tempfile, unittest
from pathlib import Path
from sarab import supervisor, mind
class Supervisor(unittest.TestCase):
    def test_roles(self):
        self.assertEqual(supervisor.route('hard'), ('groq','gemini'))
        self.assertEqual(supervisor.route('teach'), ('groq','gemini'))
        self.assertEqual(supervisor.route('supervise'), ('groq','gemini'))
        self.assertEqual(supervisor.route('research'), ('gemini','groq'))
        self.assertEqual(supervisor.route('mizan'), ('gemini','groq'))
        self.assertEqual(supervisor.route('review'), ('gemini','groq'))
        self.assertEqual(set(mind.ROUTES), {'story','critique'})
    def test_log_and_limits(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/'decisions.jsonl'
            r=supervisor.log_decision(p, task='hard', provider='groq', status='selected:groq', day='2026-12-23')
            self.assertEqual(json.loads(p.read_text()), r)
            self.assertNotIn('key', p.read_text().lower())
        self.assertEqual(supervisor.FREE_LIMITS['requests_per_provider_per_day'],4)
if __name__=='__main__': unittest.main()
