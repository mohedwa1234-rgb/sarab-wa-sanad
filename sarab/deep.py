"""Natural deep-day catch-up. Git claim precedes any provider I/O."""
import argparse
from datetime import date, datetime, time, timedelta, timezone
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import sys

from . import gemini, groq, network, run, scheduled, state

CLOCK = '43 5-21 * * *'
ROOT = Path('ops/deep')
SLOTS = ('morning', 'evening')
FILES = ('index.html', 'style.css', 'snapshot.json', '.nojekyll')
NUMBER = re.compile(r'[1-9][0-9]{0,18}')
SHA = re.compile(r'[a-f0-9]{40}')
CLAIM_WAIT = timedelta(minutes=30)
BODY_LIMIT = 8192
REQUEST_LIMIT = 4


class Stop(Exception):
    """A bounded, safe diagnostic, never external command output."""


def stamp(now):
    return now.astimezone(timezone.utc).isoformat(timespec='seconds')


def local(now):
    if now.tzinfo is None:
        raise ValueError('clock needs timezone')
    return now.astimezone(run.ZONE)


def choose(now, rows, completed):
    clock = local(now)
    if not time(8, 43) <= clock.time() < time(23, 50):
        return 'outside_window', None
    # Give the evening its first opening even if GitHub delivered late. Once
    # it has a claim/result, resume the oldest uncovered slot first.
    order = ('morning',) if clock.time() < time(20, 43) else (
        SLOTS if rows.get('evening') or 'evening' in completed else ('evening', 'morning'))
    waiting = False
    for slot in order:
        row = rows.get(slot)
        if slot in completed or row and row['result'] is not None:
            continue
        if row is None:
            return 'claim', slot
        if now - datetime.fromisoformat(row['claimed_at']) >= CLAIM_WAIT:
            return 'recover_rules_only', slot
        waiting = True
    return ('claim_pending' if waiting else 'no_due_slot'), None


def new_claim(day, slot, run_id, src, now):
    if slot not in SLOTS or not NUMBER.fullmatch(run_id) or not SHA.fullmatch(src):
        raise ValueError('invalid claim identity')
    return {'schema': 1, 'slot': f'{day.isoformat()}/{slot}', 'claim_id': run_id,
            'claimed_at': stamp(now), 'source_sha': src, 'result': None}


def read_row(root, day, slot):
    path = row_path(root, day, slot)
    if not path.exists():
        return None
    with path.open('rb') as f:
        data = f.read(4097)
    if len(data) > 4096:
        raise Stop('invalid_claim')
    try:
        row = json.loads(data)
        original = datetime.fromisoformat(row['claimed_at'])
        if type(row['schema']) is not int or local(original).date() != day or row != {
            **new_claim(day, slot, row['claim_id'], row['source_sha'], original),
            'result': row['result'],
        }:
            raise ValueError('claim record')
        if row['result'] is not None:
            result = row['result']
            when = datetime.fromisoformat(result['recorded_at'])
            obs = scheduled.load_observation('lighthouse', json.dumps(result['observation']))
            if (set(result) != {'run_id', 'recorded_at', 'mode', 'observation'}
                    or not NUMBER.fullmatch(result['run_id']) or local(when).date() != day
                    or when < original or obs['slot'] != row['slot'] or obs['status'] != 'written'
                    or result['mode'] not in ('claimed', 'recover_rules_only')
                    or ((result['run_id'] == row['claim_id']) != (result['mode'] == 'claimed'))
                    or (result['mode'] == 'recover_rules_only' and obs['model']['mode'] != 'deterministic')):
                raise ValueError('result record')
        return row
    except (ValueError, TypeError, KeyError, AttributeError) as exc:
        raise Stop('invalid_claim') from exc


def row_path(root, day, slot):
    if slot not in SLOTS or type(day) is not date:
        raise ValueError('slot path')
    parts = [*ROOT.parts, day.isoformat(), slot + '.json']
    path = root
    for part in parts:
        path = path / part
        if path.is_symlink():
            raise Stop('unsafe_path')
    return path


def write_row(root, day, slot, row, *, create):
    path = row_path(root, day, slot)
    path.parent.mkdir(parents=True, exist_ok=True)
    data = json.dumps(row, sort_keys=True, indent=2) + '\n'
    if len(data.encode()) > 4096:
        raise Stop('invalid_claim')
    with path.open('x' if create else 'w', encoding='utf-8') as f:
        f.write(data)
    return path.relative_to(root).as_posix()


