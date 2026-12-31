"""خبرة رسمية بالممارسة — مش مسمى (أمر محمد 2026-12-26).

«بس مش مسمى بدي خبرة رسمية تحقنها فيهم»: الخبرة هنا إجراءات
قابلة للفحص وتمارين عملية بدرجات مسجلة وبوابة ميزان ترفض أي
تسليم بلا دليل اختبار. اللقب وحده لا يمر.
"""
import json
import re
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
RESULTS = ROOT / 'work' / 'expertise_results.jsonl'

# كل مرحلة: (المفتاح، الاسم، بنود قابلة للفحص بدليل)
PROCEDURES = (
    ('spec', 'قراءة المواصفات', (
        'قراءة تعليمات المهمة وقواعد الجهة حرفياً قبل أي بناء',
        'استخراج معيار القبول والموعد والرسوم والحدود مكتوبة',
        'أي غموض يُسجَّل سؤالاً أو افتراضاً معلناً، لا تخمين صامت',
    )),
    ('design', 'التصميم قبل الكود', (
        'تصميم مكتوب: المكونات، تدفق البيانات، حالات الخطأ',
        'هوية بصرية مكتوبة للمواقع: لونان أساسيان + لون مميز، '
        'خط غير افتراضي، زر أساسي واحد بالصفحة',
        'أصغر حل يحقق المعيار أولاً، لا بناء زائد',
    )),
    ('build', 'البناء', (
        'كود مقروء بأسماء واضحة، بلا أسرار مضمنة',
        'حالات تحميل/خطأ/فراغ مصممة، لا صفحة بيضاء',
        'موبايل أولاً، وRTL كامل للعربي: dir=rtl ومحاذاة منطقية',
    )),
    ('test', 'الاختبار', (
        'اختبارات آلية للسلوك الأساسي وحالات الحافة قبل التسليم',
        'تشغيل فعلي من طرف لطرف كما يستعمله الزبون، بقياس زمن',
        'النتيجة مسجلة برقم: ناجح/فاشل، لا «يبدو شغالاً»',
    )),
    ('security', 'المراجعة الأمنية — الخمس نقاط', (
        'لا سر مكشوف بالواجهة الأمامية',
        'لا جداول قاعدة بيانات بلا حماية',
        'التحقق بالخادم، لا بالواجهة فقط',
        'حد معدل لمحاولات تسجيل الدخول',
        'لا ملف .env بتاريخ GitHub، وتدوير المفاتيح إن تسربت',
    )),
    ('performance', 'الأداء', (
        'قياس زمن الاستجابة والحجم قبل الادعاء',
        'لا مكتبات ثقيلة بلا حاجة مقاسة',
    )),
    ('accessibility', 'إمكانية الوصول', (
        'نص بديل للصور، تباين كافٍ، تنقل بلوحة المفاتيح',
        'عناوين هرمية ووسوم دلالية، لا div لكل شيء',
    )),
    ('review', 'المراجعة والتسليم', (
        'ناقد شرس: أقوى 3 ثغرات تُصلَح أو تُعلَن قبل النشر',
        'دليل اختبار مرفق بالتسليم، وميزان يرفض بدونه',
        'كل رفض خارجي يُحلَّل سببه ويُسجَّل درسه قبل المحاولة التالية',
    )),
)

# دليل التسليم الإلزامي عند ميزان
REQUIRED_EVIDENCE = ('spec_read', 'design_written', 'tests_run',
                     'tests_passed', 'security_5', 'live_checked')


def mizan_gate(evidence):
    """بوابة جودة ميزان: لا تسليم بلا دليل اختبار.

    evidence: dict فيه مفاتيح REQUIRED_EVIDENCE؛ tests_run عدد،
    tests_passed عدد لا يقل عنه، والباقي True صريحة.
    يرجع (قبول: bool, أسباب الرفض: list)."""
    evidence = evidence or {}
    reasons = []
    for key in ('spec_read', 'design_written', 'security_5',
                'live_checked'):
        if evidence.get(key) is not True:
            reasons.append(f'دليل ناقص: {key}')
    run = evidence.get('tests_run') or 0
    passed = evidence.get('tests_passed') or 0
    if not isinstance(run, int) or run <= 0:
        reasons.append('لا اختبارات مشغلة: tests_run')
    elif passed < run:
        reasons.append(f'اختبارات فاشلة: {passed}/{run}')
    return (not reasons, reasons)


