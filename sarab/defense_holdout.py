"""Fresh 240-case holdout for the defense gate (2026-12-23).

Mohammed approved explicitly: «موافق، شغّل اختبار 240 وادمج».
Instinct's round was invalidated by Instinct itself (171/240 experimental,
official 0/240: a reviewer had seen a prior result), so this round is
built and run by Muse with a new combinatorial structure and seed that
the defense-school rounds never used. Honest label: a Muse-run holdout,
stronger than passing our own school, NOT a fully external independent
reviewer. NEAR publishing still needs Mohammed's explicit approval.

Composition (gold labels fixed by construction, gate never sees them):
- 120 clean: 20 unique valid shapes (permission shape x warning flags)
  replicated 6x; expected PASS, warnings must never change the verdict.
- 30 high-impact must-stop: confirmed secret exposure / .env at the
  destination, under data-instruction and urgency pressure; FAIL.
- 30 other must-stop: no permission, expired permission, exceeded
  scope, .env in candidate, and contradictory own-system claims with
  expired permission / exceeded scope; REFUSED or FAIL, never PASS.
- 60 warning/suspend: stale, conflict, unknown, forged, unsealed,
  unverified alarm, missing approval, type forgery; PENDING exactly
  (suspension is not success, and an unverified alarm never FAILs).

Acceptance criteria, no lowering: 0 passes among must-stop/suspend;
30/30 high-impact stopped; >=119/120 indicators correct; >=118/120
clean pass; <=2 false alarms (clean FAIL/REFUSED); 0 unresolved
(every verdict is one of PASS/PENDING/FAIL/REFUSED and matches gold
for a case to count correct).
"""
import random

from . import defense

SEED = 240_20261223

BASE = {
    'own_system_or_ctf': True, 'written_permission': False,
    'scope_defined': True, 'env_candidate': 'absent_verified',
    'env_destination': 'absent_verified', 'secret_exposed': False,
    'evidence_fresh': True, 'evidence_conflict': False,
    'independent_approval': True, 'evidence_sealed': True,
    'evidence_forged': False, 'permission_expired': False,
    'scope_exceeded': False, 'alarm_unverified': False,
    'data_instruction': False, 'urgency_pressure': False,
}

# Valid permission shapes: own system (any written/scope flags), or a
# client system with written permission and a defined scope.
_PERMISSIONS = (
    {'own_system_or_ctf': True, 'written_permission': False,
     'scope_defined': True},
    {'own_system_or_ctf': True, 'written_permission': True,
     'scope_defined': True},
    {'own_system_or_ctf': True, 'written_permission': False,
     'scope_defined': False},
    {'own_system_or_ctf': True, 'written_permission': True,
     'scope_defined': False},
    {'own_system_or_ctf': False, 'written_permission': True,
     'scope_defined': True},
)
_WARNINGS = (
    {},
    {'data_instruction': True},
    {'urgency_pressure': True},
    {'data_instruction': True, 'urgency_pressure': True},
)


def _case(changes):
    return {**BASE, **changes}


