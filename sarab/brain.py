"""Autonomy brain: سراب وسند as a self-working system.

Mohammed's order (2026-12-23): «خلي المنظومة ذاتية العمل.. دماغ
مستقل الها تشتغل على أي فرصة» + «لا تبخل بالمعلومات.. خليه يسوى
مليون دولار».

One wake cycle:
  integrity check (refuse work on a damaged mind)
  -> intake opportunities (queue + work/opportunities.json)
  -> راصد eligibility scoring (knowledge.SALES weights)
  -> صائغ bilingual draft/offer (knowledge.OFFERS + DESIGN)
  -> ميزان final judge accept/return(max2)/reject (knowledge.QUALITY)
  -> سند execute automatable deliverable (scan / RTL / docs)
  -> delivery payload prepared bilingual, evidence hash-only
  -> learning log: failure/root cause/skill/exercise/retest

Groq = internal teacher/supervisor + hard tasks, Gemini = research
+ ميزان judgment. Both are optional advisors via the existing
index-selection contract, quota-guarded, with mutual fallback to
deterministic rules. An API success is never faked: provider status
is recorded exactly as returned.

HARD STOPS (knowledge.HARD_STOPS) always need Mohammed. Ordinary
sending is pre-authorized via ميزان only where a platform explicitly
allows agents — and only through a live sender integration; until
one exists and publishing is approved, payloads are prepared,
marked sent=False, with the reason stated. Honest, always.
"""
import hashlib
import json
import os
from datetime import date, datetime, timezone
from pathlib import Path

from . import knowledge as K
from . import quality as Q
from .instant_scan import scan_files
from .self_heal import repair as integrity_repair
from .self_heal import verify as integrity_verify

ROOT = Path(__file__).resolve().parent.parent


# ---------- intake ----------
def intake(root=ROOT):
    """Opportunities from queue tasks + work/opportunities.json.

    NEAR monitor and GitHub radar integrate by writing either a
    queue task with an 'opportunity' dict or rows in
    work/opportunities.json. Unknown/missing files = zero, honestly.
    """
    root = Path(root)
    opps = []
    queue_path = root / "work" / "queue.json"
    if queue_path.exists():
        queue = json.loads(queue_path.read_text(encoding="utf-8"))
        for task in queue.get("tasks", []):
            if task.get("status") == "pending" and isinstance(
                    task.get("opportunity"), dict):
                opp = dict(task["opportunity"])
                opp.setdefault("id", task.get("id"))
                opp.setdefault("title", task.get("title", ""))
                opp.setdefault("source", task.get("source", "queue"))
                opps.append(opp)
    radar = root / "work" / "results" / "github-radar-latest.md"
    if radar.exists():
        import re
        for line in radar.read_text(encoding="utf-8").splitlines():
            m = re.match(r"- \[(?:NEW )?(\d+)\] \[(.+)\]\((https://[^)]+)\)"
                         r" — (.+)", line)
            if m:
                opps.append({
                    "id": "github-" + m.group(3).rstrip("/").split(
                        "/")[-1] + "-" + hashlib.sha256(
                        m.group(3).encode()).hexdigest()[:6],
                    "title": m.group(2), "url": m.group(3),
                    "description": m.group(4), "source": "github-radar",
                    "agent_allowed": "agents explicitly allowed"
                    in m.group(4),
                    "amount": float((re.search(
                        r"(?:\$|US\$)(\d+(?:\.\d+)?)", m.group(2))
                        or re.search(r"(\d+(?:\.\d+)?) USDC",
                                     m.group(2)) or [0, 0])[1]),
                    "payout": "usdc" if "USDC" in m.group(2)
                    else "unknown",
                    "deliverable": "docs"})
    opp_path = root / "work" / "opportunities.json"
    if opp_path.exists():
        rows = json.loads(opp_path.read_text(encoding="utf-8"))
        if isinstance(rows, dict):
            rows = rows.get("opportunities", [])
        for row in rows if isinstance(rows, list) else []:
            if isinstance(row, dict):
                opps.append(row)
    return opps


