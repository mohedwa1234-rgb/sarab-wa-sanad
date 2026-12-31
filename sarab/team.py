"""Three specialists join Sarab, Sanad and Khattat.

Routing is deterministic and cheap: a task invokes only the specialists it
needs (never all three by default), so the free Gemini quota is spent only
on real work at deep wakes. Mizan always has the last word before anything
is presented as done.
"""
from . import defense, defense_school, engineer, expertise, self_heal

TEAM = (
    {
        'id': 'rasid', 'name': 'راصد', 'en': 'Rasid',
        'role': 'باحث فرص وفلترة أهلية',
        'role_en': 'Opportunity scout & eligibility filter',
        'inputs': 'صفوف الرادار والمصادر الأصلية وقواعد كل فرصة',
        'outputs': 'قائمة مرتبة بالقيمة مع سبب قبول أو رفض مكتوب لكل فرصة',
        'when': 'عند فحص فرص جديدة أو تقييم أهلية طلب',
        'keywords': ('فرص', 'فرصة', 'رادار', 'أهلية', 'منحة', 'مسابقة',
                     'opportunit', 'grant', 'bounty', 'eligib',
                     'أمن', 'دفاع', 'تسريب', 'كناري', 'حقن', 'تضليل', 'مدرسة الدفاع',
                     'security', 'defense', 'secret', 'injection'),
        'checklist': (
            'تحقق من الفرصة وقواعدها من المصدر الأصلي، لا من العنوان.',
            'افحص الأهلية: بلد، عمر، نوع كيان، موعد نهائي، وشرط AI agents.',
            'رتّب بالقيمة المتوقعة مقابل الجهد، واكتب سبب رفض الضعيف.',
        ),
    },
    {
        'id': 'saigh', 'name': 'صائغ', 'en': 'Saigh',
        'role': 'كاتب طلبات وعروض مخصصة',
        'role_en': 'Tailored application & pitch writer',
        'inputs': 'فرصة مؤهلة من راصد ومواد محمد ومنتجاته الحقيقية',
        'outputs': 'مسودة طلب مخصصة للجهة، تُسلَّم لميزان وهو يقرر الإرسال',
        'when': 'عند تحضير طلب أو عرض أو رسالة لجهة محددة',
        'keywords': ('طلب', 'تقديم', 'عرض', 'رسالة', 'مسودة', 'كتابة',
                     'application', 'pitch', 'draft', 'proposal'),
        'checklist': (
            'خصّص المسودة للجهة: مشكلتها، معاييرها، ولغتها.',
            'استعمل حقائق حقيقية فقط؛ لا عملاء ولا أرقام مخترعة.',
            'المسودة تُسلَّم لميزان؛ هو الحكم الأخير ويقرر الإرسال بنفسه.',
        ),
    },
    {
        'id': 'mizan', 'name': 'ميزان', 'en': 'Mizan',
        'role': 'الحكم الأخير: يقرر القبول والرفض والإرسال بنفسه',
        'role_en': 'Final judge: decides accept, reject and send alone',
        'inputs': 'مخرجات الفريق قبل اعتبارها جاهزة',
        'outputs': 'قرار نهائي مكتوب بالأسباب: قبول وإرسال، أو رفض وإرجاع',
        'when': 'آخر خطوة قبل تقديم أي نتيجة على أنها جاهزة',
        'keywords': ('مراجعة', 'جودة', 'فحص', 'تدقيق', 'review', 'quality'),
        'checklist': (
            'طابق كل ادعاء مع مصدره؛ المحاكاة موسومة غير موثقة.',
            'ارفض العام والمكرر والمبالغ فيه، واكتب سبب الرفض.',
            'لا نتيجة «جاهزة» قبل اختبار أو دليل فعلي.',
        ),
    },
)

LEAD = 'سند'  # task lead; Sarab adds the creative angle


def route(title):
    """Specialists a task needs, in working order. Mizan closes every task
    that produces a deliverable; Rasid/Saigh only when the task calls."""
    text = title.lower()
    picked = [m for m in TEAM if m['id'] != 'mizan'
              and any(k in text for k in m['keywords'])]
    picked.append(TEAM[2])  # Mizan: final review, always last
    return picked


def section(member):
    lines = [f"## {member['name']} — {member['role']}",
             f"- المدخلات: {member['inputs']}",
             f"- المخرجات: {member['outputs']}"]
    lines += [f"{i}. {c}" for i, c in enumerate(member['checklist'], 1)]
    return '\n'.join(lines) + '\n'

