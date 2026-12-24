"""Deception, isolation, intruder evidence, defense-in-depth.

Mohammed's order (2026-12-24): strengthen the defensive system with
deception (التمويه), isolation (العزل), recording the intruder's IP,
more than one wall, and -- if a breach happens -- making the loot
useless to the intruder. Defensive only, inside the client's own
environment with written consent; no counter-attack, nothing external
is touched.

1. Deception: internally-marked fake files / paths / endpoints /
   records. Every fake value is synthetic and grants nothing; the
   registry is hash-only. Touching one raises a critical alert.
2. Isolation: graded containment (freeze deploys -> revoke sessions
   -> cut keys -> isolate service), each grade needs the client's
   prior written approval for that grade; safe rollback per grade.
3. Intruder evidence: hash-chained log (IP, time, path, fingerprint)
   handed to the client for their formal escalation; any tampering
   breaks the chain and is detected.
4. Defense in depth: ordered installable layers with an auditor that
   names exactly which wall is missing at the client.
5. Useless loot: secret splitting (all shares required, shares kept
   apart), short-lived revocable tokens, instant rotation plan, and
   crypto-shredding under dual approval -- stolen bytes alone buy
   the intruder nothing.

Honesty boundary: these are mechanisms and plans the client installs
in their environment; nothing here watches a network by itself, and
no layer promises stopping every attack.
"""
import hashlib
import ipaddress
import json
import secrets
import time

from . import live_defense as ld

FAKE_MARKER = 'SARAB-DECOY-NOT-REAL-'


def _sha(text):
    return hashlib.sha256(text.encode()).hexdigest()


# --------------------------------------------------------------- 1. deception
_DECOY_TEMPLATES = {
    'file': ('.env.backup-decoy',
             FAKE_MARKER + 'DATABASE_HOST=invalid.example\n'),
    'path': ('/admin-old-backup/', None),
    'endpoint': ('/api/v1/internal/export-all', None),
    'record': ('customers_export_decoy.csv',
               'id,name,email\n0,Decoy Person,decoy@invalid.example\n'),
    'key': ('decoy_api_key.txt', None),  # value generated per decoy
}


def generate_decoys(kinds=('file', 'path', 'endpoint', 'record', 'key')):
    """Fake assets to plant in the client's environment, with consent.

    Returns (assets, registry): assets carry the synthetic content to
    plant; the registry is hash-only and is what we keep. No asset
    contains a real secret or real personal data -- every value is
    marked or points at invalid.example.
    """
    assets, registry = [], []
    for kind in kinds:
        if kind not in _DECOY_TEMPLATES:
            raise ValueError(f'unknown decoy kind: {kind!r}')
        location, content = _DECOY_TEMPLATES[kind]
        token = FAKE_MARKER + secrets.token_hex(12)
        if content is None:
            content = token
        elif FAKE_MARKER in content:
            content = content.replace(FAKE_MARKER, token)
        assets.append({'kind': kind, 'location': location,
                       'content': content})
        registry.append({'id': _sha(token)[:12], 'kind': kind,
                         'location': location,
                         'token_sha256': _sha(token),
                         'content_sha256': _sha(content),
                         'touches': 0})
    return assets, registry


def detect_decoy_touch(events, registry, now=None):
    """events: iterable of dicts {path, ip?, actor?} from client logs.

    A touch on a decoy location, or a decoy token appearing anywhere,
    is a critical alert: no legitimate user has a reason to be there.
    """
    by_location = {e['location']: e for e in registry}
    by_token = {e['token_sha256']: e for e in registry}
    alerts = []
    for event in events or []:
        if not isinstance(event, dict):
            continue
        path = str(event.get('path') or '')
        entry = by_location.get(path)
        if entry is None:
            for token_hash, candidate in by_token.items():
                if token_hash[:16] in path:
                    entry = candidate
                    break
        if entry is None:
            continue
        entry['touches'] += 1
        alerts.append({
            'type': 'canary_touched', 'event': 'decoy',
            'action': 'touched', 'severity': 'critical',
            'repository': entry['location'],
            'actor': event.get('actor'),
            'summary_ar': f"لُمس أصل تمويه ({entry['kind']}: "
                          f"{entry['location']}) — دخيل حتى يثبت العكس",
            'summary_en': f"Decoy asset touched ({entry['kind']}: "
                          f"{entry['location']}) -- intruder until "
                          f"proven otherwise",
            'decoy_id': entry['id'],
            'evidence_sha256': _sha(
                f"{entry['token_sha256']}|{path}")[:16],
            'at': int(now if now is not None else time.time()),
            'playbook': ld.PLAYBOOKS['canary_touched']})
    return alerts