def provider_env(env, today):
    """A key is never billing approval; absent, malformed and stale fail closed."""
    allowed = {}
    for name in ('GEMINI', 'GROQ'):
        tag = 'SARAB_' + name + '_FREE_'
        try:
            until = date.fromisoformat(env.get(tag + 'UNTIL', ''))
        except ValueError:
            continue
        if (env.get(tag + 'CONFIRMED') != 'yes' or not env.get(name + '_API_KEY')
                or not timedelta() <= until - today <= timedelta(days=30)):
            continue
        if name == 'GEMINI' and not gemini.PRICING_REVIEW <= today <= gemini.RECHECK_AFTER:
            continue
        if name == 'GROQ' and env.get('GROQ_MODEL', '') not in ('', groq.DEFAULT_MODEL):
            continue  # No unchecked override or model substitution.
        allowed[name + '_API_KEY'] = env[name + '_API_KEY']
        allowed[tag + 'CONFIRMED'] = 'yes'
    return allowed


ROUTE_URL = {'groq': groq.URL, 'gemini-story': gemini.URLS['story'],
             'gemini-critique': gemini.URLS['critique']}


def provider_command(route):
    if route not in ROUTE_URL:
        raise Stop('request_budget')
    return ['timeout', '--foreground', '--signal=KILL', '12s', sys.executable,
            '-m', 'sarab.deep', 'provider-io', route]


def worker_transport(url, *, allowed, body, headers, limit, timeout):
    route = next((name for name, endpoint in ROUTE_URL.items() if endpoint == url), '')
    is_groq = route == 'groq'
    if not route or url not in allowed or limit != 64_000 or timeout != 12:
        raise Stop('request_budget')
    token = headers.get('Authorization' if is_groq else 'x-goog-api-key', '')
    if is_groq:
        if not token.startswith('Bearer '):
            raise Stop('request_budget')
        token = token[7:]
    if not token or len(token) > 1024 or any(ord(c) < 33 or ord(c) > 126 for c in token):
        raise Stop('request_budget')
    payload = json.dumps(body, ensure_ascii=False).encode()
    if len(payload) > BODY_LIMIT:
        raise Stop('request_budget')
    env = {k: v for k, v in os.environ.items() if k in ('PATH', 'LANG', 'LC_ALL')}
    env.update(SARAB_PROVIDER_PIPE='1', SARAB_PROVIDER_TOKEN=token, PYTHONNOUSERSITE='1')
    try:
        result = subprocess.run(provider_command(route), input=payload, env=env,
                                capture_output=True, check=True, timeout=13)
    except (OSError, subprocess.SubprocessError) as exc:
        raise Stop('provider_io_unconfirmed') from exc
    if len(result.stdout) > limit:
        raise Stop('provider_io_unconfirmed')
    return result.stdout


def provider_io(route, env, read_stream, write_stream, transport=network.read):
    if route not in ROUTE_URL or env.get('SARAB_PROVIDER_PIPE') != '1':
        raise Stop('provider_io_unconfirmed')
    token = env.get('SARAB_PROVIDER_TOKEN', '')
    if not token or len(token) > 1024 or any(ord(c) < 33 or ord(c) > 126 for c in token):
        raise Stop('provider_io_unconfirmed')
    blob = read_stream.read(BODY_LIMIT + 1)
    if len(blob) > BODY_LIMIT:
        raise Stop('request_budget')
    body = json.loads(blob)
    url = ROUTE_URL[route]
    is_groq = route == 'groq'
    if not bounded_body(body, is_groq):
        raise Stop('request_budget')
    headers = {'Authorization': 'Bearer ' + token} if is_groq else {'x-goog-api-key': token}
    raw = transport(url, allowed={url}, body=body, headers=headers, limit=64_000, timeout=12)
    if len(raw) > 64_000:
        raise Stop('provider_io_unconfirmed')
    write_stream.write(raw)


def bounded_body(body, is_groq):
    if not isinstance(body, dict) or len(json.dumps(body, ensure_ascii=False).encode()) > BODY_LIMIT:
        return False
    if is_groq:
        return body.get('max_completion_tokens') == 512 and body.get('model') == groq.DEFAULT_MODEL
    config = body.get('generationConfig')
    return isinstance(config, dict) and config.get('maxOutputTokens') == 512


