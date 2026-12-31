"""Instant (event-driven) scan layer for Sarab & Sanad.

Mohammed's order (2026-12-23): build the instant-check layer. Real-time
means event-driven, not polling every minute: a push or pull request
fires, only the changed files are scanned, verdict in seconds, merge
blocked when the client enables branch protection with this as a
required check. Findings never carry secret values -- path, line, rule
and a hash only (OWASP safe logging). Defensive only, on code the
owner authorised; written permission + scope remain the gate.

Hardened 2026-12-23 after a quality test on the AI Code Security Gate
repo: 16/16 findings were false positives in tests/examples/docs and
only 2/10 evasion shapes were caught. Fixes: path allowlist for
tests/examples/docs (generic + entropy rules only -- provider-shaped
keys still fire unless the value itself is an obvious dummy),
placeholder checks scoped to the matched value (a stray "example"
elsewhere on the line no longer blinds the scan), provider rules for
OpenAI/Google/Slack/Stripe/JWT/URL credentials, high-entropy strings,
unquoted .env-style assignments, split/concatenated secrets, multiline
assignments, and wider dangerous-file names.
"""
import hashlib
import hmac
import json
import math
import re
import subprocess
import time
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

# Each pattern captures the secret value in group 1 so placeholder /
# dummy checks apply to the value only, never to the whole line.
RULES = (
    ('private_key', re.compile(
        r'(-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----)')),
    ('aws_access_key', re.compile(r'\b(AKIA[0-9A-Z]{16})\b')),
    ('github_token', re.compile(r'\b(gh[pousr]_[A-Za-z0-9]{30,})\b')),
    ('openai_key', re.compile(
        r'\b(sk-(?:proj-)?[A-Za-z0-9_\-]{20,})\b')),
    ('google_api_key', re.compile(r'\b(AIza[0-9A-Za-z_\-]{35})\b')),
    ('slack_token', re.compile(r'\b(xox[baprs]-[A-Za-z0-9\-]{10,})\b')),
    ('stripe_key', re.compile(
        r'\b((?:sk|rk)_(?:live|test)_[A-Za-z0-9]{16,})\b')),
    ('jwt', re.compile(
        r'\b(eyJ[A-Za-z0-9_\-]{10,}\.eyJ[A-Za-z0-9_\-]{10,}'
        r'\.[A-Za-z0-9_\-]{10,})\b')),
    ('url_credentials', re.compile(
        r'\b[a-zA-Z][a-zA-Z0-9+.\-]*://[^/\s:@]+:([^/\s:@]{4,})@')),
    ('bearer_token', re.compile(r'(?i)\bBearer\s+([A-Za-z0-9._\-]{20,})')),
    ('sendgrid_key', re.compile(
        r'\b(SG\.[A-Za-z0-9_\-]{16,}\.[A-Za-z0-9_\-]{16,})\b')),
    ('telegram_bot_token', re.compile(
        r'\b(\d{8,12}:AA[A-Za-z0-9_\-]{30,})\b')),
    ('discord_webhook', re.compile(
        r'https://discord(?:app)?\.com/api/webhooks/\d{15,}/'
        r'([A-Za-z0-9_\-]{20,})')),
    ('auth_header_token', re.compile(
        r'(?i)Authorization["\']?\s*[:=]\s*["\'](?:Token|Basic)\s+'
        r'([A-Za-z0-9+/=._\-]{16,})')),
    ('url_query_secret', re.compile(
        r'(?i)[?&](?:api[_-]?key|access[_-]?token|secret|password)='
        r'([A-Za-z0-9._\-]{12,})')),
)
_SECRET_NAME = (r'(?:api[_-]?key|secret|password|passwd|token|auth|'
                r'credential|private[_-]?key|access[_-]?key)')
_QUOTED = r'(?:"[^"\n]+"|\'[^\'\n]+\')'
# name = "value"  |  name = "part" + "part"  (split secret)
GENERIC_QUOTED = re.compile(
    r'(?i)\b' + _SECRET_NAME + r'\b\s*[:=]\s*(' + _QUOTED +
    r'(?:\s*\+\s*' + _QUOTED + r')*)(?!\s*\+(?!\s*["\']))')
# .env style, unquoted: API_KEY=value123456
GENERIC_ENV = re.compile(
    r'^\s*[A-Z][A-Z0-9_]*(?:KEY|SECRET|TOKEN|PASSWORD|PASSWD|AUTH|'
    r'CREDENTIAL)[A-Z0-9_]*\s*=\s*([^\s#"\'()]{8,})\s*$')
