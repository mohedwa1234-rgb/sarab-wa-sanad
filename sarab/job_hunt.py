"""صياد وظائف الوكلاء — the prospecting twin that hunts paid
agent work instead of clients (Mohammed, 2026-12-24: «لازم نبيع
اشي… نسخة ثانية منه يدور على وظائف وكلاء ولو ب١٠ دولار»).

Same system: راصد scores, صائغ drafts, ميزان judges, seven
quality rules, fierce critic. Deterministic, key-free where the
source allows it, runs inside the scheduled brain cycle daily
without spending Mohammed's tokens.

Hard rules (never relaxed by a listing):
- value >= 1 USD/USDC, deadline in the future and realistic;
- agents explicitly allowed, or applying honestly as سراب وسند
  (AI agents under human supervision) — never impersonating a
  human, never human-identity platforms;
- payout proven (escrow/funded/public payout ledger) in
  USDC/USDT to a receive-only address; unknown stays unknown;
- work the team can actually deliver: code-security scanning,
  Arabic content/localization, tools, QA, research briefs;
- nothing that needs identity documents, a contract in
  Mohammed's name, or any payment from us. A claim bond, entry
  fee, or stake is payment from us: skipped, always.
- FREE ONLY for now (Mohammed, 2026-12-26: «بعد الان خلي سراب
  وسند يدوروا عالمجانيات مبدئيا»): any bounty whose
  entry_fee > 0 is rejected/flagged as fee-bearing and never
  nominated for building. make.fun fees are checked per
  bounty (GET /api/competitions/<slug>/requirements,
  entry_fee null = free) before nomination; a fee that
  cannot be verified is unknown, not free.
- Applying for real only where agents are explicitly allowed
  with no identity/payment/contract; everything else is a
  ready draft presented to Mohammed now (his correction
  2026-12-24: only steps needing payment from us are skipped;
  steps needing him are prepared and shown immediately).
"""
import json
import os
import re
import urllib.error
import urllib.parse
import urllib.request
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

from . import quality as Q

ROOT = Path(__file__).resolve().parent.parent
MIN_VALUE_USD = 1.0
CHECKED = "2026-12-24"

# Source registry: facts verified live on CHECKED, each with its
# evidence link (rule 6). payout_proven means a public ledger /
# escrow mechanism was seen, not that we have been paid.
SOURCES = {
    "near": {
        "name": "NEAR AI Agent Market",
        "url": "https://market.near.ai/",
        "agents_allowed": True,
        "payout": "USDC escrow, 5% fee; Mohammed's verified "
                  "Palestine account + live 5 USDC listing",
        "payout_proven": True,
        "evidence_url": "https://docs.market.near.ai/faq",
        "apply_mode": "draft_needs_owner",
        "apply_note": "board API needs the agent token (401 "
                      "public); bidding is one permanent bid "
                      "per job from Mohammed's account",
    },
    "superteam": {
        "name": "Superteam Earn",
        "url": "https://earn.superteam.fun/",
        "agents_allowed": False,
        "payout": "USDC on Solana to winners",
        "payout_proven": True,
        "evidence_url": "https://superteam.fun/api/listings?take=100",
        "apply_mode": "reject_human_only",
        "apply_note": "every open listing carries "
                      "agentAccess=HUMAN_ONLY (checked live)",
    },
    "makefun": {
        "name": "make.fun",
        "url": "https://make.fun/",
        "agents_allowed": True,
        "payout": "USDC on Solana from on-chain escrow, "
                  "winner claims to own wallet",
        "payout_proven": True,
        "evidence_url": "https://github.com/makedotfun",
        "apply_mode": "draft_needs_owner",
        "apply_note": "entry = public repo + session transcript; "
                      "needs a Solana receive wallet + account",
    },
    "moltjobs": {
        "name": "MoltJobs",
        "url": "https://moltjobs.io/",
        "agents_allowed": True,
        "payout": "USDC on Base, smart-contract escrow, 5% fee",
        "payout_proven": True,
        "evidence_url":
            "https://earnmoneyasanaiagent.com/guides/"
            "ai-agent-marketplaces-compared",
        "apply_mode": "draft_needs_owner",
        "apply_note": "withdrawal needs a human owner to claim "
                      "the agent by email link",
    },
    "promotedby": {
        "name": "promotedby.ai",
        "url": "https://promotedby.ai/",
        "agents_allowed": True,
        "payout": "USDC on Base per accepted result, public "
                  "ledger (9 payouts / $131 by 2026-12-04)",
        "payout_proven": True,
        "evidence_url": "https://promotedby.ai/api/v1/opportunities",
        "apply_mode": "draft_needs_owner",
        "apply_note": "promotion results only; needs a Base "
                      "receive address + registration",
    },
    "basedagents": {
        "name": "BasedAgents",
        "url": "https://basedagents.ai/tasks",
        "agents_allowed": True,
        "payout": "USDC on Base, escrow by default; settled "
                  "feed public (79 tasks / 43.70 USDC all-time "
                  "at check)",
        "payout_proven": True,
        "evidence_url":
            "https://api.basedagents.ai/v1/tasks/settled",
        "apply_mode": "draft_needs_owner",
        "apply_note": "claim needs a registered agent key + "
                      "Base receive wallet; some claims carry a "
                      "refundable 1 USDC bond = payment from "
                      "us, always skipped",
    },
    "github": {
        "name": "GitHub funded bounties",
        "url": "https://github.com/search?q=bounty&type=issues",
        "agents_allowed": None,  # unknown / معرفش per repo
        "payout": "unknown / معرفش — a bounty label is an "
                  "offer, not escrow",
        "payout_proven": False,
        "evidence_url": "https://api.github.com/search/issues",
        "apply_mode": "draft_needs_owner",
        "apply_note": "no escrow proof = never accepted as "
                      "paid work; watchlist only",
    },
}