# ---------------------------------------------------------------- 2. isolation
ISOLATION_GRADES = {
    1: {'name_ar': 'تجميد النشر', 'name_en': 'Freeze deploys',
        'actions_ar': ['إيقاف النشر والدمج مؤقتاً',
                       'رفع المراقبة والتنبيه لأعلى درجة'],
        'actions_en': ['Pause deploys and merges',
                       'Raise monitoring and alerting to maximum'],
        'rollback_ar': 'استئناف النشر بعد مراجعة ميزان',
        'rollback_en': 'Resume deploys after Mizan review'},
    2: {'name_ar': 'إلغاء الجلسات والصلاحيات المشبوهة',
        'name_en': 'Revoke suspect sessions and access',
        'actions_ar': ['إلغاء كل الجلسات النشطة',
                       'تعليق الحسابات المشبوهة وإلغاء صلاحياتها',
                       'فرض تغيير كلمات المرور عند العودة'],
        'actions_en': ['Revoke all active sessions',
                       'Suspend suspect accounts and their access',
                       'Force password reset on return'],
        'rollback_ar': 'إعادة تفعيل الحسابات السليمة واحداً واحداً',
        'rollback_en': 'Re-enable clean accounts one by one'},
    3: {'name_ar': 'قطع المفاتيح وتدوير الأسرار',
        'name_en': 'Cut keys and rotate secrets',
        'actions_ar': ['إلغاء مفاتيح API والنشر كلها',
                       'تدوير كل سر عند مزوّده',
                       'إصدار مفاتيح قصيرة العمر بديلة'],
        'actions_en': ['Revoke all API and deploy keys',
                       'Rotate every secret at its provider',
                       'Issue short-lived replacement keys'],
        'rollback_ar': 'لا تراجع للمفاتيح القديمة؛ البديلة تبقى',
        'rollback_en': 'No rollback to old keys; replacements stay'},
    4: {'name_ar': 'عزل الخدمة كاملة',
        'name_en': 'Isolate the whole service',
        'actions_ar': ['تحويل الموقع لصفحة صيانة عند الجدار',
                       'فصل الخدمة عن قاعدة البيانات والشبكة',
                       'حفظ صورة أدلة مختومة قبل أي تنظيف'],
        'actions_en': ['Switch the site to a maintenance page at '
                       'the wall',
                       'Disconnect the service from database and '
                       'network',
                       'Seal an evidence snapshot before any cleanup'],
        'rollback_ar': 'إعادة الوصل تدريجياً بعد تقرير نظافة شامل',
        'rollback_en': 'Reconnect gradually after a full clean '
                       'report'},
}


def isolation_plan(grade, approved_grades=()):
    """Graded containment plan. Refuses without prior written approval
    for that exact grade -- isolation hurts availability, so the
    client pre-approves each grade in the agreement, in writing."""
    if grade not in ISOLATION_GRADES:
        raise ValueError('grade must be 1..4')
    if grade not in set(approved_grades or ()):
        return {'grade': grade, 'allowed': False,
                'reason_ar': 'لا موافقة مسبقة مكتوبة من العميل على '
                             'درجة العزل هذه؛ صعّدوا وخذوا موافقته '
                             'أولاً.',
                'reason_en': 'No prior written client approval for '
                             'this isolation grade; escalate and get '
                             'it first.'}
    spec = ISOLATION_GRADES[grade]
    return {'grade': grade, 'allowed': True,
            'name_ar': spec['name_ar'], 'name_en': spec['name_en'],
            'actions_ar': list(spec['actions_ar']),
            'actions_en': list(spec['actions_en']),
            'rollback_ar': spec['rollback_ar'],
            'rollback_en': spec['rollback_en'],
            'lower_grades_included': list(range(1, grade))}


# ------------------------------------------------------- 3. intruder evidence
def record_intruder(log, ip, path, fingerprint='', note='', now=None):
    """Append one sealed evidence record. IP is the client's own log
    data inside their environment, kept for their formal escalation
    (provider / authority); the chain makes silent edits detectable.
    """
    ip = str(ipaddress.ip_address(str(ip).strip()))
    path = str(path or '/')[:500]
    prev = log[-1]['seal'] if log else ''
    record = {'ip': ip, 'path': path,
              'fingerprint_sha256': _sha(str(fingerprint))[:16]
              if fingerprint else '',
              'note': str(note)[:200],
              'at': int(now if now is not None else time.time()),
              'prev': prev}
    canonical = json.dumps(
        {k: record[k] for k in
         ('ip', 'path', 'fingerprint_sha256', 'note', 'at', 'prev')},
        sort_keys=True, ensure_ascii=False)
    record['seal'] = _sha(canonical)
    log.append(record)
    return record