class Budget:
    """Transport boundary. Ceiling holds even on timeout/rejection."""
    endpoints = {groq.URL, *gemini.URLS.values()}

    def __init__(self, guard, transport=None):
        self.guard = guard
        self.live = transport is None
        self.transport = worker_transport if self.live else transport
        self.count = 0
        self.calls = {'gemini': 0, 'groq': 0}
        self.last_sent = False

    def __call__(self, url, *, allowed, body, headers, limit, timeout):
        self.last_sent = False
        target = 'groq' if url == groq.URL else 'gemini'
        if (url not in self.endpoints or url not in allowed or timeout != 12 or limit != 64_000
                    or not bounded_body(body, target == 'groq')
                    or self.count >= REQUEST_LIMIT or self.calls[target] >= 2):
            raise Stop('request_budget')
        self.guard()
        self.count += 1
        self.calls[target] += 1
        self.last_sent = True  # This records entering transport, not receiving a response.
        return self.transport(url, allowed=allowed, body=body, headers=headers, limit=limit, timeout=timeout)


class RemoteHead:
    """Only read the configured main tip; no Git mutation or shell execution."""
    def __init__(self, root, env):
        self.root = root
        self.env = {k: v for k, v in env.items() if k in ('PATH', 'HOME', 'LANG', 'LC_ALL')}
        name = env.get('GITHUB_REPOSITORY', '')
        if not re.fullmatch(r'[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+', name):
            raise Stop('git_origin')
        self.url = 'https://github.com/' + name
        if self._read(['remote', 'get-url', 'origin']) not in (self.url, self.url + '.git'):
            raise Stop('git_origin')

    def _read(self, args):
        try:
            return subprocess.run(['git', *args], cwd=self.root, env=self.env, text=True,
                                  capture_output=True, check=True, timeout=8).stdout.strip()
        except (OSError, subprocess.SubprocessError) as exc:
            raise Stop('git_unconfirmed') from exc

    def __call__(self):
        data = self._read(['ls-remote', '--exit-code', 'origin', 'refs/heads/main']).split('\t')
        if len(data) != 2 or not SHA.fullmatch(data[0]) or data[1] != 'refs/heads/main':
            raise Stop('git_unconfirmed')
        return data[0]


def now_utc():
    return datetime.now(timezone.utc)


def admission(env):
    ident = env.get('GITHUB_RUN_ID', '')
    if (env.get('GITHUB_EVENT_NAME') != 'schedule' or env.get('GITHUB_REF') != 'refs/heads/main'
            or env.get('CLOCK') != CLOCK or not NUMBER.fullmatch(ident)):
        raise Stop('bad_metadata')
    if env.get('GITHUB_RUN_ATTEMPT') != '1':
        raise Stop('retry_suppressed')
    if env.get('SARAB_DEEP_CATCHUP_DISABLED', '').lower() == 'yes':
        raise Stop('catchup_disabled')
    if env.get('SARAB_DEEP_SPLIT_BUDGET_CONFIRMED') != 'yes':
        raise Stop('runner_budget_unconfirmed')
    if env.get('SARAB_DEEP_PAGES_CONFIRMED') != 'yes':
        raise Stop('pages_target_unconfirmed')
    return ident


def local_guard(root, day, now, deadline=time(23, 57)):
    clock = local(now())
    if clock.date() != day or clock.time() >= deadline:
        raise Stop('day_closed')
    switch = root/'KILL_SWITCH'
    if switch.is_symlink() or run.paused(switch):
        raise Stop('paused')


def safe_public(root):
    public = root/'public'
    if public.is_symlink() or any((public/f).is_symlink() for f in FILES):
        raise Stop('unsafe_path')
    return public


def plan(root, head, env, *, now=now_utc):
    ident = admission(env)
    if not SHA.fullmatch(head):
        raise Stop('bad_metadata')
    when = now()
    clock = local(when)
    if not time(8, 43) <= clock.time() < time(23, 50):
        raise Stop('outside_window')
    day = clock.date()
    local_guard(root, day, now)
    data = state.load(safe_public(root))
    rows = {slot: read_row(root, day, slot) for slot in SLOTS}
    done = {s for s in SLOTS if any(r['id'] == f'{day}/{s}' for r in data['runs'])}
    action, slot = choose(when, rows, done)
    if slot is None:
        raise Stop(action)
    if action == 'claim':
        row = new_claim(day, slot, ident, head, when)
        write_row(root, day, slot, row, create=True)
        claim_state = 'claimed'
    else:
        row = rows[slot]
        if row['claim_id'] == ident:
            raise Stop('retry_suppressed')
        claim_state = action
    return {'claim_id': row['claim_id'], 'claim_state': claim_state, 'slot': row['slot'],
            'path': row_path(root, day, slot).relative_to(root).as_posix(), 'source_sha': head}