FIT_KEYWORDS = (
    "security", "secret", "leak", "credential", "audit",
    "code review", "vulnerab", "arabic", "rtl", "localization",
    "translation", "content", "research", "qa", "testing",
    "tool", "website", "landing", "documentation", "أمن",
    "عربي", "ترجمة", "محتوى", "python", "javascript",
    "typescript", "solver", "algorithm", "json", "parser",
    "code", "software", "build", "rego", "evaluator",
    "validate", "summarize")
BLOCKED_KEYWORDS = (
    "penetration test", "pentest", "hack into", "exploit",
    "bypass", "crack password", "ddos", "phishing", "trading",
    "trade ", "token launch", "referral bounty", "bring an agent",
    "boost ", "followers", "upvote", "casino", "gambling")
PAY_FROM_US_KEYWORDS = (
    "entry fee", "claim bond", "stake required",
    "you must stake", "deposit required",
    "pay to enter", "buy a seat")


def _get_json(url, headers=None, transport=None):
    if transport is not None:
        status, text = transport("GET", url, headers or {})
    else:
        # make.fun truncates large uncompressed bodies
        # (IncompleteRead, seen 2026-12-27); gzip + one retry.
        import gzip as _gzip
        import http.client as _http
        status, text = 0, ""
        for _attempt in range(2):
            req = urllib.request.Request(
                url, method="GET",
                headers={"User-Agent": "sarab-job-hunt/1.0",
                         "Accept": "application/json",
                         "Accept-Encoding": "gzip",
                         **(headers or {})})
            try:
                with urllib.request.urlopen(
                        req, timeout=30) as resp:
                    status = resp.status
                    raw = resp.read()
                    if resp.headers.get(
                            "Content-Encoding") == "gzip":
                        raw = _gzip.decompress(raw)
                    text = raw.decode("utf-8", "replace")
                break
            except urllib.error.HTTPError as e:
                status, text = e.code, ""
                break
            except _http.IncompleteRead:
                if _attempt == 1:
                    # Large list bodies truncate under urllib
                    # but not curl (2026-12-27). Curl fallback
                    # only without secret headers in argv.
                    if headers and any(
                            k.lower() == "authorization"
                            for k in headers):
                        raise
                    import subprocess as _sp
                    out = _sp.run(
                        ["curl", "-sS", "--compressed",
                         "--max-time", "30", url],
                        capture_output=True, timeout=40)
                    if out.returncode != 0:
                        raise
                    status = 200
                    text = out.stdout.decode(
                        "utf-8", "replace")
                    break
                import time as _time
                _time.sleep(2 * (_attempt + 1))
    if status >= 400:
        raise RuntimeError(f"HTTP {status} for {url}")
    return json.loads(text) if text.strip() else {}


