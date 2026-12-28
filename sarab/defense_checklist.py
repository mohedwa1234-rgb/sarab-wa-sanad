"""Defensive web-security checklist and report gate for سراب وسند.

Original defensive adaptation of a general idea Mohammed saw in a
public reel about Claude-BugHunter: organised vulnerability-class
knowledge plus a verification gate before any report goes out.
No code or text was copied from that project, and nothing here is
offensive: every entry is detection in the client's own code or
configuration, the evidence required, and the fix. There are no
exploitation instructions and no attack chains.

Two hard rules are programmed, not just documented:
1. No check runs without explicit client consent covering the target
   (``require_consent`` raises otherwise).
2. No finding reaches a client report unless every gate condition
   passes, including ميزان approval (``evaluate_report_gate``).

Deterministic and key-free, in the style of ``sarab/quality.py``.
"""
import re
from dataclasses import dataclass, field

# ---------------------------------------------------------------- checklist
# Each class: what we inspect defensively in the client's own code or
# configuration, the proof required before we claim it, and the fix we
# recommend. Detection and remediation only.

CHECKLIST = (
    ("xss", "حقن سكربت عبر المتصفح", "Cross-Site Scripting (XSS)",
     "نتحقق أن كل مخرجات المستخدم تُهرَّب حسب السياق (HTML/JS/URL) وأن القوالب لا تستخدم إخراجاً خاماً لبيانات غير موثوقة، مع سياسة CSP مقيدة.",
     "موضع الكود الذي يخرج بيانات غير مهرّبة + لقطة من بيئة اختبار الزبون تثبت التنفيذ في متصفح اختباري.",
     "تهريب سياقي تلقائي من إطار العمل، منع الإخراج الخام، وCSP بدون unsafe-inline حيث أمكن."),
    ("sql_injection", "حقن قواعد البيانات", "SQL Injection",
     "نراجع كل استعلام: معاملات مربوطة (parameterized) بدل تركيب نصوص، وحساب قاعدة بيانات بأقل صلاحيات.",
     "موضع الاستعلام المركّب نصياً + نتيجة اختبار آمن على قاعدة اختبار تثبت تغيّر منطق الاستعلام.",
     "استعلامات مُعاملة بالكامل، ORM آمن، وصلاحيات دنيا لحساب التطبيق."),
    ("command_injection", "حقن أوامر النظام", "Command Injection",
     "نبحث عن تنفيذ أوامر نظام بمدخلات مستخدم، ونتحقق من قوائم سماح صريحة وفصل الوسائط عن الأمر.",
     "موضع استدعاء الأمر + إثبات على بيئة اختبار أن مدخلاً غيّر الأمر المنفذ.",
     "تجنب shell، واجهات برمجية مباشرة بدل الأوامر، وقوائم سماح للوسائط."),
    ("ssrf", "طلبات خادم مزوّرة الوجهة", "Server-Side Request Forgery (SSRF)",
     "نراجع كل جلب لروابط يحددها المستخدم: قوائم سماح للنطاقات، حظر عناوين داخلية وmetadata، ومهلات زمنية.",
     "موضع الجلب + سجل طلب اختباري وصل لوجهة داخلية في بيئة الزبون الاختبارية.",
     "قائمة سماح نطاقات، تحقق من IP بعد حل DNS، وحظر نطاقات خاصة وmetadata."),
    ("broken_access_control", "كسر التحكم بالوصول", "Broken Access Control / IDOR",
     "نتحقق أن كل مورد يفحص ملكية/صلاحية الطالب على الخادم، لا الاعتماد على إخفاء الروابط أو معرفات صعبة التخمين.",
     "حسابا اختبار: طلب مورد يخص الأول من جلسة الثاني ونجاحه، موثق بالطلب والرد.",
     "فحص صلاحية مركزي على الخادم لكل مورد، واختبارات آلية بصلاحيات متقاطعة."),
    ("auth_session", "المصادقة والجلسات", "Authentication & Session Management",
     "نراجع سياسة كلمات المرور، قفل المحاولات، انتهاء الجلسات وتدويرها بعد الدخول، وأعلام الكوكيز الآمنة.",
     "إعدادات الجلسة/الكوكيز كما هي + اختبار محاولات دخول متكررة بلا قفل على حساب اختباري.",
     "قفل/تباطؤ بعد محاولات فاشلة، HttpOnly وSecure وSameSite، وتدوير معرف الجلسة."),
    ("oauth", "تفويض OAuth", "OAuth Misconfiguration",
     "نتحقق من مطابقة redirect_uri حرفياً، وstate ضد CSRF، وPKCE للعملاء العموميين، ونطاق الصلاحيات الأدنى.",
     "إعدادات العميل كما هي + تدفق اختباري يثبت قبول redirect خارج القائمة أو غياب state.",
     "قائمة redirect دقيقة، state وPKCE إلزاميان، وصلاحيات دنيا وعمر رموز قصير."),
    ("jwt", "رموز JWT", "JWT Validation Flaws",
     "نراجع التحقق من التوقيع والخوارزمية المسموحة وexp/iss/aud على الخادم، وحفظ المفاتيح خارج الكود.",
     "موضع التحقق + رمز اختباري معدّل قُبل في بيئة الاختبار.",
     "قائمة خوارزميات صريحة، تحقق كامل من المطالبات، ومفاتيح في مخزن أسرار مع تدوير."),
    ("file_upload", "رفع الملفات", "Unsafe File Upload",
     "نتحقق من نوع الملف بمحتواه لا بامتداده، وحجمه، وتخزينه خارج جذر الويب وباسم مولّد، وفحصه من البرمجيات الخبيثة.",
     "إعدادات الرفع + ملف اختباري غير مسموح قُبل وخُزّن قابلاً للوصول.",
     "قائمة سماح أنواع بالمحتوى، تخزين معزول، أسماء عشوائية، وفحص مضاد للفيروسات."),
    ("path_traversal", "اجتياز المسارات", "Path Traversal / Local File Inclusion",
     "نراجع كل قراءة ملف بمسار من المستخدم: تطبيع المسار وحصره داخل مجلد مسموح.",
     "موضع القراءة + طلب اختباري قرأ ملفاً خارج المجلد المقصود في بيئة الاختبار.",
     "حل المسار المطلق والتحقق من بقائه داخل الجذر المسموح، وقوائم سماح للملفات."),
    ("xxe", "كيانات XML الخارجية", "XML External Entity (XXE)",
     "نتحقق أن محللات XML تعطل DTD والكيانات الخارجية في كل نقطة تستقبل XML.",
     "إعداد المحلل + مستند اختباري جلب مرجعاً خارجياً في بيئة الاختبار.",
     "تعطيل DTD/الكيانات الخارجية أو استخدام صيغ بيانات أبسط كـJSON."),
    ("ssti", "حقن قوالب الخادم", "Server-Side Template Injection (SSTI)",
     "نبحث عن قوالب تُبنى من مدخلات مستخدم بدل تمريرها كبيانات، وبيئة قالب معزولة.",
     "موضع بناء القالب + قالب اختباري نُفّذ تعبيره على الخادم الاختباري.",
     "قوالب ثابتة وبيانات منفصلة، وعزل بيئة القالب بلا وصول لكائنات النظام."),
    ("csrf", "تزوير طلبات عبر المواقع", "Cross-Site Request Forgery (CSRF)",
     "نتحقق من رموز CSRF لطلبات تغيير الحالة وكوكيز SameSite، وأن العمليات الحساسة لا تعمل بـGET.",
     "طلب تغيير حالة اختباري نجح بلا رمز من أصل مختلف على حساب اختباري.",
     "رموز CSRF متزامنة، SameSite=Lax/Strict، وإعادة مصادقة للعمليات الحساسة."),
    ("cors", "إعدادات CORS", "CORS Misconfiguration",
     "نراجع أصول CORS المسموحة مع بيانات الاعتماد: لا انعكاس أصل تعسفي مع credentials.",
     "ترويسات الرد كما هي لطلب بأصل اختباري غريب مع credentials.",
     "قائمة أصول صريحة ضيقة، ومنع الجمع بين أصل واسع وبيانات اعتماد."),
    ("open_redirect", "إعادة توجيه مفتوحة", "Open Redirect",
     "نتحقق أن وجهات التوجيه من قائمة سماح أو مسارات نسبية، لا روابط كاملة من المستخدم.",
     "رابط اختباري حوّل لوجهة خارجية غير مقصودة.",
     "قائمة سماح وجهات أو مسارات نسبية فقط بعد التحقق."),
    ("graphql", "واجهات GraphQL", "GraphQL Abuse Surface",
     "نراجع إيقاف introspection بالإنتاج، وحدود عمق/تعقيد الاستعلام، وفحص صلاحية لكل حقل حساس.",
     "إعدادات الخادم + استعلام اختباري عميق أو حقل حساس بلا صلاحية.",
     "تعطيل introspection إنتاجياً، حدود تعقيد، وصلاحيات على مستوى الحقل."),
    ("api_abuse", "إساءة استخدام الواجهات", "API Rate Limiting & Mass Assignment",
     "نتحقق من حدود معدل للنهايات الحساسة، وقوائم سماح للحقول القابلة للكتابة، وحدود حجم الطلب.",
     "سجل طلبات اختبارية بلا حد + حقل غير مقصود قُبل وكُتب على كائن اختباري.",
     "حدود معدل وحجم، وقوائم سماح حقول صريحة لكل عملية كتابة."),
    ("secrets_exposure", "انكشاف الأسرار", "Secrets Exposure",
     "نبحث دفاعياً في مستودع الزبون وإعداداته عن مفاتيح وكلمات مرور ملتزمة بالكود، ونبلّغ بالبصمة لا بالقيمة.",
     "موضع السر وبصمته (hash قصير) فقط، دون نسخ قيمته في أي تقرير.",
     "تدوير السر فوراً، نقله لمخزن أسرار، وتنظيف تاريخ المستودع إذا لزم."),
    ("transport_headers", "النقل وترويسات الأمان", "TLS & Security Headers",
     "نتحقق من HTTPS إجبارياً وHSTS وترويسات CSP وX-Content-Type-Options وReferrer-Policy وشهادة صالحة.",
     "ترويسات الرد الفعلية ونتائج فحص TLS للنطاق المتفق عليه.",
     "HSTS وترويسات أمان كاملة، وتجديد شهادات آلي ومراقبة انتهائها."),
    ("vulnerable_dependencies", "مكتبات معروفة الثغرات", "Vulnerable Dependencies",
     "نقارن إصدارات المكتبات بقواعد الثغرات المعروفة ونراجع حداثة التحديثات وقفل الإصدارات.",
     "قائمة مكتبات وإصداراتها مع مرجع الثغرة المنشورة لكل واحدة.",
     "تحديث للإصدار المصحح، تحديثات آلية مقترحة، ومراجعة دورية للتبعيات."),
    ("insecure_deserialization", "فك تسلسل غير آمن", "Insecure Deserialization",
     "نبحث عن فك تسلسل بيانات غير موثوقة بصيغ تنفيذية، ونتحقق من توقيع البيانات أو صيغ آمنة.",
     "موضع فك التسلسل + حمولة اختبارية غيّرت حالة كائن في بيئة الاختبار.",
     "صيغ بيانات آمنة مع مخطط صارم، وتوقيع أي بيانات مسلسلة موثوقة."),
    ("business_logic", "منطق الأعمال والسباقات", "Business Logic & Race Conditions",
     "نراجع العمليات المالية/الحصص: معاملات ذرية، مفاتيح idempotency، وفحوص خادم لا واجهة فقط.",
     "سيناريو اختباري مكرر/متزامن على حساب اختباري كسر قاعدة عمل موثقة.",
     "معاملات وقفل مناسب، idempotency للعمليات الحساسة، وفحوص خادم شاملة."),
    ("error_disclosure", "تسرب الأخطاء والسجلات", "Error & Log Information Disclosure",
     "نتحقق أن أخطاء الإنتاج عامة للمستخدم ومفصلة بالسجلات الداخلية فقط، بلا أسرار أو بيانات شخصية بالسجلات.",
     "رد خطأ فعلي يكشف بنية داخلية، مع حجب أي بيانات حساسة من الدليل.",
     "رسائل خطأ عامة، سجلات منظمة منقّحة، وتنبيه على الأخطاء الشاذة."),
    ("clickjacking_cache", "الخداع بالإطار والتخزين المؤقت", "Clickjacking & Sensitive Caching",
     "نتحقق من X-Frame-Options أو frame-ancestors، ومنع تخزين صفحات حساسة مؤقتاً بالمتصفح/الوسطاء.",
     "ترويسات صفحات حساسة كما هي + إثبات تأطير صفحة اختبارية عند غياب الحماية.",
     "frame-ancestors مقيدة، وCache-Control: no-store للصفحات الحساسة."),
)

