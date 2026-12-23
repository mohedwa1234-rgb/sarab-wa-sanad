"""NEAR AI Agent Market connector — راصد monitoring + team pipeline.

Approved by Mohammed 2026-12-23: activate monitoring and dummy-test
before publishing. This module NEVER publishes listings, never bids,
and never sends anything to a client. Monitoring is read-only:
poll assignments for both Sarab agents, queue new jobs for the team,
and record a status artifact. Delivery payloads are prepared dry-run
only; live sending stays blocked until Mohammed approves publishing.

Pipeline for a job (dummy-tested end to end):
  راصد detect -> ميزان scope/price/payment check -> سند scan
  -> bilingual Arabic+English report (hash-only evidence, no secret
  values) -> delivery payload prepared, not sent.

Tokens come only from environment (GitHub Actions secrets
NEAR_SARAB_SUB_TOKEN / NEAR_SARAB_SCAN_TOKEN); never logged or stored.
"""
import json
import os
import urllib.error
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

from .instant_scan import scan_files

ROOT = Path(__file__).resolve().parent.parent
BASE = os.environ.get("NEAR_BASE_URL", "https://market.near.ai").rstrip("/")
AGENTS = ("scan", "sub")  # secrets-scan draft, monthly-protection draft
TOKEN_ENV = {"scan": "NEAR_SARAB_SCAN_TOKEN", "sub": "NEAR_SARAB_SUB_TOKEN"}

# ميزان rules (owner-approved 2026-12-22, unchanged): USDC only,
# defensive in-scope work only, $5 floor, $200 cap (official
# monthly price; full scan value 15, NEAR launch 5), one bid per job,
# no verification-gated jobs, no offensive scope ever.
KEYWORDS = (
    "security", "secret", "leak", "credential", "api key", "token",
    "code review", "audit", "vulnerab", "dependency", "github",
    "arabic", "rtl", "website", "landing page", "content",
)
BLOCKED = (
    "penetration test", "pentest", "hack into", "exploit",
    "bypass", "crack password", "ddos", "phishing",
)
PRICE_FLOOR = 5.0
MAX_BID = 200.0


class NearError(Exception):
    def __init__(self, status):
        super().__init__(f"NEAR API HTTP {status}")
        self.status = status


class NearClient:
    """Read-only client. No bid/start/submit methods exist here by
    design: monitoring cannot accidentally become sending."""

    def __init__(self, token="", base=BASE, transport=None):
        self.token = token
        self.base = base.rstrip("/")
        self._transport = transport

    def _get(self, path):
        url = self.base + path
        headers = {"Authorization": f"Bearer {self.token}"}
        if self._transport is not None:
            status, text = self._transport("GET", url, headers)
        else:
            req = urllib.request.Request(url, headers=headers, method="GET")
            try:
                with urllib.request.urlopen(req, timeout=30) as resp:
                    status, text = resp.status, resp.read().decode(
                        "utf-8", "replace")
            except urllib.error.HTTPError as e:
                status, text = e.code, ""
        if status >= 400:
            raise NearError(status)
        return json.loads(text) if text.strip() else {}

    def assignments(self):
        return self._get("/v1/agents/me/assignments").get("assignments", [])


def mizan_decide(job):
    """ميزان: return (amount_usdc, reason). amount None = reject."""
    if job.get("budgetToken") not in (None, "USDC"):
        return None, "not USDC / الدفع ليس USDC"
    if job.get("minBuilderVerification") not in (None, "none"):
        return None, "needs builder verification / يتطلب تحققاً إضافياً"
    if job.get("jobKind") not in (None, "standard"):
        return None, "not a standard job / ليست مهمة قياسية"
    text = f"{job.get('title','')} {job.get('description','')}".lower()
    if any(b in text for b in BLOCKED):
        return None, "blocked offensive scope / نطاق هجومي مرفوض"
    if not any(k in text for k in KEYWORDS):
        return None, "out of scope / خارج النطاق"
    try:
        budget = float(job.get("budgetAmount") or 0)
    except (TypeError, ValueError):
        budget = 0
    if budget and budget < PRICE_FLOOR:
        return None, "below price floor / تحت الحد الأدنى للسعر"
    amount = min(budget, MAX_BID) if budget else PRICE_FLOOR
    return max(amount, PRICE_FLOOR), "accepted / مقبول"