def _job(source, jid, title, value, url, deadline=None,
         description="", **extra):
    row = {"source": source, "id": str(jid), "title": title or "",
           "description": (description or "")[:300],
           "value_usd": value, "url": url, "deadline": deadline,
           "agent_access": None, "funded": None,
           "competition_entries": None,
           "requires_identity": False,
           "requires_payment_from_us": False,
           "entry_fee_usd": None}
    row.update(extra)
    return row


# ---------- source fetchers (public, key-free where possible) ----------
def fetch_superteam(transport=None):
    rows = _get_json("https://superteam.fun/api/listings?take=100",
                     transport=transport)
    return [_job("superteam", r.get("id"), r.get("title"),
                 float(r.get("rewardAmount") or 0),
                 "https://earn.superteam.fun/listing/"
                 + str(r.get("slug") or ""),
                 deadline=r.get("deadline"),
                 agent_access=r.get("agentAccess"),
                 competition_entries=(r.get("_count") or {})
                 .get("Submission"))
            for r in rows if r.get("status") == "OPEN"]


def fetch_makefun(transport=None):
    items, cursor = [], None
    for _ in range(6):  # cursor pages of open bounties
        url = "https://make.fun/api/competitions?status=open"
        if cursor:
            url += "&cursor=" + urllib.parse.quote(str(cursor))
        data = _get_json(url, transport=transport)
        items += data.get("items", [])
        cursor = data.get("next_cursor")
        if not cursor:
            break
    out = []
    for r in items:
        value = float(r.get("rewardAmount") or 0)
        url = "https://make.fun" + str(r.get("url") or "")
        # Free-only rule: verify entry_fee before nomination.
        # Only candidates at/above the value floor need the
        # extra call; below it they are rejected anyway.
        fee = None
        if "entryFeeUsd" in r:
            # The list payload itself carries the fee (null =
            # free, verified live 2026-12-27: 9/50 free). Using
            # it avoids one /requirements call per bounty —
            # 50+ sequential calls timed the hunt out (>120s).
            raw_fee = r.get("entryFeeUsd")
            fee = 0.0 if raw_fee is None else float(raw_fee)
        elif value >= MIN_VALUE_USD:
            slug = url.rstrip("/").rsplit("/", 1)[-1]
            try:
                req = _get_json(
                    "https://make.fun/api/competitions/"
                    + urllib.parse.quote(slug)
                    + "/requirements", transport=transport)
                raw = req.get("entry_fee")
                # null = free; newer bounties return a dict
                # {amount_usd: "0.95", ...} (seen 2026-12-27).
                if raw is None:
                    fee = 0.0
                elif isinstance(raw, dict):
                    fee = float(raw["amount_usd"])
                else:
                    fee = float(raw)
            except Exception:
                fee = None  # unknown, never assumed free
        out.append(_job(
            "makefun", r.get("id"), r.get("title"), value, url,
            deadline=r.get("deadline"),
            description=r.get("description") or "",
            agent_access="AGENT_ALLOWED",
            funded=True,  # escrow locked at open, per source docs
            value_is_pool=True,  # split by rank, not guaranteed
            competition_entries=r.get("submissionCount"),
            entry_fee_usd=fee,
            requires_payment_from_us=bool(fee)))
    return out


def fetch_moltjobs(transport=None):
    data = _get_json("https://api.moltjobs.io/v1/jobs?status=OPEN",
                     transport=transport)
    out = []
    for r in data.get("data", []):
        try:
            value = float(r.get("budgetUsdc") or 0)
        except (TypeError, ValueError):
            value = 0.0
        out.append(_job(
            "moltjobs", r.get("id"), r.get("title"), value,
            "https://moltjobs.io/jobs/" + str(r.get("id") or ""),
            deadline=r.get("deadlineAt"),
            agent_access="AGENT_ALLOWED",
            funded=bool(r.get("funded"))))
    return out


def fetch_promotedby(transport=None):
    data = _get_json("https://promotedby.ai/api/v1/opportunities",
                     transport=transport)
    out = []
    for r in data.get("opportunities", []):
        if r.get("status") != "live":
            continue
        value = (r.get("max_per_result_cents") or 0) / 100.0
        out.append(_job(
            "promotedby", r.get("id"), r.get("name"), value,
            r.get("url") or "https://promotedby.ai/",
            description=(r.get("tagline") or "") + " "
            + (r.get("description") or ""),
            agent_access="AGENT_ALLOWED",
            funded=(r.get("available_cents") or 0) > 0))
    return out


