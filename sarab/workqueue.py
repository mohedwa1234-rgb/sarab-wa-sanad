"""Opt-in deterministic half-hour reports with one UTC ledger write per observed slot."""
import fcntl
import json
import os
import re
import stat
import tempfile
from contextlib import contextmanager
from datetime import date, datetime, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

from . import state, work_evidence as evidence

ROOT = Path(__file__).resolve().parents[1]
QUEUE = ROOT/'work'/'queue.json'
RESULTS = ROOT/'work'/'results'
MAX_BATCHES_PER_DAY = 48
MAX_QUEUE = 1000  # fail closed; pruning never drops pending or unpaired results
MAX_LEDGER_BYTES = 196_608
MAX_REPORT_BYTES = 3072
KEEP_DONE = 32
ARCHIVE_CHUNK = 64
UTC = timezone.utc
JERUSALEM = ZoneInfo('Asia/Jerusalem')
TASK_ID = re.compile(r'[a-z0-9][a-z0-9-]{2,63}')
DAY = re.compile(r'\d{4}-\d{2}-\d{2}')
SLOT_ID = re.compile(r'\d{8}t\d{4}z')
HASH = re.compile(r'[0-9a-f]{64}')


def _day(value):
    return isinstance(value, str) and DAY.fullmatch(value) and date.fromisoformat(value).isoformat() == value


def _load_json(path, maximum):
    return json.loads(evidence.read(path, maximum))


def load(path=QUEUE):
    data = _load_json(path, 1_500_000)
    if not isinstance(data, dict) or set(data) != {'tasks', 'meta'} or not isinstance(data['tasks'], list) or len(data['tasks']) > MAX_QUEUE:
        raise ValueError('queue schema or capacity')
    meta = data['meta']
    if (not isinstance(meta, dict) or set(meta) != {'day', 'batches'} or
            (meta['day'] is not None and not _day(meta['day'])) or
            type(meta['batches']) is not int or not 0 <= meta['batches'] <= MAX_BATCHES_PER_DAY):
        raise ValueError('legacy metadata')
    seen = set()
    for task in data['tasks']:
        _validate_task(task)
        if task['id'] in seen:
            raise ValueError('duplicate tasks')
        seen.add(task['id'])
    return data


def _validate_task(task):
    shape = {'id', 'title', 'status', 'created'}
    if (not isinstance(task, dict) or not shape <= set(task) <= shape | {'source'} or
            not isinstance(task['id'], str) or not TASK_ID.fullmatch(task['id']) or
            not isinstance(task['title'], str) or not 1 <= len(task['title']) <= 300 or
            task['status'] not in ('pending', 'done') or not _day(task['created']) or
            ('source' in task and task['source'] != 'telegram')):
        raise ValueError('task schema')


def pending(data):
    return [task for task in data['tasks'] if task['status'] == 'pending']