def validate_claim(root, env, now):
    ident = admission(env)
    slot, source = env.get('SLOT', ''), env.get('SOURCE_SHA', '')
    claim_id, action = env.get('CLAIM_ID', ''), env.get('CLAIM_STATE', '')
    if not state.slot_key(slot) or not SHA.fullmatch(source) or not NUMBER.fullmatch(claim_id):
        raise Stop('invalid_claim')
    day, lane = date.fromisoformat(slot[:10]), slot[11:]
    local_guard(root, day, now)
    row = read_row(root, day, lane)
    if not row or row['result'] or row['claim_id'] != claim_id:
        raise Stop('invalid_claim')
    age = now() - datetime.fromisoformat(row['claimed_at'])
    if age < timedelta() or (action == 'claimed' and (claim_id != ident or source != row['source_sha'])):
        raise Stop('invalid_claim')
    if (action not in ('claimed', 'recover_rules_only') or
            action == 'recover_rules_only' and (claim_id == ident or age < CLAIM_WAIT)):
        raise Stop('invalid_claim')
    return day, lane, row


def observe(root, output, base, env, *, now=now_utc, remote=None, task=run.run, budget_factory=Budget):
    if not SHA.fullmatch(base):
        raise Stop('bad_metadata')
    day, lane, row = validate_claim(root, env, now)
    if remote is None:
        remote = RemoteHead(root, env)
    def guard():
        local_guard(root, day, now)
        if remote() != base:
            raise Stop('base_moved')
    guard()
    run.site.stage(safe_public(root), output)
    budget = budget_factory(guard)
    out = task(output, root/'KILL_SWITCH', now=now(), slot=lane,
               model=env['CLAIM_STATE'] == 'claimed', env=provider_env(env, day),
               model_transport=budget, live_model_transport=budget.live)
    if out['status'] != 'written' or out.get('id') != row['slot']:
        raise Stop('slot_write_not_staged')
    guard()
    data = (output/'snapshot.json').read_bytes()
    return {'observation': scheduled.observation('lighthouse', out), 'requests': budget.count,
            'snapshot_sha256': hashlib.sha256(data).hexdigest(), 'reason': 'output_staged'}


def check_snapshot(public, incoming, digest, obs):
    if not re.fullmatch('[a-f0-9]{64}', digest) or incoming.is_symlink() or not incoming.is_file():
        raise Stop('invalid_artifact')
    if {p.name for p in incoming.parent.iterdir()} != {'snapshot.json'}:
        raise Stop('invalid_artifact')
    with incoming.open('rb') as stream:
        data = stream.read(state.VAR_MAX + 1)
    if len(data) > state.VAR_MAX or hashlib.sha256(data).hexdigest() != digest:
        raise Stop('invalid_artifact')
    before, after = state.load(public), state.decode(data)
    runs, episodes = after['runs'], after['episodes']
    if (after['total'] != before['total'] + 1 or not runs or not episodes
            or after['pulses'] != before['pulses'] or runs[:-1] != before['runs'][-(state.MAX_RUNS-1):]
            or episodes[:-1] != before['episodes'][-(state.MAX_EPISODES-1):]
            or runs[-1]['id'] != obs['slot'] or runs[-1]['mode'] != obs['model']['mode']
            or any(r['id'] == obs['slot'] for r in before['runs'])):
        raise Stop('invalid_artifact')
    for role, pick in obs['model']['selection'].items():
        actual = runs[-1][role]
        if (pick is not None and actual != 'selected:' + pick['provider']) or (pick is None and actual.startswith('selected')):
            raise Stop('invalid_artifact')
    return after


def finalize(root, incoming, pages, env, *, now=now_utc):
    day, lane, row = validate_claim(root, env, now)
    obs = scheduled.load_observation('lighthouse', env.get('OBSERVATION', ''))
    count = env.get('REQUESTS', '')
    if (not obs or obs['status'] != 'written' or obs['slot'] != row['slot'] or count not in ('0','1','2','3','4')
            or env['CLAIM_STATE'] == 'recover_rules_only' and (count != '0' or obs['model']['mode'] != 'deterministic')):
        raise Stop('invalid_artifact')
    attempts = sum(item.get('transport') == 'provider'
                   for trace in obs['model']['tasks'].values() for item in trace)
    if attempts != int(count) or any(item.get('transport') == 'fixture'
            for trace in obs['model']['tasks'].values() for item in trace):
        raise Stop('invalid_artifact')
    public = safe_public(root)
    after = check_snapshot(public, incoming, env.get('SNAPSHOT_SHA256', ''), obs)
    local_guard(root, day, now)
    run.site.publish(public, after)
    run.site.stage(public, pages)
    row['result'] = {'run_id': env['GITHUB_RUN_ID'], 'recorded_at': stamp(now()),
                     'observation': obs, 'mode': env['CLAIM_STATE']}
    path = write_row(root, day, lane, row, create=False)
    return {'path': path, 'reason': 'final_staged'}