# yaml / config style, unquoted: password: value123456
GENERIC_UNQUOTED = re.compile(
    r'(?i)^\s*' + _SECRET_NAME + r'\s*:\s*([A-Za-z0-9._\-+/=]{10,})\s*$')
# multiline: name =\n    "value"   or   name = (\n "part" "part")
GENERIC_MULTILINE = re.compile(
    r'(?is)\b' + _SECRET_NAME + r'\b\s*=\s*\(?\s*(' + _QUOTED +
    r'(?:\s*\+?\s*' + _QUOTED + r')*)(?!\s*\+(?!\s*["\']))')
QUOTED_STRING = re.compile(r'["\']([A-Za-z0-9+/=_\-]{24,})["\']')
# name = value (INI / shell / comment), lowercase included; env lookups
# are excluded by the value shape + placeholder check on the value.
GENERIC_UNQUOTED_ASSIGN = re.compile(
    r'(?i)\b' + _SECRET_NAME + r'\b\s*[:=]\s*([A-Za-z0-9._\-+/=]{12,})')
XML_SECRET = re.compile(
    r'(?i)<(?:' + _SECRET_NAME + r')>\s*([A-Za-z0-9._\-+/=]{12,})\s*</')
# Encoded / assembled secrets assigned to a secret-named variable:
# bytes.fromhex("..."), "".join(map(chr,[...])), "-".join([...parts]),
# f"...{x}...", codecs.decode("...", "rot_13"), b64decode("...").
ENCODED_ASSIGN = re.compile(
    r'(?i)\b' + _SECRET_NAME + r'\b\s*[:=].{0,80}?'
    r'(?:fromhex\(\s*["\'][0-9a-fA-F]{24,}["\']'
    r'|join\(\s*map\(\s*chr\s*,\s*\[[0-9,\s]{20,}\]'
    r'|join\(\s*\[(?:\s*["\'][^"\']{3,}["\']\s*,?){3,}\]'
    r'|f["\'][^"\']{8,}\{[^}]+\}[^"\']{8,}["\']'
    r'|(?:b64decode|codecs\.decode|a2b_base64)\(\s*["\']'
    r'[A-Za-z0-9+/=_\-]{16,}["\'])')

DANGEROUS_NAMES = {'.env', '.envrc', 'id_rsa', 'id_ed25519', 'id_ecdsa',
                   'id_dsa', 'credentials.json', '.npmrc', '.pypirc',
                   '.netrc', 'auth.json', 'wallet.dat'}
DANGEROUS_SUFFIXES = ('.pem', '.key', '.db', '.sqlite', '.sqlite3',
                      '.p12', '.pfx', '.jks', '.keystore', '.env')
SAFE_ENV_SUFFIXES = ('.example', '.sample', '.template', '.dist')
ALLOWLIST_SEGMENTS = {'tests', 'test', 'examples', 'example', 'docs',
                      'doc', 'fixtures', '__tests__'}
# Exact public on-chain identifiers (Solana USDC/USDT mint addresses).
# Public by design, not secrets; exempt ONLY from high_entropy_string.
PUBLIC_IDENTIFIERS = frozenset({
    'EPjFWdd5AufqSSqeM2qN1xzybapC8G4wEGGkZwyTDt1v',  # USDC mint
    'Es9vMFrzaCERmJfrF4H2FYD4KCoNkY11McCe8BenwNYB',  # USDT mint
})
PLACEHOLDERS = ('example', 'placeholder', 'your_', 'your-', 'xxxx',
                'changeme', 'dummy', 'canary', 'test-only', 'fake',
                'sample', 'redacted', 'masked', 'insert_', '<', '>',
                '${', '{{', 'os.environ', 'getenv', 'process.env')


def _is_allowlisted(path):
    parts = [p.lower() for p in Path(path).parts]
    name = parts[-1] if parts else ''
    if any(p in ALLOWLIST_SEGMENTS for p in parts[:-1]):
        return True
    if name.startswith('test_') or '_test.' in name or \
            name == 'conftest.py' or name.endswith('.md'):
        return True
    return False


def _is_dangerous_name(path):
    parts = [p.lower() for p in Path(path).parts]
    low = parts[-1] if parts else ''
    if low.startswith('.env') and low.endswith(SAFE_ENV_SUFFIXES):
        return False
    if parts[-2:] == ['.aws', 'credentials']:
        return True
    stem = low.split('.')[0]
    return (low in DANGEROUS_NAMES or low.startswith('.env.') or
            low.startswith(('id_rsa', 'id_ed25519', 'id_ecdsa',
                            'id_dsa')) or
            low.endswith(DANGEROUS_SUFFIXES) or
            '.pem.' in low or '.key.' in low or
            stem in ('credentials', 'secrets') and
            low.rsplit('.', 1)[-1] in ('json', 'yml', 'yaml', 'toml',
                                       'ini') or
            low.startswith('service-account') and
            low.endswith('.json'))


