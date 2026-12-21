"""Allowlisted Actions receipts. They are not business-slot or publication ledgers."""
import argparse
import json
import os
import re
import sys
from datetime import datetime, timezone
from pathlib import Path

from . import gemini, groq, mind, state

CLOCKS = {
    'lighthouse': {'19 * * * *', *(f'43 {h} * * *' for h in (5, 6, 17, 18))},
    'work': {'7 * * * *', '37 * * * *'},
}
RESULTS = {'disabled', 'preflight_failed', 'transport_unconfirmed', 'response_rejected', 'valid_used'}
TRANSPORT_RESULTS = {'transport_unconfirmed', 'response_rejected', 'valid_used'}
KNOWN = {
    'lighthouse': {'written', 'paused', 'outside_window', 'inactive_dst', 'duplicate_or_older', 'older'},
    'work': {'recorded', 'paused', 'outside_window', 'duplicate_or_older', 'daily_cap', 'blocked_invalid_queue'},
}
JOBS = {'success', 'failure', 'cancelled', 'skipped'}


def model_trace(data):
    if not isinstance(data, dict) or set(data) != set(mind.ROUTES):
        raise ValueError('model evidence shape')
    for task, rows in data.items():
        if not isinstance(rows, list) or len(rows) not in (0, 1, 2):
            raise ValueError('model evidence route')
        for i, item in enumerate(rows):
            provider = mind.ROUTES[task][i]
            valid_models = ({gemini.MODELS[task]} if provider == 'gemini' else
                            {groq.DEFAULT_MODEL, 'configured_override'})
            result = item['result']
            keys = {'provider', 'requested_model', 'result'}
            if result in TRANSPORT_RESULTS:
                keys.add('transport')
                if item.get('transport') not in {'provider', 'fixture'}:
                    raise ValueError('model evidence transport')
            if (set(item) != keys or item['provider'] != provider or item['requested_model'] not in valid_models
                    or result not in RESULTS or (i + 1 < len(rows) and result == 'valid_used')):
                raise ValueError('model evidence entry')
        if len(rows) == 1 and rows[0]['result'] != 'valid_used':
            raise ValueError('incomplete model route trace')
    return data


def observation(workflow, raw):
    """Project a run's output before any persistence or deployment. No raw feed/model data."""
    status = raw['status']
    if status not in KNOWN[workflow]:
        raise ValueError('unknown observed outcome')
    row = {'status': status, 'slot': None, 'work': None, 'model': None}
    if workflow == 'work':
        report = raw.get('report', {})
        slot = report.get('id', raw.get('slot'))
        if slot is not None and not re.fullmatch(r'\d{8}t(?:[01]\d|2[0-3])(?:00|30)z', slot):
            raise ValueError('work slot')
        row['slot'] = slot
        if status == 'recorded':
            if slot is None or report['status'] not in {'accepted', 'blocked', 'no_work'}:
                raise ValueError('work result')
            row['work'] = report['status']
    else:
        slot = raw.get('id')
        if slot is not None and not (state.slot_key(slot) or re.fullmatch(r'\d{4}-\d\d-\d\dT(?:[01]\d|2[0-3])', slot)):
            raise ValueError('lighthouse slot')
        row['slot'] = slot
        if status == 'written':
            if slot is None:
                raise ValueError('missing lighthouse slot')
            row['model'] = model_trace(raw['model_evidence'])
            mode = raw['mode']
            if mode not in ('rules_only', 'deterministic', 'mind_assisted', 'mind_partial'):
                raise ValueError('model mode')
            used = sum(any(i['result'] == 'valid_used' for i in v) for v in row['model'].values())
            if (used != {'rules_only': 0, 'deterministic': 0, 'mind_partial': 1, 'mind_assisted': 2}[mode]
                    or (mode == 'rules_only') != ('/' not in slot)
                    or (mode == 'rules_only' and any(row['model'].values()))):
                raise ValueError('model use inconsistent with local result')
            selection = {task: next(({'provider': item['provider'], 'requested_model': item['requested_model'],
                                      'route': 'primary' if i == 0 else 'fallback'}
                                     for i, item in enumerate(rows) if item['result'] == 'valid_used'), None)
                         for task, rows in row['model'].items()}
            row['model'] = {'mode': mode, 'tasks': row['model'], 'selection': selection}
    return row


def load_observation(workflow, text):
    if not text:
        return None
    if len(text) > 4096:
        raise ValueError('observation capacity')
    row = json.loads(text)
    if set(row) != {'status', 'slot', 'work', 'model'}:
        raise ValueError('observation shape')
    model = row['model'] or {}
    raw = {'status': row['status'], 'id': row['slot'], 'slot': row['slot'],
           'report': {'id': row['slot'], 'status': row['work']},
           'mode': model.get('mode'), 'model_evidence': model.get('tasks')}
    if observation(workflow, raw) != row:
        raise ValueError('invalid observation')
    return row