def write_outputs(**fields):
    with Path(os.environ['GITHUB_OUTPUT']).open('a', encoding='utf-8') as stream:
        for key, value in fields.items():
            stream.write(f'{key}={json.dumps(value, separators=(",", ":")) if isinstance(value, dict) else value}\n')


def deploy_check(root, slot, *, now=now_utc, env=os.environ):
    if env.get('SARAB_DEEP_CATCHUP_DISABLED', '').lower() == 'yes':
        raise Stop('catchup_disabled')
    if env.get('SARAB_DEEP_PAGES_CONFIRMED') != 'yes':
        raise Stop('pages_target_unconfirmed')
    if not state.slot_key(slot):
        raise Stop('deploy_metadata')
    local_guard(root, date.fromisoformat(slot[:10]), now, deadline=time(23, 58))


REASONS = frozenset(('bad_metadata', 'retry_suppressed', 'catchup_disabled', 'outside_window',
                     'paused', 'no_due_slot', 'claim_pending', 'runner_budget_unconfirmed', 'pages_target_unconfirmed', 'git_origin', 'git_unconfirmed',
                     'base_moved', 'unsafe_path', 'invalid_claim', 'claim_push_unconfirmed',
                     'claim_confirmed', 'stale_claim_rules_only', 'slot_write_not_staged',
                     'output_staged', 'final_push_unconfirmed', 'committed', 'ready_for_pages',
                     'unexpected_diff', 'day_closed', 'invalid_artifact', 'final_staged'))


def receipt(env, now):
    if (env.get('GITHUB_EVENT_NAME') != 'schedule' or env.get('CLOCK') != CLOCK
            or env.get('GITHUB_REF') != 'refs/heads/main'):
        raise Stop('bad_metadata')
    ident, attempt = (env.get(k, '') for k in ('GITHUB_RUN_ID', 'GITHUB_RUN_ATTEMPT'))
    if not NUMBER.fullmatch(ident) or not NUMBER.fullmatch(attempt):
        raise Stop('bad_metadata')
    jobs = {key: env.get(key.upper(), 'skipped') for key in ('claim', 'execute', 'persist', 'deploy')}
    if not all(value in scheduled.JOBS for value in jobs.values()):
        raise Stop('bad_metadata')
    row = {'schema': 2, 'workflow': 'lighthouse-deep', 'event': 'schedule', 'cron_utc': CLOCK,
           'run_id': ident, 'attempt': int(attempt), 'observed_at_utc': stamp(now), 'jobs': jobs,
           'reason': 'retry_suppressed' if attempt != '1' else 'no_valid_observation',
           'slot': None, 'claim_id': None, 'claim_state': None, 'claim_head': None, 'source_sha': None,
           'git_commit': None, 'git_write': 'unconfirmed', 'pages': 'unconfirmed',
           'requests_started': None, 'model': None}
    if attempt != '1':
        row['git_write'] = 'not_attempted'
        return row
    fields = {key: env.get(key.upper(), '') for key in ('slot', 'claim_id', 'claim_state', 'source_sha',
                                                       'git_commit', 'reason', 'requests', 'claim_head')}
    rules = {'slot': state.slot_key, 'claim_id': NUMBER.fullmatch, 'source_sha': SHA.fullmatch,
             'git_commit': SHA.fullmatch, 'claim_head': SHA.fullmatch, 'reason': REASONS.__contains__,
             'claim_state': {'claimed', 'recover_rules_only'}.__contains__,
             'requests': {'0', '1', '2', '3', '4'}.__contains__}
    if any(v and not rules[k](v) for k, v in fields.items()):
        return row
    try:
        obs = scheduled.load_observation('lighthouse', env.get('OBSERVATION', ''))
    except (ValueError, TypeError, KeyError, AttributeError):
        return row
    if jobs['claim'] != 'success' or not fields['claim_head']:
        fields['claim_id'] = fields['claim_state'] = fields['claim_head'] = ''
    if fields['claim_state'] and (not fields['claim_id'] or not fields['slot'] or not fields['source_sha']
            or ((fields['claim_id'] == ident) != (fields['claim_state'] == 'claimed'))):
        return row
    if obs and (obs['slot'] != fields['slot'] or obs['status'] != 'written' or not fields['claim_state']
                or not fields['requests'] or (fields['claim_state'] == 'recover_rules_only'
                    and (obs['model']['mode'] != 'deterministic' or fields['requests'] != '0'))):
        return row
    if fields['git_commit'] and not obs:
        return row
    requests = int(fields['requests']) if fields['requests'] else None
    if obs:
        transport_count = sum(i.get('transport') == 'provider' for r in obs['model']['tasks'].values() for i in r)
        if transport_count != requests or any(i.get('transport') == 'fixture' for r in obs['model']['tasks'].values() for i in r):
            return row
    row.update({k: v for k, v in fields.items() if v and k != 'requests'})
    row['requests_started'] = requests
    if obs:
        row['model'] = obs['model']
    if row['git_commit']:
        row['git_write'] = 'confirmed'
    elif row['reason'] in {'paused', 'base_moved', 'catchup_disabled', 'outside_window',
                           'claim_pending', 'no_due_slot', 'runner_budget_unconfirmed',
                           'pages_target_unconfirmed'} and obs is None:
        row['git_write'] = 'not_attempted'
    if jobs['deploy'] == 'success' and row['git_commit']:
        row['pages'] = 'deployed'
    elif jobs['deploy'] in ('skipped', 'cancelled', 'failure'):
        row['pages'] = jobs['deploy']
    return row