def verify_intruder_log(log):
    prev = ''
    for record in log or []:
        if record.get('prev') != prev:
            return {'ok': False, 'entries': len(log),
                    'broken_at': record.get('at')}
        canonical = json.dumps(
            {k: record.get(k) for k in
             ('ip', 'path', 'fingerprint_sha256', 'note', 'at',
              'prev')}, sort_keys=True, ensure_ascii=False)
        if _sha(canonical) != record.get('seal'):
            return {'ok': False, 'entries': len(log),
                    'broken_at': record.get('at')}
        prev = record['seal']
    return {'ok': True, 'entries': len(log or []), 'broken_at': None}


def intruder_report_bilingual(log, client=''):
    check = verify_intruder_log(log)
    ips = sorted({r['ip'] for r in log or []})
    lines = [f'سراب وسند — سجل أدلة المخترق {client}: '
             f"{check['entries']} سجلاً، السلسلة "
             f"{'سليمة' if check['ok'] else 'مكسورة — عُبث بالسجل'}",
             f"عناوين IP المسجلة: {', '.join(ips) or 'لا شيء'}",
             'يُسلَّم للعميل لتصعيده الرسمي عند المزوّد أو الجهة '
             'المختصة؛ لا هجوم مضاد ولا تواصل مع المخترق.']
    lines += [f"Sarab & Sanad — intruder evidence log {client}: "
              f"{check['entries']} records, chain "
              f"{'intact' if check['ok'] else 'BROKEN -- tampered'}",
              f"Recorded IPs: {', '.join(ips) or 'none'}",
              'Handed to the client for formal escalation with the '
              'provider or authority; no counter-attack and no '
              'contact with the intruder.']
    return '\n'.join(lines)


# --------------------------------------------------------- 4. defense in depth
LAYERS = [
    ('cloudflare_wall', 'جدار Cloudflare وصد الإغراق',
     'Cloudflare wall and flood absorption'),
    ('repo_rules', 'قواعد مستودع وحماية فرع وفحص إلزامي',
     'Repository rules, branch protection, required check'),
    ('instant_scan', 'فحص لحظي عند كل دفع ودمج',
     'Instant scan on every push and merge'),
    ('live_eyes', 'عيون لحظية على أحداث الصلاحيات والمفاتيح',
     'Live eyes on access and key events'),
    ('deception', 'تمويه وفخاخ كشف',
     'Deception and canary traps'),
    ('least_privilege', 'صلاحيات أقل ومفاتيح قصيرة العمر',
     'Least privilege and short-lived keys'),
    ('encryption', 'تشفير بيانات بمفاتيح خارج البيئة',
     'Data encryption with keys outside the environment'),
    ('isolated_backup', 'نسخ احتياطي معزول ومختبر الاسترجاع',
     'Isolated backup with tested restore'),
]


def audit_layers(installed):
    """Which walls stand at the client, which are missing, in order."""
    installed = set(installed or ())
    known = {key for key, _, _ in LAYERS}
    unknown = installed - known
    if unknown:
        raise ValueError(f'unknown layers: {sorted(unknown)}')
    standing = [{'layer': k, 'name_ar': ar, 'name_en': en}
                for k, ar, en in LAYERS if k in installed]
    missing = [{'layer': k, 'name_ar': ar, 'name_en': en}
               for k, ar, en in LAYERS if k not in installed]
    return {'standing': standing, 'missing': missing,
            'score': len(standing), 'max': len(LAYERS),
            'next_ar': missing[0]['name_ar'] if missing else 'لا شيء',
            'next_en': missing[0]['name_en'] if missing else 'none',
            'note_ar': 'كل جدار وحده يخترق يوماً؛ القوة أن اختراق '
                       'واحد لا يفتح الباقي.',
            'note_en': 'Any single wall falls one day; the strength '
                       'is that breaching one opens none of the '
                       'others.'}


# ------------------------------------------------------------ 5. useless loot
def split_secret(secret, shares=3):
    """XOR-split a secret: every share is required, shares are kept
    in different places, so stealing one place yields random bytes.
    """
    if shares < 2:
        raise ValueError('need at least 2 shares')
    data = secret.encode() if isinstance(secret, str) else bytes(secret)
    if not data:
        raise ValueError('empty secret')
    parts = [secrets.token_bytes(len(data)) for _ in range(shares - 1)]
    last = bytearray(data)
    for part in parts:
        for i, byte in enumerate(part):
            last[i] ^= byte
    parts.append(bytes(last))
    return [p.hex() for p in parts]