def _shannon(value):
    if not value:
        return 0.0
    counts = Counter(value)
    n = len(value)
    return -sum((c / n) * math.log2(c / n) for c in counts.values())


def _is_dummy(value):
    """Obvious non-secret: placeholder text, repeats, sequences."""
    v = value.strip().strip('"\'')
    low = v.lower()
    if any(p in low for p in PLACEHOLDERS):
        return True
    if len(set(v)) <= 2:
        return True
    most = Counter(v).most_common(1)[0][1]
    if most / len(v) > 0.6:
        return True
    # Sequential runs (abcd..., 1234...) covering most of the value.
    seq = sum(1 for a, b in zip(v, v[1:]) if ord(b) - ord(a) == 1)
    if len(v) > 4 and seq / (len(v) - 1) > 0.6:
        return True
    run = best = 1
    for a, b in zip(v, v[1:]):
        run = run + 1 if ord(b) - ord(a) == 1 else 1
        best = max(best, run)
    if best >= 8:  # e.g. ...12345678... dummy tails
        return True
    return False


def _clean_value(raw):
    """Strip quotes / concatenation from a generic-assignment value."""
    parts = re.findall(r'"([^"\n]*)"|\'([^\'\n]*)\'', raw)
    if parts:
        return ''.join(a or b for a, b in parts)
    return raw.strip()


def _finding(path, line, rule, evidence):
    return {'path': path, 'line': line, 'rule': rule,
            'evidence_sha256': hashlib.sha256(
                evidence.strip().encode()).hexdigest()[:16]}


def _scan_line(path, number, line, allowlisted, findings, seen):
    def add(rule, value):
        key = (number, rule)
        if key not in seen and not _is_dummy(value):
            seen.add(key)
            findings.append(_finding(path, number, rule, line))

    for rule, pattern in RULES:
        for m in pattern.finditer(line):
            add(rule, m.group(1))
    if allowlisted or any(n == number for n, _ in seen):
        return
    if ENCODED_ASSIGN.search(line):
        add('encoded_secret_assignment', line)
        return
    for pattern in (GENERIC_QUOTED, GENERIC_ENV, GENERIC_UNQUOTED,
                    GENERIC_UNQUOTED_ASSIGN, XML_SECRET):
        m = pattern.search(line)
        if m:
            value = _clean_value(m.group(1))
            if len(value) >= 8:
                add('generic_secret_assignment', value)
            break
    for m in QUOTED_STRING.finditer(line):
        value = m.group(1)
        classes = sum(bool(re.search(c, value)) for c in
                      (r'[a-z]', r'[A-Z]', r'[0-9]', r'[+/=_\-]'))
        if (value not in PUBLIC_IDENTIFIERS
                and classes >= 3 and _shannon(value) >= 4.2
                and not re.fullmatch(r'[0-9a-fA-F]+', value)
                and not re.fullmatch(
                    r'[0-9a-fA-F]{8}-[0-9a-fA-F-]{27,}', value)):
            if not any(n == number for n, _ in seen):
                add('high_entropy_string', value)
            break


def scan_files(files):
    """files: iterable of (path, text). Returns verdict + redacted findings."""
    started = time.perf_counter()
    findings, scanned = [], 0
    for path, text in files:
        scanned += 1
        if _is_dangerous_name(path):
            findings.append(_finding(path, 0, 'dangerous_file_committed',
                                     path))
            continue
        allowlisted = _is_allowlisted(path)
        seen = set()
        lines = text.splitlines()
        for number, line in enumerate(lines, 1):
            if 'sarab-scan: allow' in line:
                continue
            _scan_line(path, number, line, allowlisted, findings, seen)
        if not allowlisted:
            for m in GENERIC_MULTILINE.finditer(text):
                if '\n' not in m.group(0):
                    continue
                value = _clean_value(m.group(1))
                number = text.count('\n', 0, m.start()) + 1
                key = (number, 'generic_secret_assignment')
                if (len(value) >= 8 and key not in seen
                        and not _is_dummy(value)):
                    seen.add(key)
                    findings.append(_finding(
                        path, number, 'generic_secret_assignment',
                        lines[number - 1] if number <= len(lines) else ''))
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