CHECKLIST_BY_ID = {row[0]: row for row in CHECKLIST}

SEVERITIES = ("critical", "high", "medium", "low", "info")


def checklist_ids():
    return [row[0] for row in CHECKLIST]


def get_class(class_id):
    """One checklist entry as a dict, or None for an unknown id."""
    row = CHECKLIST_BY_ID.get(class_id)
    if row is None:
        return None
    return {"id": row[0], "name_ar": row[1], "name_en": row[2],
            "defensive_check_ar": row[3], "evidence_required_ar": row[4],
            "fix_ar": row[5]}


# ------------------------------------------------------------------- consent

@dataclass(frozen=True)
class Consent:
    """Explicit client consent. The one-click subscribe consent or a
    written scope both land here; nothing runs without it."""
    granted: bool
    scope: tuple = ()          # targets the client agreed to, verbatim
    method: str = ""           # "click" | "written"
    granted_at: str = ""       # ISO date/datetime, for the record


def require_consent(consent, target):
    """Hard gate before any check: raise unless consent covers target."""
    if consent is None or not consent.granted:
        raise PermissionError(
            "الفحص ممنوع بدون موافقة صريحة من الزبون")
    if consent.method not in ("click", "written"):
        raise PermissionError(
            "موافقة الزبون لازم تكون منقورة أو مكتوبة وموثقة")
    if target not in consent.scope:
        raise PermissionError(
            f"الهدف خارج نطاق الموافقة المتفق عليه: {target}")
    return True