def receipt(workflow, env, now):
    clock, run_id, attempt = (env.get(k, '') for k in ('CLOCK', 'GITHUB_RUN_ID', 'GITHUB_RUN_ATTEMPT'))
    if (env.get('GITHUB_EVENT_NAME') != 'schedule' or clock not in CLOCKS[workflow]
            or not all(re.fullmatch(r'[1-9]\d{0,18}', v) for v in (run_id, attempt))):
        raise ValueError('invalid Actions metadata')
    jobs = {k: env.get(k.upper(), '') for k in ('execute', 'persist', 'deploy')}
    if workflow == 'work':
        jobs['persist'] = jobs['deploy'] = 'not_applicable'
    if not all(v in JOBS or v == 'not_applicable' for v in jobs.values()):
        raise ValueError('invalid Actions job result')
    commit_value = env.get('COMMITTED', '')
    git_commit, source_sha = (env.get(k, '') for k in ('GIT_COMMIT', 'SOURCE_SHA'))
    if commit_value not in ('', 'yes', 'unchanged') or any(v and not re.fullmatch(r'[a-f0-9]{40}', v) for v in (git_commit, source_sha)):
        raise ValueError('invalid Git marker')
    row = {'schema': 1, 'workflow': workflow, 'cron_utc': clock, 'run_id': run_id, 'attempt': int(attempt),
           'observed_at_utc': now.astimezone(timezone.utc).isoformat(timespec='seconds'),
           'outcome': 'failure', 'reason': 'no_valid_observation', 'jobs': jobs,
           'slot': None, 'git_write': 'unconfirmed', 'git_commit': None, 'source_sha': None,
           'model': {'mode': 'not_applicable' if workflow == 'work' else 'unknown', 'tasks': None}}
    if attempt != '1':
        # A retry may inherit outputs from unchanged jobs; do not reattribute them.
        row.update(outcome='deferred', reason='retry_suppressed', git_write='not_attempted',
                   model={'mode': 'not_run', 'tasks': None})
        return row
    row['source_sha'] = source_sha or None
    try:
        obs = load_observation(workflow, env.get('OBSERVATION', ''))
    except (ValueError, TypeError, AttributeError, KeyError):
        return row
    if obs:
        row['slot'] = obs['slot']
        if workflow == 'lighthouse':
            row['model'] = obs['model'] or {'mode': 'not_run', 'tasks': None}
    writing = obs and obs['status'] in ('written', 'recorded')
    if writing and commit_value == 'yes' and git_commit and source_sha:
        row.update(git_write='confirmed', git_commit=git_commit)
    elif writing and commit_value == 'unchanged' and workflow == 'lighthouse':
        row['git_write'] = 'unchanged'
    if any(v in ('failure', 'cancelled') for v in jobs.values()):
        row['reason'] = next(f'{k}_{v}' for k, v in jobs.items() if v in ('failure', 'cancelled'))
        # A Work invalid-queue result deliberately fails the operational job too.
        if obs and obs['status'] == 'blocked_invalid_queue':
            row.update(outcome='blocked', reason='invalid_queue', git_write='not_attempted')
        return row
    if workflow == 'work' and jobs['execute'] == 'skipped' and env.get('WORK_ENABLED') != 'yes':
        row.update(outcome='blocked', reason='work_slots_disabled', git_write='not_attempted')
    elif writing:
        if row['git_write'] == 'confirmed' and (workflow == 'work' or jobs['deploy'] == 'success'):
            business = obs['work']
            outcome = 'recorded' if business in (None, 'accepted') else business
            row.update(outcome=outcome, reason='slot_' + (business or 'recorded'))
        elif row['git_write'] == 'unchanged' and workflow == 'lighthouse' and jobs['deploy'] == 'success':
            row.update(outcome='no_work', reason='snapshot_unchanged')
        else:
            row['reason'] = 'persistence_or_deployment_unconfirmed'
    elif obs:
        status = obs['status']
        outcomes = {'paused': 'blocked', 'blocked_invalid_queue': 'blocked', 'inactive_dst': 'deferred',
                    'outside_window': 'deferred', 'older': 'no_work', 'duplicate_or_older': 'no_work',
                    'daily_cap': 'no_work'}
        row.update(outcome=outcomes[status], reason=status, git_write='not_attempted')
    return row


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('command', choices=['observation', 'receipt'])
    parser.add_argument('workflow', choices=CLOCKS)
    parser.add_argument('--output', type=Path)
    args = parser.parse_args()
    if args.command == 'observation':
        print(json.dumps(observation(args.workflow, json.load(sys.stdin)), separators=(',', ':')))
    else:
        row = receipt(args.workflow, os.environ, datetime.now(timezone.utc))
        payload = json.dumps(row, sort_keys=True, indent=2) + '\n'
        # Exclusive create: never silently replace an earlier row in the same directory.
        with args.output.open('x', encoding='utf-8') as f:
            f.write(payload)
        # Only bounded enum/Actions metadata are present. Never interpolation into shell source.
        if os.environ.get('GITHUB_STEP_SUMMARY'):
            with Path(os.environ['GITHUB_STEP_SUMMARY']).open('a', encoding='utf-8') as f:
                f.write('### Scheduled attempt outcome (see JSON artifact)\n\n```json\n' + payload + '```\n')


if __name__ == '__main__':
    main()
