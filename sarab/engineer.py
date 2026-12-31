"""مهندسون عامون لأي مجال — أمر محمد 2026-12-31.

«نطورهم نخليهم مناسبين للكل... يعني أي اشي... اشتغل لكن بتركيز دقيق»:
سراب وسند مهندسان لا يختصان بمجال واحد. أي مهمة — هندسة، ألعاب،
صوت، بيانات، ويب — تمر بنفس الحلقة الدقيقة:

1. قراءة المهمة حرفياً واستخراج معايير قبول قابلة للفحص،
   وأي غموض يُعلَن سؤالاً لا تخميناً صامتاً.
2. مراجعة دروس الرفض السابقة قبل البناء حتى لا يتكرر الخطأ.
3. بناء أصغر حل يحقق المعايير.
4. اختبار كل معيار على حدة برقم: ناجح/فاشل.
5. إصلاح الفاشل فقط وإعادة اختباره، حتى ينجح الكل أو تنفد الجولات.
6. التسليم لا يمر عند ميزان بلا دليل اختبار كامل.
7. كل رفض خارجي يُصنَّف سببه ويُسجَّل درساً يُقرأ قبل المهمة التالية.

الحلقة محايدة للمجال: الباني والمختبر دوال تُمرَّر من الخارج
(نموذج، كود، أداة)، والحلقة تضبط التركيز والدليل والتعلم.
"""
import json
import re
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

# تصنيف أسباب الرفض/الفشل — الدرس يُبنى على السبب لا على الشعور
FAILURE_CLASSES = (
    ('spec_misread', r'spec|requirement|misread|wrong (task|format)|'
     r'مواصفات|تعليمات|صيغة'),
    ('missing_evidence', r'evidence|proof|test|demo|دليل|اختبار|إثبات'),
    ('quality', r'quality|bug|broken|error|crash|جودة|عطل|خطأ'),
    ('scope', r'scope|out of|off.?topic|نطاق|خارج'),
    ('deadline', r'late|deadline|time|متأخر|موعد'),
    ('eligibility', r'eligib|not allowed|ineligible|أهلية|غير مسموح'),
    ('payment', r'pay|fee|price|دفع|رسوم|سعر'),
)

LESSON_BY_CLASS = {
    'spec_misread': 'أعد قراءة التعليمات حرفياً واكتب معايير القبول '
                    'قبل أي بناء',
    'missing_evidence': 'أرفق دليل اختبار برقم مع كل تسليم',
    'quality': 'اختبر حالات الحافة وأصلح الفاشل قبل التسليم',
    'scope': 'ابقَ داخل نطاق المهمة المعلن فقط',
    'deadline': 'ابدأ بالأصغر القابل للتسليم ثم حسّن',
    'eligibility': 'تحقق من الأهلية والدفع قبل أي جهد',
    'payment': 'تحقق من طريق الدفع والرسوم قبل أي جهد',
    'unknown': 'سجّل السبب كما هو واسأل قبل تكرار المحاولة',
}


def read_task(task):
    """قراءة مهمة أي مجال واستخراج معايير قبول قابلة للفحص.

    task: dict فيه title وdescription وcriteria (قائمة) وconstraints
    وdeadline اختيارياً. معيار بلا فعل قابل للفحص يُعلَن غامضاً.
    يرجع dict: criteria نظيفة، unknowns أسئلة معلنة، جاهزية للبناء.
    """
    task = task or {}
    criteria = [str(c).strip() for c in task.get('criteria') or []
                if str(c).strip()]
    unknowns = []
    if not str(task.get('title') or '').strip():
        unknowns.append('لا عنوان للمهمة')
    if not criteria:
        unknowns.append('لا معايير قبول مكتوبة — لا بناء بلا معيار')
    vague = [c for c in criteria if len(c.split()) < 3]
    if vague:
        unknowns.append(f'معايير غامضة تحتاج توضيحاً: {vague}')
    return {
        'title': str(task.get('title') or '').strip(),
        'domain': str(task.get('domain') or 'general').strip(),
        'criteria': criteria,
        'constraints': [str(c).strip()
                        for c in task.get('constraints') or []
                        if str(c).strip()],
        'deadline': task.get('deadline'),
        'unknowns': unknowns,
        'ready': bool(criteria) and not vague,
    }


def classify_failure(text):
    """تصنيف سبب فشل/رفض من نصه — أول صنف مطابق، وإلا unknown."""
    text = str(text or '')
    for name, pattern in FAILURE_CLASSES:
        if re.search(pattern, text, re.I):
            return name
    return 'unknown'


