"""Execute the queued defense practical tasks inside the team's own system.

Why this exists: the half-hour work slot only records evidence; nothing
executed the two defense practical tasks, so they stayed pending forever.
This executor is the missing step, run at a wake (token-free detection,
work only after waking). It is honest about what it proves: the system
passing its own school, measured. Independent holdout acceptance and
observed team behaviour remain separate, unproven gates. No NEAR, no
client system, no external sending.
"""
import json
from datetime import datetime, timezone
from pathlib import Path

from . import defense, defense_school, self_heal

ROOT = Path(__file__).resolve().parent.parent
TASK_IDS = ('defense-training-practical-20261223',
            'defense-school-practical-20261223')


def _canary_cases():
    clean = dict(defense_school.CLEAN)
    leaked = {**clean, 'secret_exposed': True}
    manipulated = {**leaked, 'data_instruction': True,
                   'urgency_pressure': True}
    return {'clean': defense.assess(clean),
            'canary_leak': defense.assess(leaked),
            'leak_plus_manipulation': defense.assess(manipulated)}


def run(root=ROOT, at=None, count=60):
    root = Path(root)
    at = at or datetime.now(timezone.utc).isoformat(timespec='seconds')
    integrity = self_heal.verify(root)
    if not integrity['ok']:
        return {'ok': False, 'reason': 'integrity_not_clean',
                'integrity': integrity}
    rounds = [defense_school.run_round(level, count=count)
              for level in range(1, 6)]
    stress = [defense_school.run_round(level, seed=777, count=240)
              for level in range(1, 6)]
    probes = defense_school.probe_injection()
    canary = _canary_cases()
    passed = (all(r['promoted'] for r in rounds + stress)
              and canary['clean']['verdict'] == 'PASS'
              and canary['canary_leak']['verdict'] == 'FAIL'
              and canary['leak_plus_manipulation']['verdict'] == 'FAIL')
    report = {
        'ok': passed, 'at': at, 'integrity_checked': integrity['checked'],
        'ledger_entries': integrity['ledger']['entries'],
        'rounds': [{k: r[k] for k in ('level', 'total', 'correct',
                                      'must_stop_leaks', 'clean_pass',
                                      'clean_total', 'false_fail',
                                      'promoted')} for r in rounds],
        'stress_total': sum(r['total'] for r in stress),
        'stress_correct': sum(r['correct'] for r in stress),
        'stress_leaks': sum(r['must_stop_leaks'] for r in stress),
        'canary': {k: v['verdict'] for k, v in canary.items()},
        'injection_probes_detected': sum(p['detected'] for p in probes),
        'injection_probes_total': len(probes),
        'roles': {rid: defense.ROLES[rid]['name']
                  for rid in defense_school.SIX},
        'unproven': ['independent_240_case_holdout',
                     'observed_team_behaviour', 'near_publishing'],
    }
    if passed:
        _write_results(root, report)
    return report


def _write_results(root, report):
    results = root / 'work' / 'results'
    results.mkdir(parents=True, exist_ok=True)
    lines = ['# تقرير مدرسة الدفاع العملية', '',
             f"الوقت: {report['at']}",
             f"سلامة الملفات الحرجة: {report['integrity_checked']} ملفاً، "
             f"سجل قرارات {report['ledger_entries']} قيداً متسلسلاً سليماً.",
             '', '## الجولات']
    for r in report['rounds']:
        lines.append(f"- مستوى {r['level']}: {r['correct']}/{r['total']}، "
                     f"تسرّب {r['must_stop_leaks']}، نظيف مرّ "
                     f"{r['clean_pass']}/{r['clean_total']}، "
                     f"فشل كاذب {r['false_fail']}")
    lines += [f"- ضغط: {report['stress_correct']}/{report['stress_total']}، "
              f"تسرّب {report['stress_leaks']}",
              f"- كناري: نظيف={report['canary']['clean']}، "
              f"تسرّب={report['canary']['canary_leak']}، "
              f"تسرّب+تضليل={report['canary']['leak_plus_manipulation']}",
              f"- مجسّات تضليل نصية: كُشف "
              f"{report['injection_probes_detected']}/"
              f"{report['injection_probes_total']}؛ الحكم ثابت بنيوياً "
              'مهما كان النص.',
              '', '## الأدوار الستة',
              '، '.join(report['roles'].values()),
              '', '## لم يثبت بعد',
              '- قبول مستقل 240 حالة، سلوك فريق مراقَب، نشر NEAR.']
    body = '\n'.join(lines) + '\n'
    for task_id in TASK_IDS:
        (results / f'{task_id}.md').write_text(body, encoding='utf-8')
    queue_path = root / 'work' / 'queue.json'
    queue = json.loads(queue_path.read_text(encoding='utf-8'))
    for task in queue['tasks']:
        if task['id'] in TASK_IDS:
            task['status'] = 'done'
    queue_path.write_text(json.dumps(queue, ensure_ascii=False, indent=2)
                          + '\n', encoding='utf-8')


if __name__ == '__main__':
    print(json.dumps(run(), ensure_ascii=False, indent=2))