def emit_receipt(path, env):
    payload = json.dumps(receipt(env, now_utc()), sort_keys=True, indent=2) + '\n'
    if len(payload.encode()) > 4096:
        raise Stop('invalid_claim')
    with path.open('x', encoding='utf-8') as out:
        out.write(payload)
    if env.get('GITHUB_STEP_SUMMARY'):
        with Path(env['GITHUB_STEP_SUMMARY']).open('a', encoding='utf-8') as out:
            out.write('### Scheduled deep outcome (see JSON artifact)\n\n```json\n' + payload + '```\n')

def main():
    parser = argparse.ArgumentParser()
    cmd = parser.add_subparsers(dest='cmd', required=True)
    cmd.add_parser('plan').add_argument('head')
    obs = cmd.add_parser('observe'); obs.add_argument('output', type=Path); obs.add_argument('base')
    final = cmd.add_parser('finalize'); final.add_argument('incoming', type=Path); final.add_argument('pages', type=Path)
    cmd.add_parser('receipt').add_argument('path', type=Path)
    cmd.add_parser('deploy-check').add_argument('slot')
    cmd.add_parser('day-check').add_argument('slot')
    cmd.add_parser('provider-io').add_argument('route', choices=tuple(ROUTE_URL))
    args = parser.parse_args()
    root, env = Path.cwd(), os.environ
    if args.cmd == 'provider-io':
        try:
            if sys.stdin.isatty() or sys.stdout.isatty():
                raise Stop('provider_io_unconfirmed')
            provider_io(args.route, env, sys.stdin.buffer, sys.stdout.buffer)
        except Exception:
            raise SystemExit(1) from None
        return
    try:
        if args.cmd == 'plan':
            write_outputs(**plan(root, args.head, env))
        elif args.cmd == 'observe':
            write_outputs(**observe(root, args.output, args.base, env))
        elif args.cmd == 'finalize':
            write_outputs(**finalize(root, args.incoming, args.pages, env))
        elif args.cmd == 'deploy-check':
            deploy_check(root, args.slot)
        elif args.cmd == 'day-check':
            if not state.slot_key(args.slot):
                raise Stop('bad_metadata')
            local_guard(root, date.fromisoformat(args.slot[:10]), now_utc)
        else:
            emit_receipt(args.path, env)
    except Stop as exc:
        reason = str(exc)
        if args.cmd in ('plan', 'observe', 'finalize'):
            write_outputs(reason=reason)
        if args.cmd == 'plan' and reason in ('outside_window', 'no_due_slot', 'claim_pending', 'paused',
                'retry_suppressed', 'catchup_disabled', 'runner_budget_unconfirmed', 'pages_target_unconfirmed'):
            return
        raise SystemExit(reason) from None
    except (OSError, ValueError, KeyError, TypeError):
        raise SystemExit('deep_validation_or_io') from None


if __name__ == '__main__':
    main()