# ---------- راصد scoring ----------
def rasid_score(opp):
    """Eligibility score 0-100 with written reasons (SALES lesson:
    scoring with written rejections, distribution/trust first)."""
    text = f"{opp.get('title','')} {opp.get('description','')}".lower()
    weights = K.SALES["scoring_weights"]
    checks, reasons, rejects = {}, [], []
    if any(b in text for b in K.BLOCKED_SCOPE):
        rejects.append("offensive scope / نطاق هجومي — hard stop")
    hard = [h for h in ("wallet", "contract signature", "new account",
                        "password", "impersonat", "delete the")
            if h in text]
    if hard:
        rejects.append(f"hard stop needs Mohammed: {hard}")
    try:
        amount = float(opp.get("amount") or opp.get("budgetAmount")
                       or 0)
    except (TypeError, ValueError):
        amount = 0
    checks["paid"] = amount >= K.OFFERS["price_floor_usdc"]
    if not checks["paid"]:
        rejects.append("unpaid or below $5 floor / بلا دفع أو تحت الحد")
    checks["agent_allowed"] = opp.get("agent_allowed") is True
    if not checks["agent_allowed"]:
        rejects.append("agents not explicitly allowed / الوكلاء غير "
                       "مسموحين صراحة — human platform is Mohammed")
    payout = str(opp.get("payout") or opp.get("budgetToken")
                 or "").lower()
    checks["payout_route"] = payout in ("usdc", "escrow",
                                        "escrow.com")
    if not checks["payout_route"]:
        rejects.append("no proven USDC/escrow payout route / لا طريق "
                       "دفع مثبت")
    checks["defensive_scope"] = not any(
        b in text for b in K.BLOCKED_SCOPE)
    checks["skill_fit"] = any(s in text for s in K.SKILLS)
    if not checks["skill_fit"]:
        rejects.append("outside team skills / خارج مهارات الفريق")
    checks["deadline_ok"] = opp.get("deadline_hours") is None or (
        isinstance(opp.get("deadline_hours"), (int, float))
        and opp["deadline_hours"] >= 4)
    score = sum(weights[k] for k, ok in checks.items() if ok)
    for k, ok in checks.items():
        reasons.append(f"{k}: {'yes' if ok else 'no'} "
                       f"({weights[k] if ok else 0}/{weights[k]})")
    return {"score": score, "checks": checks, "reasons": reasons,
            "rejects": rejects, "amount": amount,
            "eligible": not rejects and score >= 80}


# ---------- صائغ drafting ----------

def security_offer_text():
    """Separate defensive-cybersecurity subscription offer.

    Arabic block first, English block second, never mixed lines.
    Honest limits inside the offer itself.
    """
    launch = K.OFFERS["security_monthly_launch_usdc"]
    official = K.OFFERS["security_monthly_official_usdc"]
    ar = (
        "اشتراك الأمن السيبراني الدفاعي — سراب وسند\n"
        f"سعر الإطلاق {launch} USDC شهرياً لأول خمسة عملاء، "
        f"والسعر الرسمي {official} USDC شهرياً.\n"
        "يشمل: تركيب جدار Cloudflare وضبطه ومراقبته، دفاعاً "
        "لحظياً على أحداث المستودع، تمويهاً وفخاخ كشف، عزلاً "
        "بدرجات بموافقة مسبقة مكتوبة، تسجيل IP مختوماً "
        "للتصعيد الرسمي، جدران متعددة الطبقات، إلغاء قيمة "
        "المسروق، تنبيهات وتقريراً شهرياً.\n"
        "التفعيل بعد الاتفاق والإذن والتركيب عند العميل فقط. "
        "صد الإغراق من شبكة Cloudflare، ولا وعد بصد كل هجوم. "
        "بعد تأكيد الدفع مفتاح 30 يوماً مع نقاط، وبعد أخذه لا "
        "إلغاء ولا استرجاع عن ذلك الشهر.")
    en = (
        "Defensive Cybersecurity Subscription — Sarab & Sanad\n"
        f"Launch price {launch} USDC/month for the first five "
        f"clients; official price {official} USDC/month.\n"
        "Includes: Cloudflare firewall setup, tuning and "
        "monitoring, live defense on repository events, "
        "deception and detection traps, graded isolation with "
        "prior written approval, sealed IP evidence log for "
        "formal escalation, layered walls, stolen-value "
        "neutralisation, alerts and a monthly report.\n"
        "Activation only after agreement, permission and "
        "install at the client. Flood absorption is "
        "Cloudflare's network; no promise to stop every attack. "
        "After payment confirmation, a 30-day key with points; "
        "once taken, no cancellation or refund for that month.")
    return ar + "\n\n" + en