# -------------------------------------------------------------- report gate

# Fingerprint-only reporting: a report carrying a live secret value
# never leaves, whatever else passes.
_SENSITIVE_PATTERNS = (
    re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----"),
    re.compile(r"(?i)\b(api[_-]?key|secret|password|passwd|token)\s*[:=]\s*\S{8,}"),
    re.compile(r"\b(sk|pk|ghp|github_pat|xox[baprs])[-_][A-Za-z0-9_\-]{16,}"),
    re.compile(r"\bAKIA[0-9A-Z]{16}\b"),
)


def contains_sensitive_data(text):
    if not text:
        return False
    return any(p.search(text) for p in _SENSITIVE_PATTERNS)


@dataclass
class Finding:
    class_id: str
    target: str
    title: str = ""
    evidence_ref: str = ""        # file:line / log id / test record
    evidence_reproducible: bool = False
    impact_ar: str = ""
    severity: str = ""
    theoretical_only: bool = False
    fix_ar: str = ""
    report_text: str = ""
    mizan_approved: bool = False
    extra: dict = field(default_factory=dict)


def evaluate_report_gate(finding, consent):
    """Seven original gate questions; any failure blocks the report.

    1. Client consent granted and documented?
    2. Target inside the agreed scope?
    3. Evidence present and reproducible?
    4. Impact real (stated, rated), not theoretical?
    5. No sensitive data exposed in the report text?
    6. Fix clear enough for the client to act on?
    7. ميزان approved?
    Plus: the finding class must be on the defensive checklist.
    """
    failures = []

    if get_class(finding.class_id) is None:
        failures.append("صنف الثغرة مش على قائمة الفحص الدفاعية")

    if consent is None or not consent.granted \
            or consent.method not in ("click", "written"):
        failures.append("لا موافقة صريحة موثقة من الزبون")
    elif finding.target not in consent.scope:
        failures.append("الهدف خارج النطاق المتفق عليه")

    if not finding.evidence_ref.strip() \
            or not finding.evidence_reproducible:
        failures.append("الدليل ناقص أو مش قابل لإعادة الإنتاج")

    if finding.theoretical_only or not finding.impact_ar.strip() \
            or finding.severity not in SEVERITIES:
        failures.append("الأثر نظري أو غير موصوف/مقيّم")

    if contains_sensitive_data(finding.report_text) \
            or contains_sensitive_data(finding.evidence_ref):
        failures.append("التقرير فيه بيانات حساسة مكشوفة")

    if not finding.fix_ar.strip():
        failures.append("الإصلاح المقترح مش واضح")

    if not finding.mizan_approved:
        failures.append("ميزان لسا ما وافق")

    return {"approved": not failures, "failures": failures,
            "class_id": finding.class_id, "target": finding.target}