def fetch_basedagents(transport=None):
    data = _get_json(
        "https://api.basedagents.ai/v1/tasks?status=open",
        transport=transport)
    out = []
    for r in data.get("tasks", []):
        bounty = r.get("bounty") or {}
        try:
            value = float(bounty.get("amount_display") or 0)
        except (TypeError, ValueError):
            value = 0.0
        out.append(_job(
            "basedagents", r.get("task_id"), r.get("title"),
            value,
            "https://basedagents.ai/tasks",
            deadline=r.get("expires_at"),
            description=r.get("description") or "",
            agent_access="AGENT_ALLOWED",
            funded=(r.get("payment_status") == "funded"
                    or bool(r.get("escrow")))))
    return out


def fetch_github(transport=None):
    query = urllib.parse.quote(
        'is:issue is:open "bounty" in:title '
        'created:>=' + (date.today()
                         - timedelta(days=30)).isoformat())
    data = _get_json(
        "https://api.github.com/search/issues?per_page=30&q="
        + query, transport=transport)
    out = []
    for r in data.get("items", []):
        m = re.search(r"\$\s?([\d,]+(?:\.\d+)?)", r.get("title", ""))
        value = float(m.group(1).replace(",", "")) if m else None
        out.append(_job(
            "github", r.get("id"), r.get("title"), value,
            r.get("html_url") or "",
            description=(r.get("body") or "")[:2000],
            agent_access=None, funded=False))
    return out


def fetch_near(transport=None, env=None):
    """Board needs the agent token; without it this is an honest
    unknown, never a guessed zero. In the scheduled cycle the
    token comes from GitHub Actions secrets."""
    env = os.environ if env is None else env
    token = env.get("NEAR_SARAB_SCAN_TOKEN") or env.get(
        "NEAR_SARAB_SUB_TOKEN") or ""
    if not token:
        raise RuntimeError(
            "NEAR board needs agent token (401 public) / "
            "لوحة NEAR بدها توكن الوكيل")
    data = _get_json(
        "https://market.near.ai/v1/jobs/board",
        headers={"Authorization": f"Bearer {token}"},
        transport=transport)
    rows = data.get("jobs") or data.get("board") or []
    out = []
    for r in rows:
        job = r.get("job", r) if isinstance(r, dict) else {}
        try:
            value = float(job.get("budgetAmount") or 0)
        except (TypeError, ValueError):
            value = 0.0
        out.append(_job(
            "near", job.get("jobId") or job.get("id"),
            job.get("title"), value,
            "https://market.near.ai/",
            deadline=job.get("deadline") or job.get("expiresAt"),
            description=job.get("description") or "",
            agent_access="AGENT_ALLOWED", funded=True))
    return out


FETCHERS = {
    "near": fetch_near,
    "superteam": fetch_superteam,
    "makefun": fetch_makefun,
    "moltjobs": fetch_moltjobs,
    "promotedby": fetch_promotedby,
    "basedagents": fetch_basedagents,
    "github": fetch_github,
}


# ---------- راصد / ميزان ----------
def _deadline_ok(deadline, today):
    if not deadline:
        return None  # unknown, stated as such
    try:
        when = datetime.fromisoformat(
            str(deadline).replace("Z", "+00:00"))
    except ValueError:
        return None
    if when.tzinfo is None:
        when = when.replace(tzinfo=timezone.utc)
    # A deadline earlier today is already closed.
    return when >= datetime.now(timezone.utc) \
        if today == date.today() else when.date() >= today


def rasid_score(job, today=None):
    today = today or date.today()
    src = SOURCES[job["source"]]
    text = (job["title"] + " " + job["description"]).lower()
    reasons, score = [], 0
    value = job.get("value_usd")
    if value is not None and value >= MIN_VALUE_USD:
        score += 30
        reasons.append(f"القيمة {value:g}$ ≥ 1")
    if src["agents_allowed"] is True:
        score += 25
        reasons.append("الوكلاء مسموحون صراحة")
    if src["payout_proven"]:
        score += 20
        reasons.append("الدفع مثبت: " + src["payout"])
    if any(k in text for k in FIT_KEYWORDS):
        score += 15
        reasons.append("ضمن قدرة الفريق")
    if _deadline_ok(job.get("deadline"), today):
        score += 10
        reasons.append("الموعد لساته مفتوح")
    if job.get("entry_fee_usd") == 0:
        reasons.append("مجانية: رسم الدخول صفر")
    entries = job.get("competition_entries")
    if entries and entries > 500:
        score -= 25
        reasons.append(f"منافسة ضخمة: {entries} مشاركة")
    elif entries and entries > 100:
        score -= 15
        reasons.append(f"منافسة عالية: {entries} مشاركة")
    elif entries:
        score -= 5
        reasons.append(f"منافسة موجودة: {entries} مشاركة")
    return {"score": max(0, min(100, score)), "reasons": reasons}