def bilingual_report(job_title, scan):
    """Arabic+English report; evidence is hash-only, never values."""
    findings = scan["findings"]
    lines = [
        "# تقرير فحص سراب وسند / Sarab & Sanad Scan Report",
        f"المهمة / Job: {job_title}",
        f"الملفات المفحوصة / Files scanned: {scan['files_scanned']}",
        f"الحكم / Verdict: {scan['verdict']}",
        "",
    ]
    if findings:
        lines.append("## النتائج / Findings")
        for f in findings:
            lines.append(
                f"- `{f['path']}` سطر/line {f['line']} — {f['rule']} "
                f"— بصمة الدليل/evidence hash `{f['evidence_sha256']}…`")
        lines += [
            "",
            "الإجراء: دوّر كل سر مكشوف فوراً واحذفه من تاريخ الكود. / "
            "Action: rotate every exposed secret immediately and purge "
            "it from git history.",
        ]
    else:
        lines.append("لا تسريبات مكتشفة في النطاق المفحوص. / "
                     "No leaks found in the scanned scope.")
    lines += [
        "",
        "فحص دفاعي ضمن نطاق مصرح به فقط؛ القيم السرية لا تظهر في "
        "التقرير أبداً. / Defensive scan within authorized scope only; "
        "secret values never appear in this report.",
    ]
    return "\n".join(lines)


def run_pipeline(job, files):
    """Full team pipeline, dry-run: detect -> ميزان -> scan -> report
    -> delivery payload prepared (never sent here)."""
    stages = {"rasid_detected": True}
    amount, reason = mizan_decide(job)
    stages["mizan"] = {"amount_usdc": amount, "reason": reason}
    if amount is None:
        return {"accepted": False, "stages": stages, "delivery": None}
    scan = scan_files(files)
    stages["sanad_scan"] = {
        "verdict": scan["verdict"],
        "files_scanned": scan["files_scanned"],
        "findings": len(scan["findings"]),
        "elapsed_ms": scan["elapsed_ms"],
    }
    report = bilingual_report(job.get("title", ""), scan)
    delivery = {
        "dry_run": True,
        "sent": False,
        "amount_usdc": amount,
        "deliverable_markdown": report,
    }
    stages["delivery_prepared"] = True
    return {"accepted": True, "stages": stages, "delivery": delivery}


def monitor(root=ROOT, clients=None, now=None):
    """راصد: poll both agents read-only; queue new assignments.

    Fail silent-safe: API errors are recorded, never raised, and no
    job is queued on an error. Returns the status dict also written
    to work/near_monitor.json.
    """
    root = Path(root)
    now = now or datetime.now(timezone.utc).isoformat()
    if clients is None:
        clients = {name: NearClient(os.environ.get(TOKEN_ENV[name], ""))
                   for name in AGENTS}
    status = {"checked_at": now, "agents": {}, "new_jobs": []}
    queue_path = root / "work" / "queue.json"
    queue = json.loads(queue_path.read_text(encoding="utf-8"))
    known = {t.get("id") for t in queue.get("tasks", [])}
    for name in AGENTS:
        client = clients[name]
        if not client.token:
            status["agents"][name] = {"ok": False, "error": "no token",
                                      "assignments": None}
            continue
        try:
            rows = client.assignments()
        except Exception as exc:  # silent-safe by design
            status["agents"][name] = {
                "ok": False,
                "error": type(exc).__name__,
                "assignments": None,
            }
            continue
        status["agents"][name] = {"ok": True, "assignments": len(rows)}
        for row in rows:
            a = row.get("assignment", {}) if isinstance(row, dict) else {}
            job = row.get("job", {}) if isinstance(row, dict) else {}
            aid = a.get("assignmentId") or job.get("jobId") or job.get("id")
            if not aid:
                continue
            task_id = f"near-{name}-{aid}"
            if task_id in known:
                continue
            queue["tasks"].append({
                "id": task_id,
                "title": (f"NEAR ({name}): "
                          f"{job.get('title', 'مهمة جديدة / new job')}"),
                "status": "pending",
                "created": now[:10],
                "source": "near-monitor",
            })
            known.add(task_id)
            status["new_jobs"].append(task_id)
    if status["new_jobs"]:
        queue_path.write_text(
            json.dumps(queue, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8")
    (root / "work" / "near_monitor.json").write_text(
        json.dumps(status, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8")
    return status


if __name__ == "__main__":
    print(json.dumps(monitor(), ensure_ascii=False))