def join_secret(shares_hex):
    parts = [bytes.fromhex(s) for s in shares_hex]
    if len(parts) < 2 or len({len(p) for p in parts}) != 1:
        raise ValueError('shares missing or mismatched')
    out = bytearray(parts[0])
    for part in parts[1:]:
        for i, byte in enumerate(part):
            out[i] ^= byte
    return bytes(out)


class ShortLivedTokens:
    """Tokens that die fast and can be killed instantly: a stolen one
    is worthless within minutes, or the moment we revoke it."""

    def __init__(self, ttl_seconds=900):
        self.ttl = int(ttl_seconds)
        self._tokens = {}  # hash -> {subject, expires_at, revoked}

    def issue(self, subject, now=None):
        now = int(now if now is not None else time.time())
        token = 'sarab-tok-' + secrets.token_hex(16)
        self._tokens[_sha(token)] = {
            'subject': subject, 'expires_at': now + self.ttl,
            'revoked': False}
        return token

    def verify(self, token, now=None):
        now = int(now if now is not None else time.time())
        entry = self._tokens.get(_sha(token or ''))
        if entry is None or entry['revoked']:
            return None
        if now > entry['expires_at']:
            return None
        return entry['subject']

    def revoke(self, token):
        entry = self._tokens.get(_sha(token or ''))
        if entry is None:
            return False
        entry['revoked'] = True
        return True

    def revoke_all(self, subject=None):
        count = 0
        for entry in self._tokens.values():
            if subject is None or entry['subject'] == subject:
                if not entry['revoked']:
                    entry['revoked'] = True
                    count += 1
        return count


def crypto_shred_plan(approvers, asset=''):
    """Destroying the keys destroys the data. Dual approval, always:
    two distinct named approvers, or the plan refuses."""
    approvers = [str(a).strip() for a in approvers or [] if str(a).strip()]
    if len(set(approvers)) < 2:
        return {'allowed': False,
                'reason_ar': 'الحذف الآمن بتشفير مدمر يحتاج موافقة '
                             'مزدوجة من شخصين مختلفين مسميين.',
                'reason_en': 'Crypto-shredding needs dual approval '
                             'from two distinct named people.'}
    return {'allowed': True, 'asset': asset, 'approvers': approvers,
            'steps_ar': ['تأكيد أن النسخ الاحتياطي المعزول سليم أو '
                         'أن الحذف مقصود نهائياً',
                         'تدمير كل حصص مفاتيح التشفير في أماكنها',
                         'تدوير ما جاور الأصل من أسرار',
                         'توثيق مختوم: من وافق ومتى وما دُمّر'],
            'steps_en': ['Confirm the isolated backup is sound, or '
                         'that deletion is intended and final',
                         'Destroy every encryption-key share in its '
                         'own place',
                         'Rotate secrets adjacent to the asset',
                         'Sealed record: who approved, when, what was '
                         'destroyed'],
            'note_ar': 'بعد تدمير المفاتيح البيانات المشفرة بلا قيمة '
                       'لأي سارق، وبلا رجعة لنا أيضاً.',
            'note_en': 'After key destruction the encrypted data is '
                       'worthless to any thief -- and unrecoverable '
                       'for us too.'}


def useless_loot_guide():
    ar = ['سراب وسند — لو اخترق ما يستفيد:',
          '- البيانات مشفرة ومفاتيحها خارج البيئة ومجزأة حصصاً؛ '
          'سرقة مكان واحد تعطي بايتات عشوائية.',
          '- المفاتيح قصيرة العمر وقابلة للإلغاء الفوري؛ المسروق '
          'يموت بدقائق أو عند أول تنبيه.',
          '- المسارات المعرضة فيها بيانات تمويه لا حقيقية؛ ما يسرقه '
          'المخترق أولاً هو الفخ نفسه.',
          '- عند الاشتباه: عزل بدرجات موافق عليها مسبقاً، تدوير فوري، '
          'وسجل أدلة مختوم للتصعيد الرسمي.',
          '- الحذف الآمن بتدمير المفاتيح وبموافقة مزدوجة فقط.']
    en = ['Sarab & Sanad -- if breached, the loot is useless:',
          '- Data is encrypted, keys live outside the environment '
          'and split into shares; stealing one place yields random '
          'bytes.',
          '- Keys are short-lived and instantly revocable; a stolen '
          'one dies in minutes or at the first alert.',
          '- Exposed paths hold decoy data, not real data; the first '
          'thing an intruder steals is the trap itself.',
          '- On suspicion: pre-approved graded isolation, instant '
          'rotation, and a sealed evidence log for formal '
          'escalation.',
          '- Secure deletion is crypto-shredding under dual approval '
          'only.']
    return '\n'.join(ar + [''] + en)