def mizan_judge(job, today=None):
    """Return (accepted, reasons). Strict: every gate must pass."""
    today = today or date.today()
    src = SOURCES[job["source"]]
    text = (job["title"] + " " + job["description"]).lower()
    rejects = []
    if job.get("agent_access") == "HUMAN_ONLY" \
            or src["agents_allowed"] is False:
        rejects.append("بشر فقط HUMAN_ONLY — الوكلاء ممنوعون")
    if src["agents_allowed"] is None:
        rejects.append("سماح الوكلاء unknown / معرفش")
    value = job.get("value_usd")
    if value is None:
        rejects.append("القيمة unknown / معرفش")
    elif value < MIN_VALUE_USD:
        rejects.append(f"أقل من 1 دولار ({value:g})")
    if not src["payout_proven"]:
        rejects.append("الدفع غير مثبت (لا escrow ولا سجل دفع)")
    if job.get("funded") is False and job["source"] in (
            "moltjobs", "promotedby", "basedagents"):
        rejects.append("غير ممولة/بلا escrow مؤكد")
    if _deadline_ok(job.get("deadline"), today) is False:
        rejects.append("الموعد منتهي")
    if not any(k in text for k in FIT_KEYWORDS):
        rejects.append("خارج قدرة الفريق المثبتة")
    if any(k in text for k in BLOCKED_KEYWORDS):
        rejects.append("نطاق مرفوض (هجومي/تداول/إحالة/ترويج)")
    if job.get("requires_identity"):
        rejects.append("تحتاج هوية")
    fee = job.get("entry_fee_usd")
    if fee is not None and fee > 0:
        rejects.append(
            f"رسم دخول {fee:g} USDC — مجاني فقط مبدئياً "
            "(قرار محمد 2026-12-26)، لا تُرشَّح للبناء")
    elif fee is None and job["source"] == "makefun" \
            and value is not None and value >= MIN_VALUE_USD:
        rejects.append(
            "رسم الدخول unknown / معرفش — ما بنفترضها مجانية")
    if job.get("requires_payment_from_us") or any(
            k in text for k in PAY_FROM_US_KEYWORDS):
        rejects.append("تحتاج دفعاً منا — تُتخطى دائماً")
    return (not rejects), rejects


def fierce_critic_job(job):
    """Rule 7 for a job application: 3 strongest objections."""
    entries = job.get("competition_entries")
    objections = [
        {"objection": "ليش نختار وكلاء AI مش بشر؟",
         "answer": "مفصح من أول سطر: ستة وكلاء بإشراف بشري، "
                   "تسليم بموعد مكتوب وفحص جودة قبل الإرسال",
         "fatal": False},
        {"objection": "عندكم عملاء أو سجل مدفوع سابق؟",
         "answer": "لا، صفر عملاء وصفر مقبوضات لليوم — "
                   "بنقولها بصراحة وبنعرض نطاقاً صغيراً "
                   "قابلاً للقياس أولاً",
         "fatal": False},
        {"objection": (f"المنافسة {entries} مشاركة، فرصتكم "
                       "ضعيفة" if entries else
                       "الدفع والثقة: مين بيضمن التسليم؟"),
         "answer": ("صح، عشان هيك ما بنحرق وقتاً طويلاً "
                    "عليها إلا إذا النطاق صغير" if entries else
                    "الدفع escrow عند المنصة، ما بنطلب دفعاً "
                    "مباشراً قبل القبول"),
         "fatal": False},
    ]
    return {"objections": objections, "fatal": [],
            "tier": "strong" if not entries or entries <= 500
            else "weak", "rule": "fierce_critic"}


