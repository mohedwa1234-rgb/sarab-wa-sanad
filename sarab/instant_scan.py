"""Instant (event-driven) scan layer for Sarab & Sanad.

Mohammed's order (2026-12-23): build the instant-check layer. Real-time
means event-driven, not polling every minute: a push or pull request
fires, only the changed files are scanned, verdict in seconds, merge
blocked when the client enables branch protection with this as a
required check. Findings never carry secret values -- path, line, rule
and a hash only (OWASP safe logging). Defensive only, on code the
owner authorised; written permission + scope remain the gate.
"""
import hashlib
import hmac
import json
import re
import subprocess
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

RULES = (
    ('private_key', re.compile(r'-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----')),
    ('aws_access_key', re.compile(r'\bAKIA[0-9A-Z]{16}\b')),
    ('github_token', re.compile(r'\bgh[pousr]_[A-Za-z0-9]{30,}\b')),
    ('generic_secret_assignment', re.compile(
        r'(?i)\b(?:api[_-]?key|secret|password|token)\b\s*[:=]\s*'
        r'["\'][^"\']{12,}["\']')),
    ('bearer_token', re.compile(r'(?i)\bBearer\s+[A-Za-z0-9._\-]{20,}')),
)
DANGEROUS_NAMES = {'.env', 'id_rsa', 'id_ed25519', 'credentials.json'}
PLACEHOLDERS = ('example', 'placeholder', 'your_', 'xxxx', 'changeme',
                'dummy', 'canary', 'test-only', 'fake')


def _is_placeholder(line):
    low = line.lower()
    return any(p in low for p in PLACEHOLDERS)


def scan_files(files):
    """files: iterable of (path, text). Returns verdict + redacted findings."""
    started = time.perf_counter()
    findings, scanned = [], 0
    for path, text in files:
        scanned += 1
        name = Path(path).name
        if name in DANGEROUS_NAMES or name.startswith('.env.'):
            findings.append({'path': path, 'line': 0,
                             'rule': 'dangerous_file_committed',
                             'evidence_sha256': hashlib.sha256(
                                 path.encode()).hexdigest()[:16]})
            continue
        for number, line in enumerate(text.splitlines(), 1):
            if _is_placeholder(line):
                continue
            for rule, pattern in RULES:
                if pattern.search(line):
                    findings.append({
                        'path': path, 'line': number, 'rule': rule,
                        'evidence_sha256': hashlib.sha256(
                            line.strip().encode()).hexdigest()[:16]})
                    break
    verdict = 'FAIL' if findings else 'PASS'
    return {'verdict': verdict, 'should_block': verdict == 'FAIL',
            'files_scanned': scanned, 'findings': findings,
            'elapsed_ms': round((time.perf_counter() - started) * 1000, 2)}


def verify_webhook_signature(secret, body, signature):
    """GitHub HMAC-SHA256: signature header is 'sha256=<hex>'."""
    if not secret or not signature or not signature.startswith('sha256='):
        return False
    expected = hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()
    return hmac.compare_digest(expected, signature[len('sha256='):])


def changed_files(root=ROOT, base='HEAD~1', head='HEAD'):
    """(path, text) for files changed between two refs; deletions skipped."""
    root = Path(root)
    names = subprocess.run(
        ['git', '-C', str(root), 'diff', '--name-only', '--diff-filter=d',
         f'{base}...{head}'], capture_output=True, text=True,
        timeout=30).stdout.splitlines()
    out = []
    for name in names:
        show = subprocess.run(['git', '-C', str(root), 'show',
                               f'{head}:{name}'], capture_output=True,
                              timeout=30)
        if show.returncode == 0:
            out.append((name, show.stdout.decode('utf-8', 'replace')))
    return out


def parse_event(payload):
    """Normalise a GitHub push / pull_request webhook payload."""
    if not isinstance(payload, dict):
        return {'event': 'unknown'}
    repo = (payload.get('repository') or {}).get('full_name')
    if 'pull_request' in payload:
        pr = payload['pull_request']
        return {'event': 'pull_request', 'repository': repo,
                'number': pr.get('number'),
                'head_sha': (pr.get('head') or {}).get('sha'),
                'base_sha': (pr.get('base') or {}).get('sha')}
    if 'commits' in payload:
        return {'event': 'push', 'repository': repo,
                'head_sha': payload.get('after'),
                'base_sha': payload.get('before')}
    return {'event': 'unknown', 'repository': repo}


def comment_bilingual(result):
    """Arabic + English verdict (Mohammed's order: not Arabic only)."""
    if result['verdict'] == 'PASS':
        return (f"✅ سراب وسند: فحص لحظي نظيف، "
                f"{result['files_scanned']} ملفاً متغيراً، "
                f"{result['elapsed_ms']}ms.\n"
                f"✅ Sarab & Sanad: instant scan clean, "
                f"{result['files_scanned']} changed file(s), "
                f"{result['elapsed_ms']}ms.")
    lines = [f"⛔ سراب وسند: الفحص اللحظي أوقف الدمج، "
             f"{len(result['findings'])} نتيجة:",
             f"⛔ Sarab & Sanad: instant scan blocked the merge, "
             f"{len(result['findings'])} finding(s):"]
    for f in result['findings']:
        lines.append(f"- `{f['path']}` سطر/line {f['line']}: {f['rule']} "
                     f"(دليل/evidence {f['evidence_sha256']})")
    lines.append('دوّروا أي سر مكشوف فوراً، ولا تكتفوا بحذفه من الكود.')
    lines.append('Rotate any exposed secret immediately; deleting it '
                 'from the code is not enough.')
    return '\n'.join(lines)


comment_ar = comment_bilingual


if __name__ == '__main__':
    import sys
    base = sys.argv[1] if len(sys.argv) > 1 else 'HEAD~1'
    head = sys.argv[2] if len(sys.argv) > 2 else 'HEAD'
    result = scan_files(changed_files(ROOT, base, head))
    print(json.dumps(result, ensure_ascii=False, indent=2))
    print(comment_bilingual(result))
    raise SystemExit(1 if result['should_block'] else 0)
