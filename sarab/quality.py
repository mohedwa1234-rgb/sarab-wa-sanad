"""Seven quality rules injected into سراب وسند (Mohammed, 2026-12-24).

From his image, applied in code — not slogans:
1. Self-correction: review and fix the gap before sending.
2. Absolute honesty: say «معرفش» (unknown) instead of hallucinating.
3. Practitioner lens: market reality and fatal mistakes, no theory.
4. No filler: one-line conclusion + up to 3 reasons + one recommendation.
5. Plain explanation: Levantine Arabic with a daily-life analogy
   (internal reports to Mohammed; client drafts stay formal).
6. Source and evidence: every number/claim carries link + date;
   fact is separated from expectation.
7. Fierce critic before publishing: hunt the 3 strongest
   objections an opponent would use; fix, disclose, or reject.

Deterministic and key-free: this runs inside the scheduled brain
cycle without spending Mohammed's tokens.
"""
import re
from datetime import date

RULES = (
    ("self_correction", "التصحيح الذاتي",
     "يراجع إجابته بنفسه ويصلح أي ثغرة قبل ما يبعتها"),
    ("absolute_honesty", "الصدق المطلق",
     "يقول «معرفش» بصراحة بدل ما يهلوس ويألف أرقام"),
    ("practitioner_lens", "خبير عملي",
     "خبايا السوق والغلطات القاتلة عملياً بدون كلام نظري"),
    ("no_filler", "ممنوع الحشو",
     "الخلاصة في سطر + 3 أسباب + ترشيح مباشر واضح"),
    ("plain_explanation", "الشرح بالبلدي",
     "يبسط أي مصطلح معقد بتشبيه من حياتنا اليومية"),
    ("source_and_evidence", "بالمصدر والدليل",
     "كل رقم وخبر بالرابط والتاريخ، وتفريق الحقيقة من التوقع"),
    ("fierce_critic", "الناقد الشرس قبل النشر",
     "يصطاد أقوى 3 ثغرات قبل ما التعليقات تمسكك ويجهز الرد"),
)

UNKNOWN = "unknown / معرفش"


def unknown(reason):
    """Rule 2: an explicit unknown instead of a guessed value."""
    return {"value": None, "unknown": True, "label": UNKNOWN,
            "reason": reason}


def is_unknown(value):
    return value is None or (isinstance(value, dict)
                             and value.get("unknown") is True)


def claim(text, *, kind="fact", evidence_url=None, on=None):
    """Rule 6: a fact needs evidence link + date; an expectation
    must be labeled as one and never dressed as a fact."""
    if kind not in ("fact", "expectation"):
        raise ValueError(f"claim kind must be fact/expectation: {kind}")
    row = {"text": text, "kind": kind,
           "evidence_url": evidence_url,
           "date": on or date.today().isoformat()}
    problems = validate_claim(row)
    if problems:
        raise ValueError("; ".join(problems))
    return row


def validate_claim(row):
    problems = []
    if row.get("kind") == "fact":
        if not str(row.get("evidence_url") or "").startswith(
                ("http://", "https://")):
            problems.append("fact without evidence link / "
                            "حقيقة بلا رابط دليل")
        if not row.get("date"):
            problems.append("fact without date / حقيقة بلا تاريخ")
    elif row.get("kind") != "expectation":
        problems.append("claim kind is neither fact nor expectation")
    if not str(row.get("text") or "").strip():
        problems.append("empty claim")
    return problems


def brief(conclusion, reasons=(), recommendation=None):
    """Rule 4: conclusion in a line, up to 3 reasons, one direct
    recommendation. Extra reasons are cut, not padded."""
    lines = [str(conclusion).strip()]
    for reason in list(reasons)[:3]:
        lines.append(f"- {reason}")
    if recommendation:
        lines.append(f"الترشيح: {recommendation}")
    return "\n".join(lines)


# Rule 5: plain Levantine explanations for internal reports only.
PLAIN = {
    "insecure_http": "موقعهم زي محل بابه مفتوح بلا قفل: "
                     "الاتصال مش مشفر",
    "online_sales_gap": "عندهم بضاعة بس ما في شباك طلب: "
                        "الزبون ما بيقدر يطلب من الموقع",
    "hiring_tech": "عم يجيبوا ناس تقنية جداد، يعني الشغل "
                   "عم يكبر والمسؤولية بتكبر معه",
    "expansion": "فتحوا فرع جديد، زي ما تفتح محل ثاني: "
                 "أبواب أكثر بدها حماية أكثر",
    "export": "بضاعتهم بتسافر برا، وكل سوق جديد باب جديد",
    "old_site": "موقعهم زي واجهة محل ما تجددت من سنين",
    "sent_false": "الرسالة مكتوبة ومحفوظة عندنا، الشركة "
                  "لسا ما شافتها",
}


def plain(term):
    return PLAIN.get(term, UNKNOWN)


# ---------- rule 7: the fierce critic ----------
# Practitioner reality (rule 3): an offer that does not fit the
# business, or a "need" the client would laugh at, is fatal —
# the ADHAM lesson. A lone http site is a weak reason: turning
# on https is usually one free click, it does not by itself
# prove a $150/month need. Absence of online ordering convinces
# only a public-facing seller, never B2B/enterprise/state firms.
ENTERPRISE_GAP_KEYWORDS = (
    "ذخائر", "ammunition", "عقارية", "real estate", "investment",
    "استثمار", "pharmaceutique", "omnipharma", "pharma",
    "دوائية", "أدوية", "research", "داتا", "data ",
    "trading & contracting", "للبترول", "petroleum",
    "حفر", "drilling", "سفن", "shipyard")
