"""Three specialists join Sarab, Sanad and Khattat.

Routing is deterministic and cheap: a task invokes only the specialists it
needs (never all three by default), so the free Gemini quota is spent only
on real work at deep wakes. Mizan always has the last word before anything
is presented as done.
"""

TEAM = (
    {
        'id': 'rasid', 'name': 'راصد', 'en': 'Rasid',
        'role': 'باحث فرص وفلترة أهلية',
        'role_en': 'Opportunity scout & eligibility filter',
        'inputs': 'صفوف الرادار والمصادر الأصلية وقواعد كل فرصة',
        'outputs': 'قائمة مرتبة بالقيمة مع سبب قبول أو رفض مكتوب لكل فرصة',
        'when': 'عند فحص فرص جديدة أو تقييم أهلية طلب',
        'keywords': ('فرص', 'فرصة', 'رادار', 'أهلية', 'منحة', 'مسابقة',
                     'opportunit', 'grant', 'bounty', 'eligib'),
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
        'outputs': 'مسودة طلب مخصصة للجهة، جاهزة لمراجعة محمد قبل أي إرسال',
        'when': 'عند تحضير طلب أو عرض أو رسالة لجهة محددة',
        'keywords': ('طلب', 'تقديم', 'عرض', 'رسالة', 'مسودة', 'كتابة',
                     'application', 'pitch', 'draft', 'proposal'),
        'checklist': (
            'خصّص المسودة للجهة: مشكلتها، معاييرها، ولغتها.',
            'استعمل حقائق حقيقية فقط؛ لا عملاء ولا أرقام مخترعة.',
            'المسودة للمراجعة؛ لا إرسال ولا عقد ولا دفع بدون موافقة محمد.',
        ),
    },
    {
        'id': 'mizan', 'name': 'ميزان', 'en': 'Mizan',
        'role': 'مراجع جودة أخير',
        'role_en': 'Final quality reviewer',
        'inputs': 'مخرجات الفريق قبل اعتبارها جاهزة',
        'outputs': 'قبول أو رفض مكتوب بالأسباب، وقائمة إصلاحات محددة',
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
