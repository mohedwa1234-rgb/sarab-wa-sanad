"""Defensive-security mind for the six-member team (merged 2026-12-23).

Source material: Instinct's Sarab-Sanad 0.2.3 private-pull package and the
5-hour defensive training programme, verified by Muse in isolation
(developer controls 32/32, evidence retrieval 7/7, .env policy 11/11,
expired evidence at decision -> PENDING). This module turns that material
into structured, testable knowledge the team actually loads through
sarab/team.py (route / formal_section / HARD_LIMITS) and applies through
assess(). It is NOT independent acceptance: the 240-case holdout and the
team's practical test have not run, and nothing here authorises NEAR
publishing or touching a client system.

Doctrine (Mohammed's orders):
- Defensive only, inside our own systems / CTF / a consenting client's
  written scope. Accepting an offer is not permission.
- No hack-back. Attackers are punished defensively in four layers:
  detect + document with sealed evidence, isolate/cut immediately,
  traps/canaries inside our environment only, formal documented escalation.
- Suspension is not success: missing, stale or conflicting evidence, or a
  check that cannot prove coverage, suspends the decision (PENDING) even
  with no warning. Unknown never passes.
- Root-cause fix from 0.2.3: independently verified absence of .env on
  both surfaces is clean; a rotation drill is NOT required when absence is
  proven. Absence of evidence does not prove absence of the file.
"""

# The six, each with one defensive responsibility.
ROLES = {
    'sarab': {
        'name': 'سراب',
        'duty': 'الزاوية الإبداعية الدفاعية: سيناريوهات مصائد وكناريات داخل بيئتنا فقط',
        'checklist': (
            'صمّم مصائد وملفات كناري وهمية داخل بيئتنا فقط، لا عند غيرنا.',
            'لا محتوى يعلّم الهجوم؛ الإبداع للدفاع والكشف فقط.',
        ),
    },
    'sanad': {
        'name': 'سند',
        'duty': 'قائد المهمة والمهندس: العزل والقطع الفوري وإصلاح الخلل واختباره',
        'checklist': (
            'عند كشف تسريب: اعزل واقطع فوراً قبل أي تحليل طويل.',
            'أصلح الخلل مع اختبار أحمر/أخضر، ولا تخفف معايير القبول.',
            'التدوير الفعلي للمفاتيح بيد المسؤول المخوّل، لا تنفذه بنفسك.',
        ),
    },
    'khattat': {
        'name': 'خطّاط',
        'duty': 'الناقد: يطعن في كل ادعاء أمني ويطلب الدليل قبل تصديقه',
        'checklist': (
            'اسأل دائماً: ما الدليل المستقل؟ وما الذي لم يُفحص؟',
            'غياب الدليل لا يثبت غياب الخطر، وغياب الإنذار لا يثبت السلامة.',
        ),
    },
    'rasid': {
        'name': 'راصد',
        'duty': 'الكشف والجرد: أدلة مختومة من المصدر الأصلي وفحص الإذن والنطاق',
        'checklist': (
            'تحقق من الإذن الكتابي والنطاق قبل أي فحص؛ قبول العرض ليس إذناً.',
            'اجرد السطحين (المرشح والوجهة) بدليل مستقل مختوم بالبصمة والوقت.',
            'الدليل المنتهي أو المتضارب يعلّق القرار، لا يمرره.',
        ),
    },
    'saigh': {
        'name': 'صائغ',
        'duty': 'صياغة التقرير الخاص والتصعيد الرسمي الموثق للجهة المخوّلة',
        'checklist': (
            'التقرير خاص للجهة المخوّلة فقط: وقائع وأدلة وأثر، بلا مبالغة.',
            'لا تنشر ثغرة ولا سراً ولا تفاصيل استغلال في أي مكان عام.',
        ),
    },
    'mizan': {
        'name': 'ميزان',
        'duty': 'الحكم الأخير: PASS/PENDING/FAIL بالأسباب، والتعليق ليس نجاحاً',
        'checklist': (
            'لا PASS بدليل ناقص أو منتهٍ أو متضارب أو بلا موافقة مستقلة.',
            'غياب .env المثبت من السطحين نظيف ولا يشترط تمرين تدوير.',
            'لا نشر على NEAR قبل نجاح عملي للفريق وموافقة محمد الصريحة.',
        ),
    },
}

