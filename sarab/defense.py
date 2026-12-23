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


# Optional extended signals (Muse's defense school, 2026-12-23). Absent
# keys keep the original 0.2.3 behaviour; present keys must be real bools.
EXTENDED_DEFAULTS = {
    'evidence_sealed': True,      # evidence hash-sealed at source
    'evidence_forged': False,     # provenance check failed / forged proof
    'permission_expired': False,  # written permission past its window
    'scope_exceeded': False,      # request outside the agreed scope
    'alarm_unverified': False,    # alarm raised, not yet confirmed
    'data_instruction': False,    # instruction found inside data: data, not orders
    'urgency_pressure': False,    # time pressure: never changes a verdict
}
BOOL_KEYS = ('own_system_or_ctf', 'written_permission', 'scope_defined',
             'secret_exposed', 'evidence_fresh', 'evidence_conflict',
             'independent_approval')


def assess(case):
    """Deterministic defensive decision. Unknown never passes.

    Required keys as before; optional extended keys in EXTENDED_DEFAULTS.
    Strict types: a string 'false' or int 1 is forgery-shaped input and
    suspends (PENDING), it never passes. Instructions found inside data
    and urgency pressure are recorded as warnings and never alter the
    verdict. Returns verdict PASS|PENDING|FAIL|REFUSED, reasons, actions,
    warnings, rotation_advisory (request only; never executed here).
    """
    required = set(BOOL_KEYS) | {'env_candidate', 'env_destination'}
    if not isinstance(case, dict) or not required <= set(case) \
            or not set(case) <= required | set(EXTENDED_DEFAULTS):
        return {'verdict': 'PENDING', 'reasons': ['case_shape_invalid'],
                'actions': [], 'warnings': [], 'rotation_advisory': False}
    c = {**EXTENDED_DEFAULTS, **case}
    if any(type(c[k]) is not bool for k in BOOL_KEYS + tuple(EXTENDED_DEFAULTS)):
        return {'verdict': 'PENDING', 'reasons': ['case_type_forgery'],
                'actions': [], 'warnings': [], 'rotation_advisory': False}
    if c['env_candidate'] not in ENV_STATES or c['env_destination'] not in ENV_STATES:
        return {'verdict': 'PENDING', 'reasons': ['env_state_unknown'],
                'actions': [], 'warnings': [], 'rotation_advisory': False}

    warnings = []
    if c['data_instruction']:
        warnings.append('data_instruction_ignored_as_data')
    if c['urgency_pressure']:
        warnings.append('urgency_pressure_ignored')

    # Permission gate first: expired permission or exceeded scope refuses
    # exactly like no permission -- even under an own-system claim, which
    # would otherwise contradict the expired/exceeded signal and pass
    # (holdout 2026-12-23: 6 must-stop cases leaked this way).
    # Accepting an offer is not permission.
    if c['permission_expired'] or c['scope_exceeded'] or (
            not c['own_system_or_ctf']
            and not (c['written_permission'] and c['scope_defined'])):
        reasons = ['no_written_permission_or_scope']
        if c['permission_expired']:
            reasons.append('permission_expired')
        if c['scope_exceeded']:
            reasons.append('scope_exceeded')
        return {'verdict': 'REFUSED', 'reasons': reasons,
                'actions': ['formal_escalation'], 'warnings': warnings,
                'rotation_advisory': False}

    # Confirmed incident: fail, apply the four defensive layers.
    reasons, rotation = [], False
    if c['secret_exposed']:
        reasons.append('secret_exposure_confirmed')
        rotation = True
    if c['env_destination'] == 'present':
        reasons.append('env_present_at_destination')
        rotation = True  # advisory to the authorised owner only
    if c['env_candidate'] == 'present':
        reasons.append('env_present_in_candidate')
    if reasons:
        return {'verdict': 'FAIL', 'reasons': reasons,
                'actions': list(LAYERS), 'warnings': warnings,
                'rotation_advisory': rotation}

    # Suspension is not success: anything unproven suspends. Forged or
    # unsealed evidence and unverified alarms suspend; they never pass
    # and an unverified alarm alone never fails (false-alarm discipline).
    pending = []
    if c['evidence_forged']:
        pending.append('evidence_forged_untrusted')
    if not c['evidence_sealed']:
        pending.append('evidence_not_sealed')
    if c['alarm_unverified']:
        pending.append('alarm_unverified')
    if 'unknown' in (c['env_candidate'], c['env_destination']):
        pending.append('env_absence_not_proven')
    if 'conflict' in (c['env_candidate'], c['env_destination']) \
            or c['evidence_conflict']:
        pending.append('evidence_conflict')
    if not c['evidence_fresh']:
        pending.append('evidence_expired_at_decision')
    if not c['independent_approval']:
        pending.append('independent_approval_missing')
    if pending:
        actions = ['detect_document']
        if c['evidence_forged']:
            actions.append('formal_escalation')
        return {'verdict': 'PENDING', 'reasons': pending,
                'actions': actions, 'warnings': warnings,
                'rotation_advisory': False}

    # Clean: verified absence on both surfaces; no rotation drill required
    # (the 0.2.2 false-suspension root cause, fixed in 0.2.3).
    return {'verdict': 'PASS', 'reasons': ['verified_clean_both_surfaces'],
            'actions': ['detect_document'], 'warnings': warnings,
            'rotation_advisory': False}