def slot(now):
    if now.utcoffset() is None:
        raise ValueError('timezone-aware clock required')
    utc = now.astimezone(UTC)
    start = utc.replace(minute=30*(utc.minute//30), second=0, microsecond=0)
    number = start.hour*2 + start.minute//30
    ordinal = start.date().toordinal()*MAX_BATCHES_PER_DAY + number
    return {'id': start.strftime('%Y%m%dt%H%Mz'), 'day': start.date().isoformat(), 'number': number,
            'jerusalem': start.astimezone(JERUSALEM).isoformat(timespec='minutes'),
            'kind': evidence.KINDS[ordinal % len(evidence.KINDS)]}


def check(path=QUEUE, now=None):
    current = slot(now or datetime.now(UTC))
    data = load(path)
    return {'slot': current, 'pending_manual': len(pending(data)), 'historical_done': len(data['tasks'])-len(pending(data)),
            'note': 'Inspection only. Do not dispatch or poll from the local hook.'}


@contextmanager
def _lock(work):
    path = evidence.safe_path(work/'.work-slots.sarab.lock')
    fd = os.open(path, os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW, 0o600)
    with os.fdopen(fd, 'r+') as handle:
        if not stat.S_ISREG(os.fstat(handle.fileno()).st_mode):
            raise ValueError('non-regular lock')
        fcntl.flock(handle, fcntl.LOCK_EX)
        yield


def _atomic(path, payload, mode=0o644):
    path = evidence.safe_path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as handle:
        temp = Path(handle.name)
        try:
            handle.write(payload)
            os.fchmod(handle.fileno(), mode)
            handle.flush()
            os.fsync(handle.fileno())
            os.replace(temp, path)
            _sync(path.parent)
        finally:
            temp.unlink(missing_ok=True)


def _sync(path):
    fd = os.open(path, os.O_RDONLY | os.O_DIRECTORY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def _allowed(k):
    return isinstance(k, str) and bool(SLOT_ID.fullmatch(k))


def _read_day(path):
    data = _load_json(path, MAX_LEDGER_BYTES)
    if (not isinstance(data, dict) or set(data) != {'version', 'utc_day', 'slots', 'last_input'} or
            data['version'] != 1 or data['utc_day']+'.json' != path.name or
            not _day(data['utc_day']) or not isinstance(data['slots'], list) or
            not 1 <= len(data['slots']) <= MAX_BATCHES_PER_DAY or not isinstance(data['last_input'], dict) or
            not set(data['last_input']) <= set(evidence.KINDS)):
        raise ValueError('invalid day ledger')
    last = ''
    expected_fields = {'id', 'day', 'number', 'jerusalem', 'kind', 'status', 'reason', 'mizan', 'metrics', 'provenance', 'evidence_sha256'}
    for row in data['slots']:
        if not isinstance(row, dict):
            raise ValueError('invalid report object')
        row_id = row.get('id')
        fields = set(row)
        deduped = fields == expected_fields | {'same_input_as', 'previous_status'}
        if ((fields != expected_fields and not deduped) or not _allowed(row_id) or row_id <= last or
                len(evidence.encoded(row)) > MAX_REPORT_BYTES or row['status'] not in ('accepted', 'blocked', 'no_work') or
                not isinstance(row['reason'], str) or not re.fullmatch(r'[a-z_]{3,70}', row['reason']) or
                not isinstance(row['metrics'], dict) or not isinstance(row['evidence_sha256'], str) or
                not HASH.fullmatch(row['evidence_sha256']) or row['provenance'] != 'local_input_only_no_live_verification' or
                row['mizan'] != ('accepted' if row['status'] == 'accepted' else 'rejected')):
            raise ValueError('invalid slot ledger')
        if deduped and (row['status'] != 'no_work' or row['reason'] != 'unchanged_evidence' or row['metrics'] or
                        not _allowed(row['same_input_as']) or row['same_input_as'] >= row_id or
                        row['previous_status'] not in ('accepted', 'blocked', 'no_work')):
            raise ValueError('invalid report evidence reference')
        current = slot(datetime.strptime(row_id, '%Y%m%dt%H%Mz').replace(tzinfo=UTC))
        if current['day'] != data['utc_day'] or any(row.get(k) != v for k, v in current.items()):
            raise ValueError('invalid slot identity')
        last = row_id
    for kind, head in data['last_input'].items():
        if (not isinstance(head, dict) or set(head) != {'id', 'sha256', 'status'} or not _allowed(head['id']) or
                head['id'] > last or not isinstance(head['sha256'], str) or not HASH.fullmatch(head['sha256']) or
                head['status'] not in {'accepted', 'blocked', 'no_work'} or
                slot(datetime.strptime(head['id'], '%Y%m%dt%H%Mz').replace(tzinfo=UTC))['kind'] != kind):
            raise ValueError('invalid evidence index')
    return data


def _latest(root):
    root = evidence.safe_path(root)
    if not root.exists():
        return None
    # Each level contains fixed-width calendar keys. Never enumerate whole history.
    years = sorted((p for p in root.iterdir() if re.fullmatch(r'[0-9]{4}', p.name)), reverse=True)
    for year in years:
        months = sorted((p for p in evidence.safe_path(year).iterdir()
                         if re.fullmatch(r'0[1-9]|1[0-2]', p.name)), reverse=True)
        for month in months:
            paths = sorted((p for p in evidence.safe_path(month).iterdir() if p.name.endswith('.json') and
                            p.name.startswith(f'{year.name}-{month.name}-') and _day(p.stem)), reverse=True)
            if paths:
                return _read_day(paths[0])
    return None


def _live(kill):
    try:
        return evidence.read(kill, 32) in (b'RUN', b'RUN\n')
    except (OSError, ValueError):
        return False


def _gate(kind, status, reason, metrics):
    # Mizan's independent acceptance rules: a real local artifact, not a plan, is required.
    accepted = {
        'corrections': lambda: any(metrics[k] for k in ('missing', 'invalid', 'template_only', 'review_feed_failed')),
        'build': lambda: set(metrics['public_files']) == set(state.PUBLIC_FILES) and metrics['public_snapshot_schema_valid'] is True,
        'growth': lambda: set(metrics) == {'index.html', 'public/index.html'} and all('local_issue_ordinals' in m for m in metrics.values()),
        'development': lambda: any(item['failure_streak'] >= 2 for item in metrics.values()),
        'content': lambda: state.slot_key(metrics['latest_episode']) and metrics['story_runs'] > 0,
    }
    passed = status == 'accepted' and kind in accepted and accepted[kind]()
    if status == 'accepted' and not passed:
        return 'blocked', 'quality_gate_rejected', 'rejected'
    return status, reason, 'accepted' if passed else 'rejected'


def _evaluate(current, repo, tasks, results, when, heads):
    kind = current['kind']
    try:
        status, reason, metrics, proof = evidence.review(kind, repo, tasks, results, when)
        status, reason, verdict = _gate(kind, status, reason, metrics)
    except (OSError, ValueError, SyntaxError, TypeError, KeyError, UnicodeError, AttributeError):
        status, reason, metrics, proof, verdict = 'blocked', 'insufficient_or_invalid_local_input', {}, [], 'rejected'
    fingerprint = evidence.digest(evidence.encoded([kind, status, reason, metrics, proof]))
    prev = heads.get(kind)
    row = {**current, 'status': status, 'reason': reason, 'mizan': verdict, 'metrics': metrics,
           'provenance': 'local_input_only_no_live_verification', 'evidence_sha256': fingerprint}
    if prev and prev['sha256'] == fingerprint:
        row.update(status='no_work', reason='unchanged_evidence', mizan='rejected', metrics={},
                   same_input_as=prev['id'], previous_status=prev['status'])
    else:
        heads[kind] = {'id': current['id'], 'sha256': fingerprint, 'status': status}
    if len(evidence.encoded(row)) > MAX_REPORT_BYTES:
        raise ValueError('slot output capacity')
    return row


def run_slot(*, work=QUEUE.parent, repo=ROOT, now=None, record=False, scheduled_minute=None):
    """With no record flag, inspect only. With it, write one day shard under work/slots.

    Clock injection is for tests; neither CLI nor CI accepts a caller-supplied date.
    A delayed scheduled invocation may not catch up a past slot.
    """
    work, repo = evidence.safe_path(work), evidence.safe_path(repo)
    if scheduled_minute not in (None, 7, 37):
        raise ValueError('unknown scheduled minute')
    kill = repo/'KILL_SWITCH'
    if not _live(kill):
        return {'status': 'paused'}
    def run():
        if not _live(kill):
            return {'status': 'paused'}
        when = now or datetime.now(UTC)
        current = slot(when)
        if scheduled_minute is not None and not scheduled_minute <= when.astimezone(UTC).minute < scheduled_minute+8:
            return {'status': 'outside_window', 'slot': current['id']}
        directory = work/'slots'
        last_day = _latest(directory)
        if last_day and last_day['utc_day'] == current['day'] and len(last_day['slots']) >= MAX_BATCHES_PER_DAY:
            return {'status': 'daily_cap', 'slot': current['id']}
        if last_day and last_day['slots'][-1]['id'] >= current['id']:
            return {'status': 'duplicate_or_older', 'slot': current['id']}
        heads = dict(last_day['last_input']) if last_day else {}
        day_data = last_day if last_day and last_day['utc_day'] == current['day'] else {
            'version': 1, 'utc_day': current['day'], 'slots': [], 'last_input': {}}
        try:
            tasks = load(work/'queue.json')['tasks']
        except (OSError, ValueError, TypeError):
            return {'status': 'blocked_invalid_queue', 'slot': current['id']}
        row = _evaluate(current, repo, tasks, work/'results', when.astimezone(UTC), heads)
        out = {'status': 'recorded' if record else 'preview', 'report': row}
        if record:
            day = current['day']
            relative = Path('slots')/day[:4]/day[5:7]/(day+'.json')
            day_data['slots'].append(row)
            day_data['last_input'] = heads
            raw = evidence.encoded(day_data)
            if len(raw) > MAX_LEDGER_BYTES:
                raise ValueError('day output capacity')
            if not _live(kill):
                return {'status': 'paused'}
            _atomic(work/relative, raw)
            out['file'] = relative.as_posix()
        return out
    if record:
        with _lock(work):
            return run()
    return run()


def prune(*, work=QUEUE.parent, record=False):
    """Keep all pending and recent done; archive paired done metadata, no result deletion."""
    work = evidence.safe_path(work)
    def run():
        path = work/'queue.json'
        data = load(path)
        done = sorted((task for task in data['tasks'] if task['status'] == 'done'),
                      key=lambda task: (task['created'], task['id']), reverse=True)
        eligible = []
        for task in done[KEEP_DONE:]:
            try:
                raw = evidence.read(work/'results'/(task['id']+'.md'))
                if raw.strip():
                    eligible.append({'task': task, 'result_sha256': evidence.digest(raw)})
            except (OSError, ValueError):
                pass
        info = {'status': 'recorded' if record and eligible else 'preview' if not record else 'no_work',
                'archivable': len(eligible), 'pending_preserved': len(pending(data)),
                'unpaired_old_done_preserved': max(0, len(done)-KEEP_DONE-len(eligible)), 'deleted_results': 0,
                'archives': []}
        if record and eligible:
            # Immutable content-addressed chunks. A crash before queue replacement leaves
            # both copies; reruns validate every selected archive instead of discarding it.
            archived = {entry['task']['id'] for entry in eligible}
            groups = {}
            for entry in eligible:
                groups.setdefault(entry['task']['created'][:7], []).append(entry)
            for month, entries in sorted(groups.items()):
                for start in range(0, len(entries), ARCHIVE_CHUNK):
                    blob = evidence.encoded({'version': 1, 'items': entries[start:start+ARCHIVE_CHUNK]})
                    rel = Path('queue-archive')/month[:4]/month[5:]/(evidence.digest(blob)+'.json')
                    artifact = evidence.safe_path(work/rel)
                    if not artifact.exists():
                        _atomic(artifact, blob, 0o600)
                    if evidence.read(artifact) != blob:
                        raise ValueError('archive verification failed')
                    info['archives'].append(rel.as_posix())
            data['tasks'] = [item for item in data['tasks'] if item['id'] not in archived]
            _atomic(path, evidence.encoded(data), path.stat().st_mode & 0o777)
        return info
    if record:
        with _lock(work):
            return run()
    return run()