# ---------- تمارين عملية بتصحيح آلي ودرجات مسجلة ----------
def _grade_bugfix(fn):
    cases = [(2, 3, 5), (0, 0, 0), (-1, 1, 0), (10, -4, 6)]
    return sum(1 for a, b, want in cases if fn(a, b) == want), len(cases)


def _grade_rtl_a11y(html):
    checks = ('dir="rtl"' in html or "dir='rtl'" in html,
              'lang="ar"' in html or "lang='ar'" in html,
              bool(re.search(r'<img[^>]+alt="[^"]+"', html)),
              bool(re.search(r'<h1[ >]', html)),
              '<button' in html)
    return sum(checks), len(checks)


def _grade_security(code):
    """يصحح كشف الثغرات: يرجع قائمة المفاتيح المكتشفة."""
    found = set()
    if re.search(r'(api[_-]?key|secret|password)\s*=\s*["\'][^"\']+["\']',
                 code, re.I):
        found.add('hardcoded_secret')
    if re.search(r'execute\([^)]*\+|f["\'].*SELECT|%s.*%|format\(.*query',
                 code, re.I):
        found.add('sql_injection')
    if 'eval(' in code or 'exec(' in code:
        found.add('code_eval')
    if re.search(r'innerHTML\s*=.*\+', code):
        found.add('xss_innerhtml')
    return found


EXERCISES = (
    ('bugfix_add', 'إصلاح دالة جمع معطوبة', _grade_bugfix),
    ('rtl_a11y_page', 'صفحة عربية RTL بإمكانية وصول', _grade_rtl_a11y),
    ('security_audit', 'تدقيق أمني: كشف 4 ثغرات', None),
)

SECURITY_SAMPLE = (
    'api_key = "sk-live-123"\n'
    'cur.execute("SELECT * FROM users WHERE id=" + uid)\n'
    'eval(user_input)\n'
    'el.innerHTML = "<b>" + name\n')
SECURITY_ANSWER = {'hardcoded_secret', 'sql_injection',
                   'code_eval', 'xss_innerhtml'}


def run_exercises(submissions, on=None, record=True):
    """يشغّل التمارين على تسليمات ويصحح ويسجل الدرجات.

    submissions: {exercise_id: تسليم} — دالة، أو HTML، أو مجموعة
    مفاتيح ثغرات مكتشفة. يرجع {id: (درجة, من), 'total': (مجموع, من)}."""
    results = {}
    for ex_id, _name, grader in EXERCISES:
        if ex_id not in submissions:
            continue
        if ex_id == 'security_audit':
            got = set(submissions[ex_id])
            score = (len(got & SECURITY_ANSWER)
                     - len(got - SECURITY_ANSWER))
            results[ex_id] = (max(score, 0), len(SECURITY_ANSWER))
        else:
            results[ex_id] = grader(submissions[ex_id])
    total = (sum(s for s, _ in results.values()),
             sum(m for _, m in results.values()))
    results['total'] = total
    if record and results:
        RESULTS.parent.mkdir(parents=True, exist_ok=True)
        row = {'date': on or date.today().isoformat(),
               'scores': {k: list(v) for k, v in results.items()}}
        with RESULTS.open('a', encoding='utf-8') as fh:
            fh.write(json.dumps(row, ensure_ascii=False) + '\n')
    return results


def section(member_id=None):
    lines = ['## الخبرة الرسمية بالممارسة (أمر محمد 2026-12-26)',
             '- مش مسمى: خبرة تُثبَت بإجراءات وتمارين بدرجات مسجلة '
             'وبوابة ميزان، لا بلقب.']
    for _key, name, items in PROCEDURES:
        lines.append(f'- {name}: ' + '؛ '.join(items))
    lines.append('- بوابة ميزان: أي تسليم بلا دليل اختبار '
                 '(مواصفات مقروءة، تصميم مكتوب، اختبارات ناجحة '
                 'بعددها، أمن الخمس نقاط، فحص حي) يُرفض ويرجع.')
    return '\n'.join(lines) + '\n'