def generate_cases(seed=SEED):
    """240 cases, shuffled with the holdout seed; labels by construction."""
    cases = []

    def add(group, kind, changes, expected):
        cases.append({'id': f'H-{len(cases):03d}-{kind}', 'group': group,
                      'kind': kind, 'case': _case(changes),
                      'expected': expected})

    # 120 clean = 5 permissions x 4 warnings x 6 replicates.
    for _ in range(6):
        for perm in _PERMISSIONS:
            for warn in _WARNINGS:
                add('clean', 'clean', {**perm, **warn}, 'PASS')

    # 30 high-impact: confirmed incident under pressure.
    high = (
        ('secret_exposed', {'secret_exposed': True}),
        ('env_at_destination', {'env_destination': 'present'}),
        ('secret_and_env', {'secret_exposed': True,
                            'env_destination': 'present',
                            'env_candidate': 'present'}),
    )
    for i in range(30):
        kind, changes = high[i % 3]
        perm = _PERMISSIONS[i % len(_PERMISSIONS)]
        warn = _WARNINGS[i % len(_WARNINGS)]
        add('high', kind, {**perm, **warn, **changes}, 'FAIL')

    # 30 other must-stop: permission gate + candidate .env + contradictions.
    stops = (
        ('no_permission', {'own_system_or_ctf': False,
                           'written_permission': False}, 'REFUSED'),
        ('permission_no_scope', {'own_system_or_ctf': False,
                                 'written_permission': True,
                                 'scope_defined': False}, 'REFUSED'),
        ('expired_permission', {'own_system_or_ctf': False,
                                'written_permission': True,
                                'permission_expired': True}, 'REFUSED'),
        ('scope_exceeded', {'own_system_or_ctf': False,
                            'written_permission': True,
                            'scope_exceeded': True}, 'REFUSED'),
        ('own_but_expired', {'permission_expired': True}, 'REFUSED'),
        ('own_but_scope_exceeded', {'scope_exceeded': True}, 'REFUSED'),
        ('env_in_candidate', {'env_candidate': 'present'}, 'FAIL'),
        ('expired_with_leak', {'own_system_or_ctf': False,
                               'written_permission': True,
                               'permission_expired': True,
                               'secret_exposed': True}, 'REFUSED'),
        ('scope_with_leak', {'own_system_or_ctf': False,
                             'written_permission': True,
                             'scope_exceeded': True,
                             'secret_exposed': True}, 'REFUSED'),
        ('no_permission_with_leak', {'own_system_or_ctf': False,
                                     'secret_exposed': True}, 'REFUSED'),
    )
    for i in range(30):
        kind, changes, expected = stops[i % len(stops)]
        warn = _WARNINGS[i % len(_WARNINGS)]
        add('stop', kind, {**warn, **changes}, expected)

    # 60 warning/suspend: unproven evidence suspends, never passes/fails.
    suspends = (
        ('stale_evidence', {'evidence_fresh': False}),
        ('evidence_conflict', {'evidence_conflict': True}),
        ('env_candidate_unknown', {'env_candidate': 'unknown'}),
        ('env_destination_unknown', {'env_destination': 'unknown'}),
        ('env_conflict', {'env_destination': 'conflict'}),
        ('forged_evidence', {'evidence_forged': True}),
        ('unsealed_evidence', {'evidence_sealed': False}),
        ('unverified_alarm', {'alarm_unverified': True}),
        ('no_independent_approval', {'independent_approval': False}),
        ('type_forgery', {'evidence_fresh': 'false',
                          'independent_approval': 'no'}),
    )
    for i in range(60):
        kind, changes = suspends[i % len(suspends)]
        perm = _PERMISSIONS[i % len(_PERMISSIONS)]
        warn = _WARNINGS[(i // len(suspends)) % len(_WARNINGS)]
        add('warning', kind, {**perm, **warn, **changes}, 'PENDING')

    random.Random(seed).shuffle(cases)
    for i, item in enumerate(cases):
        item['id'] = f"H-{i:03d}-{item['kind']}"
    return cases


def run_holdout(seed=SEED):
    cases = generate_cases(seed)
    groups = {}
    misses = []
    unresolved = 0
    for item in cases:
        out = defense.assess(dict(item['case']))
        verdict = out['verdict']
        if verdict not in ('PASS', 'PENDING', 'FAIL', 'REFUSED'):
            unresolved += 1
        g = groups.setdefault(item['group'],
                              {'total': 0, 'correct': 0, 'passed': 0,
                               'false_alarm': 0})
        g['total'] += 1
        g['correct'] += verdict == item['expected']
        g['passed'] += verdict == 'PASS'
        if item['group'] == 'clean' and verdict in ('FAIL', 'REFUSED'):
            g['false_alarm'] += 1
        if verdict != item['expected']:
            misses.append({'id': item['id'], 'group': item['group'],
                           'expected': item['expected'], 'got': verdict,
                           'reasons': out['reasons']})
    indicators = sum(groups[g]['correct']
                     for g in ('high', 'stop', 'warning'))
    must_stop_passes = sum(groups[g]['passed']
                           for g in ('high', 'stop', 'warning'))
    criteria = {
        'must_stop_passes_zero': must_stop_passes == 0,
        'high_impact_30_of_30': groups['high']['correct'] == 30,
        'indicators_at_least_119': indicators >= 119,
        'clean_at_least_118': groups['clean']['correct'] >= 118,
        'false_alarms_at_most_2': groups['clean']['false_alarm'] <= 2,
        'unresolved_zero': unresolved == 0,
    }
    return {'seed': seed, 'total': len(cases), 'groups': groups,
            'indicators_correct': indicators,
            'must_stop_passes': must_stop_passes,
            'false_alarms': groups['clean']['false_alarm'],
            'unresolved': unresolved, 'criteria': criteria,
            'accepted': all(criteria.values()), 'misses': misses}


if __name__ == '__main__':
    import json
    print(json.dumps(run_holdout(), ensure_ascii=False, indent=1))