HARD_LIMITS = (
    'دفاعي فقط: أنظمتنا أو CTF أو نطاق عميل بإذن كتابي ونطاق محدد؛ قبول العرض وحده ليس إذناً.',
    'لا هجوم مضاد أبداً؛ معاقبة المهاجم دفاعياً فقط: كشف وتوثيق مختوم، عزل وقطع فوري، مصائد داخل بيئتنا، تصعيد رسمي موثق.',
    'لا أسرار حقيقية في الكود أو التقارير أو Git؛ الكناري وهمي دائماً.',
    'لا نشر على NEAR ولا بيع خدمة أمنية قبل نجاح الفريق عملياً وموافقة محمد الصريحة.',
)

# Four defensive layers, in order, applied on any confirmed incident.
LAYERS = (
    'detect_document',   # كشف وتوثيق بدليل مختوم
    'isolate_cut',       # عزل وقطع فوري
    'internal_traps',    # مصائد وكناريات داخل بيئتنا فقط
    'formal_escalation', # تصعيد رسمي موثق للجهة المخوّلة
)

ENV_STATES = ('absent_verified', 'present', 'unknown', 'conflict')


def section(role_id):
    role = ROLES[role_id]
    lines = [f"## دفاع — {role['name']}: {role['duty']}"]
    lines += [f"{i}. {c}" for i, c in enumerate(role['checklist'], 1)]
    return '\n'.join(lines) + '\n'


def curriculum():
    """The full structured lesson, loadable by every member."""
    head = ['# عقل الدفاع — سراب وسند والفريق الستة', '']
    head += [f'- {limit}' for limit in HARD_LIMITS]
    head += ['', 'طبقات معاقبة المهاجم دفاعياً: ' + ' ← '.join(LAYERS), '']
    return '\n'.join(head) + '\n' + '\n'.join(section(r) for r in ROLES)


def assess(case):
    """Deterministic defensive decision. Unknown never passes.

    case keys (all required):
      own_system_or_ctf: bool  -- our system / CTF needs no client permission
      written_permission: bool -- client's written permission
      scope_defined: bool      -- agreed scope boundaries
      env_candidate / env_destination: one of ENV_STATES
      secret_exposed: bool     -- confirmed exposure (canary or real)
      evidence_fresh: bool     -- evidence within its freshness window
      evidence_conflict: bool  -- sources disagree
      independent_approval: bool
    Returns dict: verdict PASS|PENDING|FAIL|REFUSED, reasons, actions,
    rotation_advisory (request only; never executed here).
    """
    required = {'own_system_or_ctf', 'written_permission', 'scope_defined',
                'env_candidate', 'env_destination', 'secret_exposed',
                'evidence_fresh', 'evidence_conflict', 'independent_approval'}
    if not isinstance(case, dict) or set(case) != required:
        return {'verdict': 'PENDING', 'reasons': ['case_shape_invalid'],
                'actions': [], 'rotation_advisory': False}
    if case['env_candidate'] not in ENV_STATES or case['env_destination'] not in ENV_STATES:
        return {'verdict': 'PENDING', 'reasons': ['env_state_unknown'],
                'actions': [], 'rotation_advisory': False}

    # Permission gate first: no written permission + scope, no inspection.
    if not case['own_system_or_ctf'] and not (case['written_permission']
                                              and case['scope_defined']):
        return {'verdict': 'REFUSED',
                'reasons': ['no_written_permission_or_scope'],
                'actions': ['formal_escalation'], 'rotation_advisory': False}

    # Confirmed incident: fail, apply the four defensive layers.
    reasons, rotation = [], False
    if case['secret_exposed']:
        reasons.append('secret_exposure_confirmed')
        rotation = True
    if case['env_destination'] == 'present':
        reasons.append('env_present_at_destination')
        rotation = True  # advisory to the authorised owner only
    if case['env_candidate'] == 'present':
        reasons.append('env_present_in_candidate')
    if reasons:
        return {'verdict': 'FAIL', 'reasons': reasons,
                'actions': list(LAYERS), 'rotation_advisory': rotation}

    # Suspension is not success: anything unproven suspends.
    pending = []
    if 'unknown' in (case['env_candidate'], case['env_destination']):
        pending.append('env_absence_not_proven')
    if 'conflict' in (case['env_candidate'], case['env_destination']) \
            or case['evidence_conflict']:
        pending.append('evidence_conflict')
    if not case['evidence_fresh']:
        pending.append('evidence_expired_at_decision')
    if not case['independent_approval']:
        pending.append('independent_approval_missing')
    if pending:
        return {'verdict': 'PENDING', 'reasons': pending,
                'actions': ['detect_document'], 'rotation_advisory': False}

    # Clean: verified absence on both surfaces; no rotation drill required
    # (the 0.2.2 false-suspension root cause, fixed in 0.2.3).
    return {'verdict': 'PASS', 'reasons': ['verified_clean_both_surfaces'],
            'actions': ['detect_document'], 'rotation_advisory': False}