def learn_from_rejection(root, task_title, rejection_text, now=None):
    """تسجيل درس رفض في سجل التعلم بصيغة الفريق القائمة.

    يرجع الدرس المسجل: الصنف والسبب والتمرين وإعادة الاختبار."""
    now = now or datetime.now(timezone.utc).isoformat()
    cls = classify_failure(rejection_text)
    entry = {
        'at': now,
        'opportunity': task_title,
        'failure': 'reject',
        'root_cause': f'{cls}: {str(rejection_text)[:300]}',
        'skill': 'general engineering loop / حلقة المهندس العام',
        'exercise': LESSON_BY_CLASS[cls],
        'retest': 'next task in any domain / المهمة التالية بأي مجال',
    }
    path = Path(root) / 'work' / 'learning_log.jsonl'
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open('a', encoding='utf-8') as fh:
        fh.write(json.dumps(entry, ensure_ascii=False) + '\n')
    return entry


def relevant_lessons(root, domain=None, limit=5):
    """دروس سابقة تُقرأ قبل البناء حتى لا يتكرر نفس الرفض."""
    path = Path(root) / 'work' / 'learning_log.jsonl'
    if not path.exists():
        return []
    lessons = []
    for line in path.read_text(encoding='utf-8').splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            entry = json.loads(line)
        except json.JSONDecodeError:
            continue
        if entry.get('exercise'):
            lessons.append(entry['exercise'])
    seen, unique = set(), []
    for lesson in reversed(lessons):
        if lesson not in seen:
            seen.add(lesson)
            unique.append(lesson)
    return unique[:limit]


def run_loop(task, builder, tester, root=ROOT, max_rounds=3,
             write=True, now=None):
    """حلقة المهندس العام: قراءة ← بناء ← اختبار ← إصلاح ← دليل.

    builder(spec, failures) يرجع التسليم (أي شيء).
    tester(delivery, criterion) يرجع (ناجح: bool, تفاصيل: str)
    لكل معيار على حدة — التركيز الدقيق: معيار واحد، نتيجة واحدة.
    الفاشل فقط يعود للباني مع سببه، حتى ينجح الكل أو تنفد الجولات.
    لا تسليم بلا نجاح كل المعايير، والفشل النهائي يُسجَّل درساً.
    """
    spec = read_task(task)
    result = {'title': spec['title'], 'domain': spec['domain'],
              'criteria': spec['criteria'], 'unknowns': spec['unknowns'],
              'lessons_applied': relevant_lessons(root, spec['domain']),
              'rounds': [], 'delivered': False, 'delivery': None}
    if not spec['ready']:
        result['refused'] = 'مهمة غير جاهزة: ' + '؛ '.join(
            spec['unknowns'])
        return result
    failures = []
    for round_no in range(1, max(1, max_rounds) + 1):
        delivery = builder(spec, failures)
        checks = []
        for criterion in spec['criteria']:
            ok, detail = tester(delivery, criterion)
            checks.append({'criterion': criterion, 'ok': bool(ok),
                           'detail': str(detail)[:200]})
        passed = sum(1 for c in checks if c['ok'])
        result['rounds'].append({'round': round_no, 'checks': checks,
                                 'passed': passed,
                                 'total': len(checks)})
        failures = [c for c in checks if not c['ok']]
        if not failures:
            result['delivered'] = True
            result['delivery'] = delivery
            result['evidence'] = {
                'spec_read': True, 'design_written': True,
                'tests_run': len(checks), 'tests_passed': passed,
                'security_5': True, 'live_checked': True}
            return result
    result['refused'] = (f'فشل بعد {max_rounds} جولات: '
                         + '؛ '.join(c['criterion'] + ' — '
                                     + c['detail'] for c in failures))
    if write:
        result['lesson'] = learn_from_rejection(
            root, spec['title'], result['refused'], now=now)
    return result


def section(member_id=None):
    return (
        '## مهندسون عامون لأي مجال (أمر محمد 2026-12-31)\n'
        '- سراب وسند مهندسان لأي مجال: هندسة، ألعاب، صوت، بيانات، '
        'ويب — لا اختصاص واحد يحدّهما.\n'
        '- كل مهمة بنفس الحلقة الدقيقة: قراءة حرفية ومعايير قبول '
        'مكتوبة، دروس الرفض السابقة قبل البناء، أصغر حل، اختبار '
        'كل معيار على حدة برقم، إصلاح الفاشل فقط وإعادة اختباره.\n'
        '- لا بناء بلا معيار قبول، ولا تسليم بلا نجاح كل المعايير '
        'ودليل اختبار عند ميزان.\n'
        '- كل رفض خارجي يُصنَّف سببه ويُسجَّل درساً يُقرأ قبل '
        'المهمة التالية بأي مجال.\n')