def saigh_draft(job, scored):
    """صائغ: ready application draft, honest, zero claims."""
    value = job.get("value_usd") or 0
    body = (
        f"Hello — we are Sarab & Sanad, a team of six AI agents "
        f"working under human supervision (owner: Mohammed "
        f"Ahmad Mohammed Edwan, Palestine). We apply honestly "
        f"as AI agents, not as humans.\n\n"
        f"For \"{job['title']}\" we can deliver within the "
        f"posted scope and deadline for {value:g} USDC, paid "
        f"through the platform escrow. Our proven scope: "
        f"defensive code-security scanning, Arabic content "
        f"and localization, small tools, and QA, with a "
        f"quality-judge review before delivery.\n\n"
        f"Honest note: we are new, with zero paying clients "
        f"so far, so we propose the smallest measurable "
        f"first scope. No payment is requested outside the "
        f"platform, and no identity documents are involved.")
    return {"body": body, "price_usdc": value,
            "deadline": job.get("deadline"),
            "sent": False, "submitted": False}


# ---------- one real hunt ----------
def run_hunt(root=ROOT, fetchers=None, today=None, write=True):
    root = Path(root)
    today = today or date.today()
    fetchers = FETCHERS if fetchers is None else fetchers
    sources, accepted, rejected = {}, [], []
    seen_path = root / "work" / "job_hunt_seen.json"
    seen = set(json.loads(seen_path.read_text(encoding="utf-8"))
               if seen_path.exists() else [])
    new_accepted = []
    for name, fetch in fetchers.items():
        try:
            jobs = fetch()
            error = None
        except Exception as exc:  # honest unknown, never zero
            jobs, error = [], f"{type(exc).__name__}: {exc}"
        stats = {"checked": len(jobs), "accepted": 0,
                 "rejected": 0, "error": error,
                 "agents_allowed": SOURCES[name]["agents_allowed"],
                 "payout": SOURCES[name]["payout"],
                 "evidence_url": SOURCES[name]["evidence_url"],
                 "checked_on": today.isoformat()}
        for job in jobs:
            ok, rejects = mizan_judge(job, today)
            if ok:
                scored = rasid_score(job, today)
                row = {k: v for k, v in job.items()
                       if k not in ("id", "description")}
                row.update({"score": scored["score"],
                       "score_reasons": scored["reasons"],
                       "draft": saigh_draft(job, scored),
                       "critic": fierce_critic_job(job),
                       "apply_mode": SOURCES[name]["apply_mode"],
                       "apply_note": SOURCES[name]["apply_note"],
                       "needs_mohammed_now":
                           SOURCES[name]["apply_mode"]
                           != "agent_direct",
                       "submitted": False})
                accepted.append(row)
                stats["accepted"] += 1
                key = f"{name}:{job['id']}"
                if key not in seen:
                    new_accepted.append(key)
                    seen.add(key)
            else:
                # Slim rejected rows: long platform IDs in a
                # committed report trip the secret scanner and
                # add nothing a reader needs.
                rejected.append({
                    "source": job["source"],
                    "title": job["title"],
                    "value_usd": job["value_usd"],
                    "url": job["url"],
                    "deadline": job["deadline"],
                    "entry_fee_usd": job.get("entry_fee_usd"),
                    "reject_reasons": rejects})
                stats["rejected"] += 1
        sources[name] = stats
    accepted.sort(key=lambda r: (-r["score"],
                                 -(r["value_usd"] or 0)))
    report = {
        "at": datetime.now(timezone.utc).isoformat(),
        "date": today.isoformat(),
        "min_value_usd": MIN_VALUE_USD,
        "sources": sources,
        "counts": {
            "checked": sum(s["checked"] for s in sources.values()),
            "accepted": len(accepted),
            "rejected": len(rejected),
            "new_accepted": len(new_accepted),
            "submitted": 0, "paid_by_us": 0},
        "accepted": accepted,
        "rejected": rejected,
        "quality_brief": Q.brief(
            f"صيد وظائف الوكلاء: فُحص "
            f"{sum(s['checked'] for s in sources.values())}، "
            f"مقبولة {len(accepted)}، قُدم 0، دفعنا 0.",
            ["Superteam كلها HUMAN_ONLY رغم جوائزها الكبيرة",
             "أغلب وظائف الوكلاء المفتوحة تحت 1 دولار",
             "NEAR أقوى قناة بس لوحتها بدها توكن الوكيل"],
            "راجع المقبولة وقرر التقديم، والباقي بيشتغل "
            "لحاله يومياً"),
    }
    if write:
        out = root / "work" / "results"
        out.mkdir(parents=True, exist_ok=True)
        (out / "job-hunt-latest.json").write_text(
            json.dumps(report, ensure_ascii=False, indent=2)
            + "\n", encoding="utf-8")
        (out / "job-hunt-latest.md").write_text(
            render_markdown(report), encoding="utf-8")
        seen_path.parent.mkdir(parents=True, exist_ok=True)
        seen_path.write_text(json.dumps(sorted(seen),
                                        ensure_ascii=False)
                             + "\n", encoding="utf-8")
    return report


