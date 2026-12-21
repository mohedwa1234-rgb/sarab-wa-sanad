"""Offline coverage for current-slot recording and manual evidence retention."""
import hashlib
import json
import multiprocessing
import os
import re
import shutil
import subprocess
import sys
import tempfile
import textwrap
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch
from zoneinfo import ZoneInfo

from sarab import radar, state, work_evidence as evidence, workqueue as w

ROOT = Path(__file__).resolve().parents[1]
UTC = timezone.utc
DAY = datetime(2026, 12, 20, tzinfo=UTC)
START = DAY + timedelta(hours=15)


def task(i, status='done', title=None):
    return {'id': f'task-{i:04}', 'title': title or f'Work item {i}', 'status': status, 'created': '2026-12-20'}


def worker(work, repo, now, out):
    out.put(w.run_slot(work=work, repo=repo, now=now, record=True)['status'])


class WorkFixture(unittest.TestCase):
    def setUp(self):
        self.context = tempfile.TemporaryDirectory()
        self.addCleanup(self.context.cleanup)
        self.repo = Path(self.context.name)
        self.work = self.repo/'work'
        self.work.mkdir()
        (self.work/'results').mkdir()
        self.queue([task(i) for i in range(8)])
        for i in range(8):
            (self.work/'results'/(task(i)['id']+'.md')).write_text('Worked in a batch wake; deep review happens at the next deep wake.')
        shutil.copytree(ROOT/'public', self.repo/'public')
        (self.repo/'public'/'snapshot.json').write_bytes(evidence.encoded(self.snapshot_fixture()))
        shutil.copytree(ROOT/'tests', self.repo/'tests', ignore=shutil.ignore_patterns('__pycache__'))
        shutil.copytree(ROOT/'bot', self.repo/'bot', ignore=shutil.ignore_patterns('__pycache__'))
        for file in ('index.html', 'logo.svg'):
            shutil.copyfile(ROOT/file, self.repo/file)
        (self.repo/'KILL_SWITCH').write_text('RUN\n')

    def snapshot_fixture(self):
        data = state.fresh()
        data.update(start='2026-12-20', updated='2026-12-20T14:30:00+00:00')
        data['listings'] = [radar.listing('Grants.gov', f'Grant fixture {i}', f'https://www.grants.gov/search-results-detail/{i}', 'grants', '2027-01-10') for i in range(2)]
        data['listings'].append(radar.listing('Remotive', 'Contract fixture', 'https://remotive.com/remote-jobs/software-development/fixture', 'contract'))
        data['listings'].extend(radar.listing('Devpost', f'Contest fixture {i}', f'https://fixture-{i}.devpost.com/', 'contests') for i in range(8))
        sizes = {'Grants.gov': 2, 'Remotive': 1, 'Devpost': 8}
        data['feed'] = {source: {'status': 'ok', 'examined': n, 'qualified': n} for source, n in sizes.items()}
        data['feed']['Algora'] = {'status': 'failed', 'examined': 0, 'qualified': 0, 'reason': 'fetch_or_format'}
        data['checked'] = dict.fromkeys(data['feed'], data['updated'])
        data['pulses'] = [{'id': '2026-12-20T14', 'day': '2026-12-20', 'sources': data['feed'], 'new': 11}]
        data['totals'].update(pulses=1, new=11, qualified=11, examined=11, sweeps=1)
        return data

    def call(self, now, **kwargs):
        return w.run_slot(work=self.work, repo=self.repo, now=now, **kwargs)

    def time_for(self, kind):
        return next(t for i in range(7) if w.slot(t := START+timedelta(minutes=30*i))['kind'] == kind)

    def queue(self, tasks):
        (self.work/'queue.json').write_text(json.dumps({'tasks': tasks, 'meta': {'day': None, 'batches': 0}}))

    def shard(self, day='2026-12-20'):
        return self.work/'slots'/day[:4]/day[5:7]/(day+'.json')