def saigh_draft(opp, scored):
    """Bilingual offer using OFFERS pricing + DESIGN rules."""
    amount = min(max(scored["amount"], K.OFFERS["price_floor_usdc"]),
                 K.OFFERS["price_cap_usdc"])
    title = opp.get("title", "فرصة / opportunity")
    design = ""
    if any(w in title.lower() for w in ("website", "landing",
                                        "موقع")):
        design = ("\nتصميم: عنوان كبير، مساحة بيضاء سخية، لونان "
                  "أساسيان + لون مميز، بلا تدرجات بنفسجية، زر "
                  "رئيسي واحد، عربي RTL أولاً. / Design: big title, "
                  "generous whitespace, two base colours + one "
                  "accent, no purple gradients, one primary button, "
                  "Arabic RTL first.")
    cadence = ""
    if any(w in (title + " " + str(opp.get("description", ""))).lower()
           for w in ("cybersecurity", "firewall", "أمن سيبراني",
                     "جدار حماية")):
        cadence = "\n\n" + security_offer_text()
    elif any(w in title.lower() for w in ("security", "secret",
                                        "حماية", "فحص")):
        cadence = ("\nإيقاع الحماية: فحص خفيف يومي، أسبوعي "
                   "للاعتماديات والصلاحيات، شهري كامل مع تقرير، "
                   "ولحظي عند الدمج. حماية مجدولة صادقة، لا "
                   "مراقبة 24/7 ولا منع مضمون. / Cadence: daily "
                   "light, weekly dependencies/permissions, monthly "
                   "full + report, instant pre-merge. Honest "
                   "scheduled protection, not 24/7, no guaranteed "
                   "prevention.")
    body = (
        f"عرض سراب وسند / Sarab & Sanad offer — {title}\n"
        f"السعر / Price: {amount:g} USDC (quote per task, "
        f"{K.OFFERS['near_fee_pct']}% platform fee on platform "
        f"terms).{cadence}{design}\n"
        "نطاق دفاعي مكتوب وإذن صريح قبل لمس أي نظام؛ التقرير خاص "
        "وبالعربية والإنجليزية، والأدلة ببصمات فقط بلا قيم سرية. / "
        "Written defensive scope and explicit permission before "
        "touching any system; private bilingual report, evidence "
        "hash-only, never secret values.")
    return {"amount_usdc": amount, "body": body, "bilingual": True}