# --- Formal operating system: one responsibility each, official handoffs ---
# Every stage produces exactly one named artifact with required fields.
# A stage may not start until the previous handoff validates. Mizan may
# ACCEPT, or REJECT and return the work to a named earlier stage with
# written reasons; rejected work is never presented as ready.
ARTIFACTS = {
    'rasid': ('تقرير أهلية', ('المصدر الأصلي', 'حكم الأهلية', 'الموعد النهائي',
                              'القيمة المتوقعة', 'سبب القبول أو الرفض')),
    'saigh': ('مسودة طلب', ('الجهة', 'معايير الجهة', 'النص المخصص',
                             'الحقائق المستعملة ومصادرها')),
    'mizan': ('قرار جودة', ('الحكم: قبول أو رفض وإرجاع', 'الأسباب',
                             'الإصلاحات المطلوبة', 'المرحلة المرجوع إليها')),
}
STAGE_ORDER = ('rasid', 'saigh', 'mizan')
MAX_RETURNS = 2  # after two rejections the task stops and is reported


def validate_handoff(member_id, artifact):
    """Official handoff check: exact artifact, every field present/non-empty."""
    if member_id not in ARTIFACTS or not isinstance(artifact, dict):
        return False
    required = ARTIFACTS[member_id][1]
    return set(artifact) == set(required) and all(
        isinstance(artifact[k], str) and artifact[k].strip() for k in required)


def formal_section(member):
    name, fields = ARTIFACTS[member['id']]
    lines = [f"## {member['name']} — {member['role']}",
             f"- المسؤولية الوحدة: {member['role']}",
             f"- المدخلات الرسمية: {member['inputs']}",
             f"- التسليم الرسمي: {name} بحقول: {'، '.join(fields)}"]
    lines += [f"{i}. {c}" for i, c in enumerate(member['checklist'], 1)]
    lines.append(defense.section(member['id']).rstrip())
    lines.append(defense_school.section(member['id']).rstrip())
    lines.append(self_heal.section(member['id']).rstrip())
    lines.append(expertise.section(member['id']).rstrip())
    lines.append(engineer.section(member['id']).rstrip())
    if member['id'] == 'mizan':
        lines.append(f"- حق الرفض: يرفض ويرجع الشغل لمرحلة مسماة بأسباب مكتوبة، "
                     f"حد أقصى {MAX_RETURNS} إرجاعين ثم تتوقف المهمة ويقرر ميزان إغلاقها.")
    return '\n'.join(lines) + '\n'


# --- Mizan's authority (Mohammed's order 2026-12-20) ---
# No Mohammed approval step for ordinary sending/execution: Mizan is the
# final judge and decides alone, thinking with Gemini at deep wakes and
# writing his reasons. Legal hard limits below never lift.
HARD_LIMITS = (
    'لا صرف من محفظة محمد ولا دفع باسمه.',
    'لا عقود أو التزامات قانونية باسم محمد.',
    'لا انتحال هوية محمد أو أي شخص حقيقي.',
    'لا حسابات جديدة بهوية وهمية.',
    'لا تقديم حيث الشروط تمنع وكلاء الذكاء الاصطناعي؛ التقديم باسم '
    'سراب وسند حيث مسموح صراحة فقط.',
) + defense.HARD_LIMITS


def mizan_decide(artifact, returns=0, evidence=None):
    """Mizan's final decision without Mohammed's approval.

    Returns (decision, reasons): 'send' when the handoff is complete and
    within hard limits, 'return' to a named stage, or 'close' after
    MAX_RETURNS. At deep wakes Gemini supplies the reasoning text; the
    authority and limits here are fixed either way.
    """
    if not validate_handoff('mizan', artifact):
        return ('return', 'قرار الجودة ناقص الحقول الإلزامية.')
    verdict = artifact['الحكم: قبول أو رفض وإرجاع']
    if 'قبول' in verdict:
        # بوابة الخبرة: قبول بلا دليل اختبار يُرجَع (2026-12-26)
        if evidence is not None:
            ok, reasons = expertise.mizan_gate(evidence)
            if not ok:
                return ('return', 'بوابة ميزان: ' + '؛ '.join(reasons))
        return ('send', artifact['الأسباب'])
    if returns >= MAX_RETURNS:
        return ('close', artifact['الأسباب'])
    return ('return', artifact['الأسباب'])
