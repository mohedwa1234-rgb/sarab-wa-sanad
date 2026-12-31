"""Automatic repair of sabotage/corruption in Sarab & Sanad's own system.

Mohammed's order (2026-12-23): «إصلاح تلقائي لاي تخريب» to world-class
standards, wake token-free, work only after waking on a real change.

Doctrine (alignment measured honestly, never claimed certification):
- NIST CSF: Detect (integrity verify) -> Respond (quarantine evidence,
  isolate damage) -> Recover (restore known-good, re-verify).
- OWASP: least privilege, strict input/hash validation, safe logs with
  hashes only, no secrets in evidence.
- ISO/IEC 27001 control themes: asset integrity, logging/monitoring,
  incident handling, continuity, continual improvement.
- MITRE ATT&CK defensive mapping only: tampering is classified, never
  executed.

Repair never destroys evidence: damaged bytes are quarantined first
(content-addressed), restoration accepts only bytes whose SHA-256 equals
the manifest entry, writes are atomic, and the result is re-verified.
Anything that cannot be proven known-good stays quarantined and is
reported -- it is never silently overwritten or trusted.
"""
import hashlib
import json
import os
import subprocess
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
MANIFEST = ROOT / 'work' / 'integrity_manifest.json'
QUARANTINE = ROOT / 'work' / 'quarantine'

# The mind and its guardrails: if any of these is tampered with, the
# team must notice before it thinks, sends, or spends anything.
CRITICAL_FILES = (
    'sarab/defense.py',
    'sarab/defense_school.py',
    'sarab/defense_practical.py',
    'sarab/defense_holdout.py',
    'sarab/instant_scan.py',
    'sarab/live_defense.py',
    'sarab/firewall.py',
    'sarab/deception_defense.py',
    'sarab/defense_pipeline.py',
    'sarab/near_connector.py',
    'sarab/github_radar.py',
    'sarab/referral.py',
    'sarab/access_keys.py',
    '.github/workflows/github-radar.yml',
    'sarab/self_heal.py',
    'sarab/team.py',
    'sarab/brain.py',
    'sarab/prospecting.py',
    'sarab/job_hunt.py',
    'sarab/quality.py',
    'sarab/expertise.py',
    'sarab/engineer.py',
    'sarab/knowledge.py',
    'sarab/workqueue.py',
    'sarab/mind.py',
    'docs/DEFENSE.md',
    # work/queue.json and work/defense_ledger.jsonl change legitimately
    # as the team works, so they are guarded structurally (queue schema,
    # ledger hash chain) in verify(), not by a static hash.
    '.github/workflows/work.yml',
    '.github/workflows/wake.yml',
    '.github/workflows/check.yml',
    '.github/workflows/brain.yml',
    '.github/workflows/near-monitor.yml',
)

STANDARDS = {
    'nist_csf': 'DE.CM integrity monitoring; RS.MA/RS.AN incident '
                'handling; RC.RP recovery execution and verification',
    'owasp': 'hash-validated restoration, least privilege, '
             'secret-free evidence logs',
    'iso_27001_themes': 'asset integrity, logging and monitoring, '
                        'incident management, continuity, improvement',
    'mitre_attack_defensive': 'tampering classified and contained; '
                              'no offensive action',
}


def sha256_bytes(data):
    return hashlib.sha256(data).hexdigest()


def build_manifest(root=ROOT, files=CRITICAL_FILES):
    root = Path(root)
    entries = {}
    for rel in files:
        path = root / rel
        entries[rel] = sha256_bytes(path.read_bytes()) if path.exists() else None
    return {'version': 1, 'algorithm': 'sha256', 'files': entries,
            'standards': STANDARDS}


def _ledger_ok(root):
    from .defense_school import Ledger
    try:
        return Ledger(Path(root) / 'work' / 'defense_ledger.jsonl').verify()
    except Exception as exc:  # corrupt JSON / missing fields = tamper signal
        return {'ok': False, 'entries': 0, 'error': type(exc).__name__}


def _queue_ok(root):
    try:
        data = json.loads((Path(root) / 'work' / 'queue.json')
                          .read_text(encoding='utf-8'))
        return isinstance(data, dict) and isinstance(data.get('tasks'), list)
    except Exception:
        return False


