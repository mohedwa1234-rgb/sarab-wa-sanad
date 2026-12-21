"""Local contract tests. Scheduled metadata and provider responses here are fixtures."""
import json
import os
import subprocess
import sys
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path
from urllib.error import HTTPError

from sarab import gemini, groq, run, scheduled, state
from test_mind import ENV, gemini_response

NOW = datetime(2026, 12, 20, 6, 44, tzinfo=timezone.utc)


def metadata(lane, outcome=None, **overrides):
    env = {'GITHUB_EVENT_NAME': 'schedule', 'GITHUB_RUN_ID': '66112344', 'GITHUB_RUN_ATTEMPT': '1',
           'EXECUTE': 'success', 'PERSIST': 'skipped', 'DEPLOY': 'skipped', 'WORK_ENABLED': 'yes',
           'CLOCK': '43 6 * * *' if lane == 'lighthouse' else '7 * * * *'}
    if outcome is not None:
        env['OBSERVATION'] = json.dumps(scheduled.observation(lane, outcome))
    return {**env, **overrides}


class ScheduledEvidence(unittest.TestCase):
    def test_schedule_gate_winter_summer_and_delay(self):
        self.assertEqual(run.scheduled_slot(6, NOW, explain=True), 'morning')
        self.assertEqual(run.scheduled_slot(5, NOW, explain=True), 'inactive_dst')
        self.assertEqual(run.scheduled_slot(6, NOW.replace(hour=9), explain=True), 'outside_window')

    def test_distinct_outcomes_and_persistence(self):
        for status, kind in [('paused', 'blocked'), ('inactive_dst', 'deferred'),
                             ('outside_window', 'deferred'), ('duplicate_or_older', 'no_work')]:
            with self.subTest(status=status):
                row = scheduled.receipt('lighthouse', metadata('lighthouse', {'status': status}), NOW)
                self.assertEqual((row['outcome'], row['reason'], row['git_write'], row['model']['mode']),
                                 (kind, status, 'not_attempted', 'not_run'))
        row = scheduled.receipt('lighthouse', metadata('lighthouse', EXECUTE='failure'), NOW)
        self.assertEqual((row['outcome'], row['reason'], row['model']['mode']), ('failure', 'execute_failure', 'unknown'))
        row = scheduled.receipt('work', metadata('work', EXECUTE='skipped', WORK_ENABLED='no'), NOW)
        self.assertEqual((row['outcome'], row['reason']), ('blocked', 'work_slots_disabled'))
        row = scheduled.receipt('work', metadata('work', {'status': 'blocked_invalid_queue'}, EXECUTE='failure'), NOW)
        self.assertEqual((row['outcome'], row['reason']), ('blocked', 'invalid_queue'))
        for business in ('accepted', 'blocked', 'no_work'):
            result = {'status': 'recorded', 'report': {'id': '20261220t0600z', 'status': business}}
            env = metadata('work', result, COMMITTED='yes', SOURCE_SHA='a'*40, GIT_COMMIT='b'*40)
            row = scheduled.receipt('work', env, NOW)
            self.assertEqual((row['outcome'], row['git_write']), ('recorded' if business == 'accepted' else business, 'confirmed'))
            self.assertEqual((row['git_commit'], row['model']['mode']), ('b'*40, 'not_applicable'))
            row = scheduled.receipt('work', {**env, 'EXECUTE': 'failure', 'COMMITTED': ''}, NOW)
            self.assertEqual((row['outcome'], row['git_write'], row['git_commit']), ('failure', 'unconfirmed', None))

    def test_retry_ignores_inherited_observation_and_commit(self):
        env = metadata('work', {'status': 'recorded', 'report': {'id': '20261220t0600z', 'status': 'accepted'}},
                       COMMITTED='yes', SOURCE_SHA='a'*40, GIT_COMMIT='b'*40, GITHUB_RUN_ATTEMPT='2')
        row = scheduled.receipt('work', env, NOW)
        self.assertEqual((row['run_id'], row['attempt'], row['outcome'], row['reason']),
                         ('66112344', 2, 'deferred', 'retry_suppressed'))
        self.assertEqual((row['slot'], row['git_commit'], row['model']['mode']), (None, None, 'not_run'))

    def test_real_run_pipeline_with_fixture_transport_and_fallback(self):
        calls = []
        def fixture(url, **kw):
            calls.append(url)
            if url == groq.URL:
                raise TimeoutError('do not leak fixture input')
            if url == gemini.URLS['story']:
                return gemini_response({'sarab': 1, 'sanad': 1, 'cat': 1, 'dream': 1})
            return gemini_response({'verdict': 1})
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp); kill = p/'KILL_SWITCH'; kill.write_text('RUN\n')
            def feed(url, **kw):
                raise HTTPError(url, 503, 'fixture', {}, None)  # no traffic
            res = run.run(p/'public', kill, now=NOW, slot='morning', model=True, env=ENV,
                          feed_transport=feed, model_transport=fixture)
            duplicate = run.run(p/'public', kill, now=NOW, slot='morning', model=True, env=ENV,
                                feed_transport=feed, model_transport=fixture)
            self.assertEqual(duplicate['status'], 'duplicate_or_older')
            self.assertEqual(state.load(p/'public')['total'], 1)
        self.assertEqual(calls, [groq.URL, gemini.URLS['story'], gemini.URLS['critique']])
        self.assertEqual(res['mode'], 'mind_assisted')
        env = metadata('lighthouse', res, PERSIST='success', DEPLOY='failure', COMMITTED='yes',
                       SOURCE_SHA='a'*40, GIT_COMMIT='b'*40)
        row = scheduled.receipt('lighthouse', env, NOW)
        self.assertEqual((row['outcome'], row['reason'], row['git_write']), ('failure', 'deploy_failure', 'confirmed'))
        self.assertEqual(row['model']['selection']['story']['route'], 'fallback')
        self.assertEqual(row['model']['selection']['critique']['route'], 'primary')
        traces = row['model']['tasks']
        self.assertEqual([t['result'] for t in traces['story']], ['transport_unconfirmed', 'valid_used'])
        self.assertTrue(all(t['transport'] == 'fixture' for trace in traces.values() for t in trace))
        self.assertNotIn('do not leak', repr(row))
        self.assertNotIn('FIXTURE-GEMINI', repr(row))
        self.assertEqual(scheduled.receipt('lighthouse', {**env, 'DEPLOY': 'success'}, NOW)['outcome'], 'recorded')

    def test_disabled_vs_completed_invalid_vs_not_requested(self):
        proof = {'story': [], 'critique': []}
        _, mode, *_ = run.editor(3, model=True, env=ENV, today=NOW.date(), model_evidence=proof,
                                 transport=lambda *a, **kw: b'{}')
        self.assertEqual(mode, 'deterministic')
        self.assertEqual([e['result'] for e in proof['story']], ['response_rejected']*2)
        proof = {'story': [], 'critique': []}
        _, mode, *_ = run.editor(3, model=True, env={}, today=NOW.date(), model_evidence=proof,
                                 transport=lambda *a, **kw: self.fail('no model call permitted'))
        self.assertEqual(mode, 'deterministic')
        self.assertEqual([e['result'] for e in proof['story']], ['disabled']*2)
        self.assertTrue(all('transport' not in e for e in proof['story']))
        row = scheduled.observation('lighthouse', {'status': 'written', 'id': '2026-12-20T06',
                                                   'mode': 'rules_only', 'model_evidence': {'story': [], 'critique': []}})
        self.assertEqual(row['model']['selection'], {'story': None, 'critique': None})

    def test_reject_unsafe_bogus_job_output_and_keep_single_receipt(self):
        env = metadata('work', {'status': 'outside_window'}, OBSERVATION='{"malformed":"private text"}')
        row = scheduled.receipt('work', env, NOW)
        self.assertEqual(row['outcome'], 'failure')
        self.assertNotIn('private text', repr(row))
        with tempfile.TemporaryDirectory() as tmp:
            output = Path(tmp)/'receipt.json'
            summary = Path(tmp)/'summary.txt'
            cli = [sys.executable, '-m', 'sarab.scheduled', 'receipt', 'work', '--output', str(output)]
            child = {**os.environ, **metadata('work', {'status': 'outside_window'}), 'GITHUB_STEP_SUMMARY': str(summary)}
            subprocess.run(cli, env=child, capture_output=True, check=True)
            before = output.read_bytes()
            self.assertIn('deferred', summary.read_text())
            self.assertNotEqual(subprocess.run(cli, env=child, capture_output=True).returncode, 0)
            self.assertEqual(output.read_bytes(), before)