class Scheduler(WorkFixture):
    def test_slot_boundary_same_instant_id_and_continuous_rotation(self):
        edge = START+timedelta(minutes=30)
        self.assertEqual(w.slot(edge-timedelta(microseconds=1))['id'], '20261220t1500z')
        self.assertEqual(w.slot(edge)['id'], '20261220t1530z')
        self.assertEqual(w.slot(edge), w.slot(edge.astimezone(ZoneInfo('Asia/Jerusalem'))))
        self.assertEqual(w.slot(edge)['jerusalem'], '2026-12-20T17:30+02:00')
        kinds = [w.slot(DAY+timedelta(minutes=30*i))['kind'] for i in range(45, 55)]
        self.assertEqual(len(set(kinds[:7])), 7)
        self.assertEqual(kinds[:3], kinds[7:])
        with self.assertRaises(ValueError):
            w.slot(datetime(2026, 12, 20))

    def test_dst_both_folds_distinct_and_utc_count(self):
        local = ZoneInfo('Asia/Jerusalem')
        fall = datetime(2026, 10, 25, 1, 15, tzinfo=local)
        a, b = w.slot(fall), w.slot(fall.replace(fold=1))
        self.assertNotEqual(a['id'], b['id'])
        self.assertEqual(a['jerusalem'][:-6], b['jerusalem'][:-6])
        self.assertNotEqual(a['jerusalem'][-6:], b['jerusalem'][-6:])
        for transition in (datetime(2026, 10, 25, tzinfo=UTC), datetime(2026, 3, 26, tzinfo=UTC)):
            records = [w.slot(transition+timedelta(minutes=i*30)) for i in range(48)]
            self.assertEqual([x['number'] for x in records], list(range(48)))
        for local_day, expected in ((datetime(2026, 3, 27, tzinfo=local), 46), (datetime(2026, 10, 25, tzinfo=local), 50)):
            utc_start = local_day.astimezone(UTC)
            utc_end = (local_day+timedelta(days=1)).astimezone(UTC)
            self.assertEqual((utc_end-utc_start)//timedelta(minutes=30), expected)

    def test_two_consecutive_slots_and_exactly_one_file(self):
        q_before = (self.work/'queue.json').read_bytes()
        first = self.call(START, record=True)
        second = self.call(START+timedelta(minutes=30), record=True)
        self.assertEqual(first['file'], second['file'])
        data = json.loads(self.shard().read_bytes())
        self.assertEqual([r['id'] for r in data['slots']], ['20261220t1500z', '20261220t1530z'])
        self.assertEqual((self.work/'queue.json').read_bytes(), q_before)
        self.assertEqual(len(list((self.work/'slots').rglob('*.json'))), 1)

    def test_48_slot_full_day_duplicate_rejected_and_49th_next_day(self):
        seen = set()
        cursor = DAY
        for i in range(48):
            result = self.call(cursor, record=True)
            self.assertEqual(result['status'], 'recorded')
            seen.add(result['report']['id'])
            self.assertEqual(result['report']['number'], i)
            cursor += timedelta(minutes=30)
        self.assertEqual(len(seen), 48)
        frozen = self.shard().read_bytes()
        self.assertEqual(self.call(cursor-timedelta(seconds=1), record=True)['status'], 'daily_cap')
        self.assertEqual(len(json.loads(frozen)['slots']), 48)
        self.assertEqual(self.call(cursor, record=True)['report']['number'], 0)
        self.assertEqual(self.shard().read_bytes(), frozen)
        self.assertLess(len(frozen), w.MAX_LEDGER_BYTES)

    def test_delays_never_make_backfill_and_clock_regression_never_reopens_day(self):
        first = self.call(START+timedelta(minutes=7), record=True, scheduled_minute=7)
        self.assertEqual(first['status'], 'recorded')
        self.assertEqual(self.call(START+timedelta(minutes=37), record=True, scheduled_minute=7)['status'], 'outside_window')
        self.assertEqual(self.call(START+timedelta(minutes=45), record=True, scheduled_minute=37)['status'], 'outside_window')
        self.assertEqual(self.call(START+timedelta(hours=2, minutes=7), record=True, scheduled_minute=7)['status'], 'recorded')
        self.assertEqual([x['number'] for x in json.loads(self.shard().read_bytes())['slots']], [30, 34])
        self.call(START+timedelta(days=2), record=True)
        self.assertEqual(self.call(START+timedelta(days=1), record=True)['status'], 'duplicate_or_older')
        self.assertFalse(self.shard('2026-12-21').exists())

    def test_stop_and_missing_file_pause_without_any_writes(self):
        kill = self.repo/'KILL_SWITCH'
        for content in ('STOP', 'run', 'RUN\nSTOP'):
            kill.write_text(content)
            self.assertEqual(self.call(START, record=True), {'status': 'paused'})
        kill.unlink()
        self.assertEqual(self.call(START, record=True), {'status': 'paused'})
        self.assertFalse((self.work/'slots').exists())
        self.assertFalse((self.work/'.work-slots.sarab.lock').exists())

    def test_preview_has_no_write_even_in_scratch(self):
        before = sorted(x.relative_to(self.work) for x in self.work.rglob('*'))
        self.assertEqual(self.call(START)['status'], 'preview')
        self.assertEqual(before, sorted(x.relative_to(self.work) for x in self.work.rglob('*')))

    def test_concurrent_six_processes_produce_one_slot(self):
        ctx = multiprocessing.get_context('spawn')
        out = ctx.Queue()
        procs = [ctx.Process(target=worker, args=(self.work, self.repo, START, out)) for _ in range(6)]
        for p in procs:
            p.start()
        try:
            replies = [out.get(timeout=10) for _ in procs]
            self.assertEqual(replies.count('recorded'), 1)
            self.assertEqual(replies.count('duplicate_or_older'), 5)
        finally:
            for p in procs:
                p.join(timeout=10)
                self.assertEqual(p.exitcode, 0)
        self.assertEqual(len(json.loads(self.shard().read_bytes())['slots']), 1)

    def test_cli_restart_dedup_reads_disk(self):
        command = [sys.executable, '-m', 'sarab.run', 'work-run', '--work-dir', str(self.work), '--record']
        # Time may cross a half-hour for the test run; use the process test below for frozen restart.
        result = subprocess.run(command[:-1], cwd=ROOT, capture_output=True, text=True, check=True)
        self.assertIn(json.loads(result.stdout)['status'], ('preview', 'paused'))
        self.call(START, record=True)
        ctx = multiprocessing.get_context('spawn')
        out = ctx.Queue()
        next_process = ctx.Process(target=worker, args=(self.work, self.repo, START, out))
        next_process.start()
        self.assertEqual(out.get(timeout=10), 'duplicate_or_older')
        next_process.join(timeout=10)
        self.assertEqual(next_process.exitcode, 0)

    def test_failed_atomic_replace_preserves_previous_ledger(self):
        self.call(START, record=True)
        frozen = self.shard().read_bytes()
        with patch.object(w.os, 'replace', side_effect=OSError('simulated failure')):
            with self.assertRaises(OSError):
                self.call(START+timedelta(minutes=30), record=True)
        self.assertEqual(self.shard().read_bytes(), frozen)
        self.assertEqual(self.call(START+timedelta(minutes=30), record=True)['status'], 'recorded')

    def test_unchanged_evidence_across_day_rollover_and_after_gap(self):
        t = self.time_for('growth')
        first = self.call(t, record=True)['report']
        later = next(x for i in range(7) if w.slot(x := t+timedelta(days=4, minutes=i*30))['kind'] == 'growth')
        row = self.call(later, record=True)['report']
        self.assertEqual((first['status'], row['status'], row['reason']), ('accepted', 'no_work', 'unchanged_evidence'))
        self.assertEqual(row['same_input_as'], first['id'])
        self.assertFalse(self.shard('2026-12-21').exists())

    def test_latest_ledger_corruption_and_symlink_fail_closed(self):
        self.call(START, record=True)
        path = self.shard()
        corrupt = b'{bad JSON'
        path.write_bytes(corrupt)
        with self.assertRaises(ValueError):
            self.call(START+timedelta(minutes=30), record=True)
        self.assertEqual(path.read_bytes(), corrupt)
        path.unlink()
        path.symlink_to(self.repo/'KILL_SWITCH')
        with self.assertRaises(ValueError):
            self.call(START+timedelta(minutes=30), record=True)
        self.assertEqual((self.repo/'KILL_SWITCH').read_text(), 'RUN\n')


class Evidence(WorkFixture):
    def test_synthetic_snapshot_and_legacy_result_format(self):
        q = self.call(self.time_for('corrections'))['report']
        self.assertEqual(q['status'], 'accepted')
        self.assertEqual(q['metrics']['done'], 8)
        self.assertEqual(q['metrics']['template_only'], 8)
        row = self.call(self.time_for('opportunities'))['report']
        self.assertEqual((row['status'], row['mizan']), ('blocked', 'rejected'))
        self.assertEqual(row['metrics']['snapshot_candidates_unverified'], 3)
        self.assertEqual(row['metrics']['out_of_scope'], 8)
        self.assertNotIn('http', json.dumps(row))
        self.assertNotIn('Devpost', json.dumps(row))
        self.assertEqual(row['metrics']['verified_applications'], 0)

    def test_build_counts_allowlisted_bytes_but_never_says_tests_ran(self):
        row = self.call(self.time_for('build'))['report']
        self.assertEqual(row['status'], 'accepted')
        self.assertEqual(set(row['metrics']['public_files']), set(state.PUBLIC_FILES))
        expected = hashlib.sha256((self.repo/'public'/'index.html').read_bytes()).hexdigest()
        self.assertEqual(row['metrics']['public_files']['index.html'], expected)
        self.assertGreater(row['metrics']['declared_test_methods_not_executed'], 40)

    def test_growth_reacts_to_broken_local_targets_not_external_urls(self):
        t = self.time_for('growth')
        first = self.call(t, record=True)['report']
        with (self.repo/'index.html').open('a') as handle:
            handle.write('<a href="missing-test-file">absent</a><a href="https://example.invalid/not-checked">external</a>')
        second = self.call(t+timedelta(hours=3, minutes=30), record=True)['report']
        self.assertEqual(second['status'], 'accepted')
        a, b = first['metrics']['index.html'], second['metrics']['index.html']
        self.assertEqual(b['local_targets_missing'], a['local_targets_missing']+1)
        self.assertEqual(b['external_not_checked'], a['external_not_checked']+1)
        self.assertNotIn('example.invalid', json.dumps(second))

    def test_source_rows_stale_and_price_never_income(self):
        row = self.call(self.time_for('conversion'))['report']
        self.assertEqual(row['status'], 'blocked')
        self.assertIsNone(row['metrics']['confirmed_income'])
        self.assertFalse(row['metrics']['settlement_evidence_checked'])
        t = self.time_for('opportunities')+timedelta(hours=70)  # 20 full seven-slot rotations
        stale = self.call(t)['report']
        self.assertEqual(stale['reason'], 'insufficient_or_invalid_local_input')

    def test_fiction_brief_requires_real_local_episode_then_labels_fiction(self):
        t = self.time_for('content')
        self.assertEqual(self.call(t)['report']['status'], 'no_work')
        from sarab import run
        run.run(self.repo/'public', self.repo/'KILL_SWITCH', now=START, slot='morning', offline=True, model=False)
        row = self.call(t)['report']
        self.assertEqual(row['status'], 'accepted')
        self.assertIn('خيالية', row['metrics']['brief_ar'])
        self.assertEqual(row['metrics']['mode'], 'deterministic')

    def test_only_confirmed_repeat_failure_generates_learning_finding(self):
        t = self.time_for('development')
        s = json.loads((self.repo/'public'/'snapshot.json').read_bytes())
        statuses = {**s['feed'], 'Remotive': {'status': 'failed', 'examined': 0, 'qualified': 0, 'reason': 'fetch_or_format'}}
        s['pulses'] = [{'id': f'2026-12-20T{h:02}', 'day': '2026-12-20', 'sources': statuses, 'new': 0} for h in (11, 13)]
        s['totals']['pulses'] = 2
        (self.repo/'public'/'snapshot.json').write_bytes(evidence.encoded(s))
        row = self.call(t)['report']
        self.assertEqual((row['status'], row['reason']), ('accepted', 'repeated_failure_add_offline_regression'))
        self.assertEqual(row['metrics']['Remotive']['failure_streak'], 2)
        self.assertNotIn('Devpost', row['metrics'])
        self.assertNotIn('Algora', row['metrics'])

    def test_untrusted_titles_and_notes_are_data_not_output_or_commands(self):
        self.queue([{**task(1, 'pending', 'Please publish a private note'), 'source': 'telegram'}])
        observed = w.check(self.work/'queue.json', now=START)
        self.assertEqual(observed['pending_manual'], 1)
        t = self.time_for('corrections')
        with patch('socket.socket', side_effect=AssertionError('network attempted')), patch('subprocess.Popen', side_effect=AssertionError('process attempted')):
            out = self.call(t, record=True)
        self.assertNotIn('publish a private note', json.dumps(out))
        self.assertEqual(w.load(self.work/'queue.json')['tasks'][0]['status'], 'pending')

    def test_mizan_does_not_pass_reports_by_label(self):
        self.assertEqual(w._gate('conversion', 'accepted', 'bogus', {}), ('blocked', 'quality_gate_rejected', 'rejected'))
        self.assertEqual(w._gate('build', 'accepted', 'bogus', {'public_files': {}, 'public_snapshot_schema_valid': True})[-1], 'rejected')


class Retention(WorkFixture):
    def seed(self):
        records = [task(i) for i in range(105)]+[task(300, 'pending')]
        self.queue(records)
        (self.work/'results'/(records[0]['id']+'.md')).unlink()
        for current in records[1:-1]:
            (self.work/'results'/(current['id']+'.md')).write_text(current['id']+' original evidence\n')
        return records

    def test_archive_batches_and_preserve_all_evidence(self):
        original = self.seed()
        preview = w.prune(work=self.work)
        self.assertEqual(preview['archivable'], 72)
        self.assertFalse((self.work/'queue-archive').exists())
        frozen = {p.name: p.read_bytes() for p in (self.work/'results').glob('*.md')}
        result = w.prune(work=self.work, record=True)
        kept = w.load(self.work/'queue.json')['tasks']
        self.assertEqual(len(kept), 34)  # 32 recent + one missing result + one pending
        self.assertIn(original[0], kept)
        self.assertIn(original[-1], kept)
        items = []
        for rel in result['archives']:
            path = self.work/rel
            data = path.read_bytes()
            self.assertEqual(path.stem, hashlib.sha256(data).hexdigest())
            self.assertEqual(path.stat().st_mode & 0o777, 0o600)
            batch = json.loads(data)['items']
            self.assertLessEqual(len(batch), w.ARCHIVE_CHUNK)
            items.extend(batch)
        self.assertEqual(len(result['archives']), 2)
        self.assertEqual(set(r['id'] for r in kept+[x['task'] for x in items]), set(r['id'] for r in original))
        self.assertEqual(frozen, {p.name: p.read_bytes() for p in (self.work/'results').glob('*.md')})
        for entry in items:
            self.assertEqual(entry['result_sha256'], hashlib.sha256(frozen[entry['task']['id']+'.md']).hexdigest())
        self.assertEqual(w.prune(work=self.work, record=True)['status'], 'no_work')

    def test_crash_after_archive_replacement_retries_idempotently(self):
        self.seed()
        q = self.work/'queue.json'
        before = q.read_bytes()
        original_impl = w._atomic
        def intercept(path, payload, mode=0o644):
            if path == q:
                raise OSError('simulated lost process before queue write')
            original_impl(path, payload, mode)
        with patch.object(w, '_atomic', side_effect=intercept):
            with self.assertRaises(OSError):
                w.prune(work=self.work, record=True)
        archives_before = sorted((self.work/'queue-archive').rglob('*.json'))
        self.assertEqual(len(archives_before), 2)
        self.assertEqual(q.read_bytes(), before)
        self.assertEqual(w.prune(work=self.work, record=True)['archivable'], 72)
        self.assertEqual(archives_before, sorted((self.work/'queue-archive').rglob('*.json')))

    def test_invalid_overcapacity_queue_never_mutates(self):
        self.queue([task(i, 'pending') for i in range(w.MAX_QUEUE+1)])
        self.assertEqual(self.call(START, record=True)['status'], 'blocked_invalid_queue')
        self.assertFalse((self.work/'slots').exists())
        with self.assertRaises(ValueError):
            w.prune(work=self.work, record=True)


class Workflow(unittest.TestCase):
    def test_script_parser_and_static_single_writer_boundaries(self):
        yaml = (ROOT/'.github/workflows/work.yml').read_text()
        script = textwrap.dedent(yaml.split('        run: |\n', 1)[1].split('\n  receipt:', 1)[0])
        subprocess.run(['bash', '-n'], input=script, text=True, check=True)
        self.assertEqual(re.findall(r"cron: '([^']+)'", yaml), ['7 * * * *', '37 * * * *'])
        self.assertIn('vars.SARAB_WORK_SLOTS_ENABLED', yaml)
        self.assertIn('group: lighthouse-main', yaml)
        self.assertIn('git push origin HEAD:refs/heads/main', script)
        self.assertEqual(script.count('python -m sarab.run work-run'), 1)
        for forbidden in ('--force', 'GEMINI_API_KEY', 'heartbeat', ' work-prune', ' run wake', ' run stage', 'bot/main'):
            self.assertNotIn(forbidden, script)

    def test_exact_workflow_shell_records_only_one_shard_and_repeat_is_noop(self):
        yaml = (ROOT/'.github/workflows/work.yml').read_text()
        script = textwrap.dedent(yaml.split('        run: |\n', 1)[1].split('\n  receipt:', 1)[0])
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory)
            bare = path/'local.git'
            checkout = path/'checkout'
            seed = path/'inject-test-clock'
            seed.mkdir()
            (seed/'sitecustomize.py').write_text(textwrap.dedent("""
                from datetime import datetime, timezone
                from sarab import workqueue
                class Fixed(datetime):
                    @classmethod
                    def now(cls, tz=None):
                        return datetime(2026, 12, 20, 15, 7, tzinfo=timezone.utc)
                workqueue.datetime = Fixed
            """))
            (seed/'python').symlink_to(sys.executable)
            env = {'PATH': str(seed)+os.pathsep+os.environ['PATH'], 'HOME': str(path),
                   'PYTHONPATH': os.pathsep.join((str(seed), str(checkout))), 'PYTHONDONTWRITEBYTECODE': '1', 'GIT_CONFIG_NOSYSTEM': '1',
                   'EVENT': 'schedule', 'CLOCK': '7 * * * *', 'ATTEMPT': '1',
                   'GITHUB_OUTPUT': str(path/'outputs')}
            def cp(argv, working=path, **kwargs):
                return subprocess.run(argv, cwd=working, env=env, capture_output=True, text=True, check=True, **kwargs)
            git = ['git', '-c', 'user.name=Test', '-c', 'user.email=test@example.invalid']
            cp([*git, 'init', '--bare', '--initial-branch=main', str(bare)])
            cp([*git, 'clone', str(bare), str(checkout)])
            for name in ('sarab', 'tests', 'bot', 'public'):
                shutil.copytree(ROOT/name, checkout/name, ignore=shutil.ignore_patterns('__pycache__'))
            (checkout/'work').mkdir()
            (checkout/'work'/'queue.json').write_text('{"tasks":[],"meta":{"day":null,"batches":0}}')
            (checkout/'KILL_SWITCH').write_text('RUN\n')
            shutil.copyfile(ROOT/'.gitignore', checkout/'.gitignore')
            cp([*git, 'add', '.'], checkout)
            cp([*git, 'commit', '-m', 'fixture'], checkout)
            cp([*git, 'push', 'origin', 'HEAD:refs/heads/main'], checkout)
            first = cp(['bash'], checkout, input=script)
            self.assertIn('Record half-hour public evidence slot', first.stdout, first.stderr)
            first_outputs = (path/'outputs').read_text()
            self.assertIn('committed=yes', first_outputs)
            self.assertIn('"status":"recorded"', first_outputs)
            ref = cp([*git, 'rev-parse', 'main'], bare).stdout
            changed = cp([*git, 'diff-tree', '--no-commit-id', '--name-only', '-r', 'main'], bare).stdout
            self.assertEqual(changed.strip(), 'work/slots/2026/12/2026-12-20.json')
            (path/'outputs').unlink()
            retry = cp(['bash'], checkout, input=script)
            self.assertIn('duplicate_or_older', retry.stdout)
            self.assertIn('"status":"duplicate_or_older"', (path/'outputs').read_text())
            self.assertNotIn('committed=', (path/'outputs').read_text())
            self.assertEqual(cp([*git, 'rev-parse', 'main'], bare).stdout, ref)

    def test_cross_clone_normal_push_refuses_stale_ledger(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            common = ['git', '-c', 'user.email=fixture@example.invalid', '-c', 'user.name=Fixture']
            def git(cwd, *args, check=True):
                return subprocess.run([*common, *map(str, args)], cwd=cwd, capture_output=True, text=True, check=check)
            git(tmp, 'init', '--bare', '--initial-branch=main', 'remote.git')
            git(tmp, 'clone', str(tmp/'remote.git'), 'a')
            a, b = tmp/'a', tmp/'b'
            (a/'KILL_SWITCH').write_text('RUN\n')
            git(a, 'add', 'KILL_SWITCH'); git(a, 'commit', '-m', 'base'); git(a, 'push', 'origin', 'HEAD:refs/heads/main')
            git(tmp, 'clone', str(tmp/'remote.git'), 'b')
            for r in (a, b):
                (r/'slot.json').write_text('{"id":"same-slot"}\n')
                git(r, 'add', 'slot.json'); git(r, 'commit', '-m', 'slot ledger')
            (a/'KILL_SWITCH').write_text('STOP\n')
            git(a, 'add', 'KILL_SWITCH'); git(a, 'commit', '-m', 'stop')
            git(a, 'push', 'origin', 'HEAD:refs/heads/main')
            self.assertNotEqual(git(b, 'push', 'origin', 'HEAD:refs/heads/main', check=False).returncode, 0)
            self.assertEqual(git(tmp/'remote.git', 'show', 'main:KILL_SWITCH').stdout, 'STOP\n')