def verify(root=ROOT, manifest=None):
    """Detect: compare every critical file to the manifest + chain checks."""
    root = Path(root)
    if manifest is None:
        manifest = json.loads(MANIFEST.read_text(encoding='utf-8'))
    damaged = []
    for rel, expected in sorted(manifest['files'].items()):
        path = root / rel
        if expected is None:
            continue
        if not path.exists():
            damaged.append({'path': rel, 'kind': 'missing',
                            'expected': expected, 'actual': None})
        else:
            actual = sha256_bytes(path.read_bytes())
            if actual != expected:
                damaged.append({'path': rel, 'kind': 'modified',
                                'expected': expected, 'actual': actual})
    ledger = _ledger_ok(root)
    queue_ok = _queue_ok(root)
    return {'ok': not damaged and ledger['ok'] and queue_ok,
            'checked': len(manifest['files']), 'damaged': damaged,
            'ledger': ledger, 'queue_ok': queue_ok}


def git_reader(root=ROOT):
    """Trusted source: newest git object whose hash matches the manifest.

    Searches history for the exact known-good bytes; returns None when
    no commit carries them (repair then refuses rather than guessing).
    """
    root = Path(root)

    def read(rel, expected):
        commits = subprocess.run(
            ['git', '-C', str(root), 'log', '--all', '--format=%H', '--', rel],
            capture_output=True, text=True, timeout=30).stdout.split()
        for commit in commits:
            out = subprocess.run(
                ['git', '-C', str(root), 'show', f'{commit}:{rel}'],
                capture_output=True, timeout=30)
            if out.returncode == 0 and sha256_bytes(out.stdout) == expected:
                return out.stdout
        return None

    return read


def _quarantine(root, rel, data):
    digest = sha256_bytes(data)
    dest = Path(root) / 'work' / 'quarantine' / digest / rel
    dest.parent.mkdir(parents=True, exist_ok=True)
    if not dest.exists():
        dest.write_bytes(data)
    return str(dest.relative_to(Path(root)))


def _atomic_write(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=str(path.parent), prefix='.heal-')
    try:
        with os.fdopen(fd, 'wb') as fh:
            fh.write(data)
        os.replace(tmp, path)
    except BaseException:
        if os.path.exists(tmp):
            os.unlink(tmp)
        raise


def repair(root=ROOT, manifest=None, reader=None):
    """Respond + Recover: quarantine damage, restore proven bytes, re-verify.

    Returns a report; 'repaired' only lists files restored to the exact
    manifest hash. Unprovable files stay damaged and are named in
    'unrepaired' for escalation -- never silently trusted.
    """
    root = Path(root)
    if manifest is None:
        manifest = json.loads(MANIFEST.read_text(encoding='utf-8'))
    if reader is None:
        reader = git_reader(root)
    before = verify(root, manifest)
    repaired, unrepaired, quarantined = [], [], []
    for item in before['damaged']:
        rel, expected = item['path'], item['expected']
        path = root / rel
        if path.exists():
            quarantined.append({'path': rel,
                                'evidence': _quarantine(root, rel,
                                                        path.read_bytes()),
                                'damaged_sha256': item['actual']})
        data = reader(rel, expected)
        if data is None or sha256_bytes(data) != expected:
            unrepaired.append({'path': rel, 'kind': item['kind'],
                               'reason': 'no proven known-good source'})
            continue
        _atomic_write(path, data)
        repaired.append(rel)
    after = verify(root, manifest)
    return {'ok': after['ok'], 'damaged_before': before['damaged'],
            'repaired': repaired, 'unrepaired': unrepaired,
            'quarantined': quarantined, 'ledger': after['ledger'],
            'queue_ok': after['queue_ok'], 'standards': STANDARDS}


def section(role_id):
    from . import defense
    name = defense.ROLES[role_id]['name']
    return (f'## الإصلاح التلقائي — {name}\n'
            '- أي تخريب أو تلف في ملفات العقل الحرجة: كشف بالبصمة، '
            'عزل الدليل في الحجر دون حذف، استرجاع النسخة المثبتة '
            'بالبصمة فقط، ثم إعادة تحقق كاملة.\n'
            '- ما لا يمكن إثبات سلامته يبقى معزولاً ويُصعَّد لميزان؛ '
            'لا يُوثق به ولا يُكتب فوقه بصمت.\n')


if __name__ == '__main__':
    import sys
    cmd = sys.argv[1] if len(sys.argv) > 1 else 'check'
    if cmd == 'manifest':
        MANIFEST.parent.mkdir(parents=True, exist_ok=True)
        MANIFEST.write_text(json.dumps(build_manifest(), ensure_ascii=False,
                                       indent=2) + '\n', encoding='utf-8')
        print(json.dumps({'manifest': str(MANIFEST)}, ensure_ascii=False))
    elif cmd == 'repair':
        print(json.dumps(repair(), ensure_ascii=False, indent=2))
    else:
        print(json.dumps(verify(), ensure_ascii=False, indent=2))