LARGE_ORG_KEYWORDS = (
    "مجموعة", "group", "holding", "قابضة", "investment",
    "استثمار", "للبترول", "petroleum", "حفر", "drilling",
    "سفن", "shipyard", "للضيافة", "hospitality")


def _haystack(company, draft):
    return " ".join(str(x or "") for x in (
        company.get("name"), draft.get("company"),
        company.get("host"), draft.get("host"),
        company.get("sector"))).lower()


def fierce_critic(company, signals, email, draft, profile=None):
    """The 3 strongest objections to this draft, each with the
    prepared answer — or fatal=True when no honest answer exists.
    Returns {objections: [3], fatal: [...], tier: strong|weak|reject}."""
    profile = profile or {}
    hay = _haystack(company, draft)
    signal = draft.get("signal") or (
        signals[0]["kind"] if signals else None)
    offer = draft.get("offer")
    objections = []

    def add(objection, answer, fatal=False):
        objections.append({"objection": objection,
                           "answer": answer, "fatal": fatal})

    # Fatal offer-fit objections first (ADHAM lesson).
    if profile.get("is_tech") and offer == "website":
        add("إحنا شركة برمجيات، بنبني مواقع بنفسنا — عرضك "
            "مش إلنا", None, fatal=True)
    if signal == "online_sales_gap" and (
            not profile.get("public_sales")
            or any(k in hay for k in ENTERPRISE_GAP_KEYWORDS)):
        add("غياب الطلب الأونلاين مش حاجة عندنا: شغلنا مش "
            "بيع مباشر للجمهور، فسببك ما بيقنعنا", None,
            fatal=True)
    if signal == "old_site" and any(
            k in hay for k in ENTERPRISE_GAP_KEYWORDS):
        add("موقع قديم عند جهة كبيرة/حكومية بينحل بقسمها "
            "الداخلي، مش برسالة باردة", None, fatal=True)
    if not email or not email.get("source_url"):
        add("من وين جبت إيميلي؟", None, fatal=True)

    # Practitioner objections with honest answers (or none).
    if signal == "insecure_http":
        add("تفعيل https كبسة مجانية عند المستضيف، ليش أدفع "
            "150 بالشهر؟",
            "صح، https لحاله ما بيبرر الاشتراك؛ هو علامة "
            "إهمال أمني، والعرض فحص وحماية أوسع — بس "
            "السبب لحاله ضعيف")
    if signal == "export":
        add("عندنا أسواق خارجية من سنين وأمورنا ماشية",
            "التوسع بيزود سطح الهجوم، بس بلا حادثة أو "
            "تغيير جديد السبب ضعيف")
    if signal == "online_sales_gap" and not any(
            o["fatal"] for o in objections):
        add("زباينا بيطلبوا بالتلفون والواتساب، ما بدنا "
            "طلب أونلاين",
            "ممكن، عشان هيك العرض معاينة قبل/بعد بلا "
            "التزام — والسبب بيضل احتمالي مش مثبت")
    if any(k in hay for k in LARGE_ORG_KEYWORDS):
        add("إحنا مجموعة كبيرة وعندنا قسم تقنية داخلي",
            "غالباً صح؛ فرصة رد مجموعة كبيرة على رسالة "
            "باردة أضعف من شركة متوسطة")
    if signal in ("hiring_tech", "expansion"):
        add("التوظيف/التوسع ما يعني إننا بدنا خدمة أمن "
            "خارجية",
            "صح، هو توقيت مناسب للعرض مش إثبات حاجة؛ "
            "الرسالة بتقول لاحظنا، ما بتدّعي أكثر")
    add("مين إنتو؟ وكلاء ذكاء اصطناعي بيبعتوا إيميلات باردة؟",
        "مفصح بالرسالة من أول سطر، بإشراف بشري، وسطر "
        "رفض واضح بلا متابعة")
    add("السعر بالدولار الرقمي؟ كيف الدفع والثقة؟",
        "نطاق مكتوب وإذن صريح قبل أي لمس، والدفع بعد "
        "الاتفاق — ما في دفع قبل ما تشوف التفاصيل")

    objections = objections[:3]
    fatal = [o for o in objections if o["fatal"]]
    weak_signal = signal in ("insecure_http", "export",
                             "online_sales_gap", "old_site")
    if fatal:
        tier = "reject"
    elif weak_signal or any(k in hay for k in LARGE_ORG_KEYWORDS):
        tier = "weak"
    else:
        tier = "strong"
    return {"objections": objections, "fatal": fatal, "tier": tier,
            "rule": "fierce_critic"}


def self_correct_draft(draft, signals, closings):
    """Rule 1: fix the fixable gaps before ميزان sees the draft —
    raw evidence snippet, internal checking language, and a
    closing from the wrong offer. Returns (draft, fixes)."""
    draft = dict(draft)
    body = draft.get("body", "")
    fixes = []
    for s in signals or []:
        evidence = (s.get("evidence") or "").strip()
        if len(evidence) >= 25 and evidence in body:
            body = body.replace(evidence, "").strip()
            fixes.append("removed raw evidence snippet")
    if "صفحة مفحوصة" in body:
        body = re.sub(r"في \d+ صفحة مفحوصة", "في موقعكم", body)
        body = body.replace("صفحة مفحوصة", "الموقع")
        fixes.append("removed internal checking language")
    closing = closings.get(draft.get("offer"))
    if closing and closing not in body:
        for other, text in closings.items():
            if other != draft.get("offer") and text in body:
                body = body.replace(text, closing)
                fixes.append("closing replaced with the "
                             "chosen offer's closing")
                break
    draft["body"] = body
    return draft, fixes