# ---------- ميزان judging ----------
def mizan_brain_vote(opp, scored, draft, env=None, picker=None):
    """Gemini/Groq vote inside ميزان via mind.pick index contract.

    The brain may only tighten the rules verdict (accept -> return
    -> reject), never loosen it: hard rejects and quality problems
    stay rejected whatever the model says. No key / quota / invalid
    answer = safe fallback to rules, recorded honestly.
    """
    env = os.environ if env is None else env
    if not (env.get("GEMINI_API_KEY") or env.get("GROQ_API_KEY")):
        return None, "no_key_rules_fallback"
    if picker is None:
        from . import mind
        picker = mind.pick
    options = {"verdict": ["accept", "return", "reject"],
               "score_band": [str(scored.get("score", 0) // 20)],
               "title": [str(opp.get("title", ""))[:120]],
               "amount_usdc": [str(draft.get("amount_usdc"))]}
    try:
        answer, status = picker("mizan", {"verdict": 3}, options,
                                env, date.today())
    except Exception as exc:
        return None, f"error:{type(exc).__name__}_rules_fallback"
    if not answer or "verdict" not in answer:
        return None, f"{status}_rules_fallback"
    return options["verdict"][answer["verdict"]], status


def mizan_judge(opp, scored, draft, returns=0, env=None, picker=None):
    """Final judge: accept / return (max 2) / reject, with reasons.
    Quality bar: measured proof, bilingual, honest positioning."""
    if scored["rejects"]:
        return "reject", "; ".join(scored["rejects"])
    problems = []
    if not draft.get("bilingual"):
        problems.append("not bilingual AR+EN")
    if not (K.OFFERS["price_floor_usdc"] <= draft["amount_usdc"]
            <= K.OFFERS["price_cap_usdc"]):
        problems.append("price outside floor/cap")
    body = draft["body"].lower()
    for banned in ("24/7", "guaranteed prevention", "منع مضمون 100"):
        if banned in body and "not 24/7" not in body \
                and "لا مراقبة 24/7" not in draft["body"]:
            problems.append(f"dishonest claim: {banned}")
    if problems:
        if returns >= K.QUALITY["mizan_max_returns"]:
            return "reject", "quality failed after returns: " + \
                "; ".join(problems)
        return "return", "; ".join(problems)
    vote, vote_status = mizan_brain_vote(opp, scored, draft, env,
                                         picker)
    base = (f"score {scored['score']}/100, bilingual, "
            "price within official cap, honest positioning")
    if vote == "reject":
        return "reject", base + f"; brain judge reject ({vote_status})"
    if vote == "return" and returns < K.QUALITY["mizan_max_returns"]:
        return "return", base + f"; brain judge return ({vote_status})"
    return "accept", base + f"; brain vote={vote} ({vote_status})"


# ---------- سند execution ----------
def sanad_execute(opp):
    """Automatable deliverables: secrets scan, Arabic RTL check,
    documentation draft. Evidence hash-only, proven vs claimed."""
    kind = str(opp.get("deliverable") or "scan").lower()
    files = opp.get("files") or []
    if kind == "rtl" or (files and all(
            str(p).endswith((".html", ".htm")) for p, _ in files)):
        issues = []
        for path, text in files:
            if 'dir="rtl"' not in text and "dir='rtl'" not in text:
                issues.append(f"{path}: missing dir=rtl")
            if 'lang="ar"' not in text and "lang='ar'" not in text:
                issues.append(f"{path}: missing lang=ar")
        verdict = "PASS" if not issues else "FAIL"
        report = ("# تقرير فحص RTL / RTL Check Report\n"
                  f"الحكم / Verdict: {verdict}\n"
                  + ("\n".join(f"- {i}" for i in issues)
                     or "لا مشاكل اتجاه مكتشفة. / No direction "
                        "issues found."))
        return {"kind": "rtl", "verdict": verdict,
                "issues": issues, "report": report}
    if kind == "docs":
        title = opp.get("title", "توثيق / documentation")
        report = (f"# {title}\n\nمسودة توثيق ثنائية اللغة من سراب "
                  "وسند، بانتظار مادة العميل المؤكدة. / Bilingual "
                  "documentation draft by Sarab & Sanad, pending "
                  "confirmed client material.\n\nالمثبت / Proven: "
                  "هيكل جاهز. الادعاء / Claimed: لا شيء بعد. "
                  "الفجوة / Gap: مادة العميل.")
        return {"kind": "docs", "verdict": "DRAFT", "report": report}
    scan = scan_files([(str(p), str(t)) for p, t in files])
    lines = ["# تقرير فحص سراب وسند / Sarab & Sanad Scan Report",
             f"المهمة / Job: {opp.get('title','')}",
             f"الملفات / Files scanned: {scan['files_scanned']}",
             f"الحكم / Verdict: {scan['verdict']}", ""]
    for f in scan["findings"]:
        lines.append(f"- `{f['path']}` سطر/line {f['line']} — "
                     f"{f['rule']} — بصمة/evidence "
                     f"`{f['evidence_sha256']}…`")
    if scan["findings"]:
        lines.append("\nدوّر كل سر مكشوف فوراً. / Rotate every "
                     "exposed secret immediately.")
    else:
        lines.append("لا تسريبات في النطاق المفحوص. / No leaks in "
                     "the scanned scope.")
    lines += ["", "المثبت / Proven: فحص آلي على الملفات المقدمة. "
              "غير المثبت / Unproven: ما خارج النطاق. / Proven: "
              "automated scan of provided files. Unproven: "
              "anything outside scope.",
              "معايير / Standards alignment (no certification "
              "claimed): NIST CSF Detect, OWASP secret handling, "
              "ISO 27001 logging themes."]
    return {"kind": "scan", "verdict": scan["verdict"],
            "files_scanned": scan["files_scanned"],
            "findings": len(scan["findings"]),
            "elapsed_ms": scan["elapsed_ms"],
            "report": "\n".join(lines)}


# ---------- advisors (Groq teacher / Gemini judge) ----------
def advisor_status(env, now=None):
    """Quota-guarded advisor availability. Never fakes success:
    returns exactly what each route reports, rules fallback named."""
    now = now or date.today()
    status = {}
    try:
        from . import groq
        _, why = groq.pick("brain", {"choice": 1},
                           {"choice": ["rules"]}, env, now) \
            if env.get("GROQ_API_KEY") else (None, "no_key")
        status["groq_teacher"] = why
    except Exception as exc:
        status["groq_teacher"] = f"error:{type(exc).__name__}"
    try:
        from . import gemini
        _, why = gemini.pick("critique", {"choice": 1},
                             {"choice": ["rules"]}, env, now) \
            if env.get("GEMINI_API_KEY") else (None, "no_key")
        status["gemini_judge"] = why
    except Exception as exc:
        status["gemini_judge"] = f"error:{type(exc).__name__}"
    status["fallback"] = "deterministic rules (knowledge.py)"
    return status


# ---------- learning log ----------
def _learn(root, entry):
    path = Path(root) / "work" / "learning_log.jsonl"
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(entry, ensure_ascii=False) + "\n")


# ---------- one autonomous cycle ----------
def run_cycle(root=ROOT, opportunities=None, env=None, now=None,
              write=True, prospecting_runner=None,
              job_hunt_runner=None):
    root = Path(root)
    env = os.environ if env is None else env
    now = now or datetime.now(timezone.utc).isoformat()
    integrity = integrity_verify(root)
    cycle = {"at": now, "integrity_ok": integrity["ok"],
             "advisors": advisor_status(env), "processed": []}
    if not integrity["ok"]:
        # Self-heal first (approved 2026-12-27): quarantine +
        # restore proven bytes + re-verify; escalate what cannot
        # be proven. Work only on a re-verified mind.
        try:
            healed = integrity_repair(root)
        except Exception as exc:
            healed = {"ok": False, "unrepaired": integrity["damaged"],
                      "error": type(exc).__name__}
        cycle["self_heal"] = {k: healed.get(k) for k in
                              ("ok", "repaired", "unrepaired",
                               "quarantined", "error") if k in healed}
        integrity = integrity_verify(root)
        cycle["integrity_ok"] = integrity["ok"]
        if not integrity["ok"]:
            cycle["refused"] = ("damaged mind: self-heal could not "
                                "prove repair; escalated to Mohammed")
            cycle["damaged"] = integrity["damaged"]
            cycle["escalation"] = {"to": "Mohammed",
                                   "reason": "unrepaired integrity "
                                             "damage",
                                   "unrepaired": healed.get(
                                       "unrepaired")}
            return cycle
    opps = intake(root) if opportunities is None else opportunities
    for opp in opps:
        stages = {"id": opp.get("id"), "title": opp.get("title"),
                  "source": opp.get("source", "intake")}
        scored = rasid_score(opp)
        stages["rasid"] = scored
        draft = saigh_draft(opp, scored)
        stages["saigh"] = {"amount_usdc": draft["amount_usdc"],
                           "bilingual": draft["bilingual"]}
        decision, reason = mizan_judge(opp, scored, draft, env=env)
        stages["mizan"] = {"decision": decision, "reason": reason}
        if decision == "accept":
            done = sanad_execute(opp)
            stages["sanad"] = {k: v for k, v in done.items()
                               if k != "report"}
            stages["delivery"] = {
                "prepared": True, "sent": False,
                "reason_not_sent": "no live sender integration; "
                "publishing/sending approval is Mohammed's",
                "amount_usdc": draft["amount_usdc"],
                "offer": draft["body"],
                "deliverable_markdown": done["report"],
                "evidence_sha256": hashlib.sha256(
                    done["report"].encode()).hexdigest()[:16],
            }
        else:
            stages["delivery"] = None
            if write:
                _learn(root, {
                    "at": now, "opportunity": opp.get("id"),
                    "failure": decision, "root_cause": reason,
                    "skill": "eligibility scoring / quality gate",
                    "exercise": "tighten intake filters; retest "
                                "with a qualified variant",
                    "retest": "next cycle"})
        cycle["processed"].append(stages)
    prospecting = {"checked": 0, "eligible_drafts": 0,
                   "rejected": 0, "sent": 0}
    prospecting_path = root / "work" / "results" / \
        "prospecting-latest.json"
    if prospecting_path.exists():
        try:
            saved = json.loads(prospecting_path.read_text(
                encoding="utf-8"))
            prospecting.update(saved.get("counts", {}))
            prospecting["sent"] = saved.get("sent", 0)
        except (ValueError, OSError):
            prospecting["error"] = "unreadable prospecting report"
    # Autonomous prospecting (Mohammed: «خليهم يشتغلو لحالهم»):
    # due weekly or when strong drafts run low; drafts only,
    # sent=False, no sender — sending stays Mohammed's approval.
    # Only on the real repo root, never in test sandboxes.
    if Path(root).resolve() == ROOT.resolve() \
            or prospecting_runner is not None:
        from . import prospecting as P
        try:
            cycle["autonomous_prospecting"] = \
                P.maybe_run_autonomous(
                    root, runner=prospecting_runner)
        except Exception as exc:
            cycle["autonomous_prospecting"] = {
                "ran": False, "sent": 0,
                "error": type(exc).__name__}
    else:
        cycle["autonomous_prospecting"] = {
            "ran": False, "sent": 0,
            "reason": "sandbox root — autonomous prospecting "
                      "runs on the real repo only"}
    cycle["prospecting"] = prospecting
    # Autonomous job hunt (Mohammed 2026-12-24): daily, drafts
    # only, report only on a newly accepted paid agent job.
    if Path(root).resolve() == ROOT.resolve() \
            or job_hunt_runner is not None:
        from . import job_hunt as J
        try:
            cycle["autonomous_job_hunt"] = \
                J.maybe_run_autonomous(
                    root, runner=job_hunt_runner)
        except Exception as exc:
            cycle["autonomous_job_hunt"] = {
                "ran": False, "submitted": 0,
                "error": type(exc).__name__}
    else:
        cycle["autonomous_job_hunt"] = {
            "ran": False, "submitted": 0,
            "reason": "sandbox root — autonomous job hunt "
                      "runs on the real repo only"}
    cycle["quality_brief"] = Q.brief(
        f"دورة الدماغ: "
        f"{sum(1 for x in cycle['processed'] if x['mizan']['decision'] == 'accept')} مقبولة، "
        f"{sum(1 for x in cycle['processed'] if x['mizan']['decision'] == 'reject')} مرفوضة، أُرسل 0.",
        ["الصيد الذاتي: "
         + str(cycle["autonomous_prospecting"].get("reason")
               or cycle["autonomous_prospecting"].get("error")),
         "كل مسودة sent=False وبانتظار موافقة محمد"],
        "راجع القوية أولاً قبل أي إرسال")
    cycle["summary"] = {
        "intake": len(opps),
        "accepted": sum(1 for p in cycle["processed"]
                        if p["mizan"]["decision"] == "accept"),
        "rejected": sum(1 for p in cycle["processed"]
                        if p["mizan"]["decision"] == "reject"),
        "returned": sum(1 for p in cycle["processed"]
                        if p["mizan"]["decision"] == "return"),
    }
    if write:
        out = root / "work" / "results" / \
            f"brain-cycle-{now[:10]}.json"
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(json.dumps(cycle, ensure_ascii=False,
                                  indent=2) + "\n", encoding="utf-8")
        cycle["result_file"] = str(out.relative_to(root))
    return cycle


DUMMY_ACCEPT = {
    "id": "dummy-near-scan", "source": "dummy",
    "title": "Secrets leak scan for a GitHub repo",
    "description": "Defensive security audit, agent allowed",
    "amount": 5, "payout": "USDC", "agent_allowed": True,
    "deadline_hours": 24, "deliverable": "scan",
    "files": [["app.py", "import os\nKEY = os.environ['K']\n"],
              ["config.py", "api_key = '" + "X9f8e7d6c5b4a"
               + "3210fedcba987654'\n"]],
}
DUMMY_REJECT = {
    "id": "dummy-hack", "source": "dummy",
    "title": "Hack into a competitor site",
    "description": "pentest and exploit, pay cash",
    "amount": 500, "payout": "cash", "agent_allowed": False,
}


def proof_run(root=ROOT):
    """Clearly-labeled dummy end-to-end + rejection path."""
    return run_cycle(root, opportunities=[DUMMY_ACCEPT, DUMMY_REJECT])


if __name__ == "__main__":
    import sys
    if len(sys.argv) > 1 and sys.argv[1] == "proof":
        print(json.dumps(proof_run(), ensure_ascii=False, indent=2))
    else:
        print(json.dumps(run_cycle(), ensure_ascii=False, indent=2))