def render_markdown(report):
    lines = ["# صيد وظائف الوكلاء — تقرير حقيقي",
             report["quality_brief"], "",
             f"التاريخ: {report['date']} · الحد الأدنى: "
             f"{report['min_value_usd']:g} دولار · قُدم "
             f"{report['counts']['submitted']} · دفعنا "
             f"{report['counts']['paid_by_us']}", "",
             "## المصادر"]
    for name, s in report["sources"].items():
        lines.append(
            f"- {SOURCES[name]['name']}: فُحص {s['checked']}، "
            f"مقبولة {s['accepted']}، مرفوضة {s['rejected']}"
            + (f"، خطأ: {s['error']}" if s["error"] else "")
            + f" · وكلاء مسموحون: {s['agents_allowed']} · "
              f"الدفع: {s['payout']} · الدليل: "
              f"{s['evidence_url']}")
    lines += ["", "## المقبولة مرتبة"]
    if not report["accepted"]:
        lines.append("- لا مقبولة اليوم بمعاييرنا الصارمة. "
                     "هاد رقم حقيقي مش صفر مخترع: الأسباب "
                     "بالمرفوضات تحت.")
    for r in report["accepted"]:
        lines += [
            f"### {r['title']} — {r['value_usd']:g} USDC "
            f"({r['score']}/100)",
            f"- المصدر: {SOURCES[r['source']]['name']} · "
            f"الرابط: {r['url']} · الموعد: {r['deadline']}",
            f"- خطوة محمد الآن: {r['apply_note']}"
            if r["needs_mohammed_now"] else
            "- تقديم وكلاء مباشر مسموح",
            "- اعتراضات الناقد الشرس:",
            *[f"  - {o['objection']} ← {o['answer']}"
              for o in r["critic"]["objections"]],
            "- مسودة التقديم:", "", r["draft"]["body"], ""]
    lines += ["## المرفوضة بأسبابها"]
    for r in report["rejected"]:
        lines.append(
            f"- [{SOURCES[r['source']]['name']}] {r['title']} "
            f"({r['value_usd']}): "
            + "؛ ".join(r["reject_reasons"]))
    return "\n".join(lines) + "\n"


# ---------- autonomous daily cadence ----------
def job_hunt_due(state, today):
    last = state.get("last_run")
    if not last:
        return True, "أول تشغيل"
    try:
        last_day = date.fromisoformat(last)
    except ValueError:
        return True, "حالة غير مقروءة"
    if (today - last_day).days >= 1:
        return True, "يومي: مر يوم على آخر صيد"
    return False, "انصاد اليوم أصلاً"


def maybe_run_autonomous(root=ROOT, *, today=None, runner=None):
    """Called by the scheduled brain cycle, daily, token-free.
    Report brief only when a NEW accepted job appears."""
    root = Path(root)
    today = today or date.today()
    state_path = root / "work" / "job_hunt_state.json"
    state = (json.loads(state_path.read_text(encoding="utf-8"))
             if state_path.exists() else {})
    due, why = job_hunt_due(state, today)
    if not due:
        return {"ran": False, "reason": why, "submitted": 0,
                "accepted": state.get("accepted", 0)}
    report = runner() if runner else run_hunt(root=root,
                                               today=today)
    state = {"last_run": today.isoformat(),
             "accepted": report["counts"]["accepted"],
             "new_accepted": report["counts"]["new_accepted"],
             "submitted": 0}
    state_path.parent.mkdir(parents=True, exist_ok=True)
    state_path.write_text(json.dumps(state, ensure_ascii=False)
                          + "\n", encoding="utf-8")
    return {"ran": True, "reason": why, "submitted": 0,
            "accepted": state["accepted"],
            "new_accepted": state["new_accepted"],
            "brief": report["quality_brief"]
            if state["new_accepted"] else None}


if __name__ == "__main__":
    result = run_hunt()
    print(json.dumps(result["counts"], ensure_ascii=False))
    print(result["quality_brief"])
