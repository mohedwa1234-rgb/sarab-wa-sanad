"""Live (event-driven) defensive layer for Sarab & Sanad.

Mohammed's order (2026-12-24): «دفاع لحظي». Three layers, defensive
only, on a client's own repository with their consent and agreed scope:

1. Live eyes: classify sensitive GitHub webhook events (push / PR,
   member & permission changes, deploy keys, branch-protection changes,
   repository visibility, secret-scanning alerts) into bilingual
   alerts with severity and a response step per type.
2. Canary traps: clearly-marked fake keys (never real secrets), a
   hash-only registry, and touch/use detection in diffs or event logs.
3. Ready response: an isolate / rotate / revoke / escalate playbook in
   Arabic + English, bound to each alert type.

Honesty boundary: this reacts to events GitHub delivers to a webhook
the client installs; it is not network monitoring, not a WAF, and not
24/7 live watching of a client's servers. Evidence is hash-only --
payloads and canary values are never stored or reported.
"""
import hashlib
import json
import re
import secrets
import time

SEVERITIES = ('info', 'low', 'medium', 'high', 'critical')

# ---------------------------------------------------------------- playbooks
# Each playbook: ordered response steps, Arabic block then English block.
PLAYBOOKS = {
    'secret_exposed': {
        'ar': ['اعزلوا: أوقفوا استعمال السر المكشوف فوراً.',
               'دوّروا السر عند المزوّد؛ الحذف من الكود لا يكفي.',
               'ألغوا الجلسات والمفاتيح المشتقة منه.',
               'صعّدوا لمالك المستودع مع بصمة الدليل ووقت الحدث.'],
        'en': ['Isolate: stop using the exposed secret immediately.',
               'Rotate the secret at the provider; deleting it from '
               'code is not enough.',
               'Revoke sessions and keys derived from it.',
               'Escalate to the repository owner with the evidence '
               'hash and event time.']},
    'access_granted': {
        'ar': ['تحققوا أن منح الصلاحية مقصود ومن مخوّل.',
               'إن لم يكن مقصوداً: ألغوا الصلاحية فوراً.',
               'راجعوا نشاط الحساب منذ لحظة المنح.',
               'صعّدوا لمالك المستودع مع بصمة الدليل.'],
        'en': ['Verify the access grant was intended and authorised.',
               'If unintended: revoke the access immediately.',
               'Review the account activity since the grant.',
               'Escalate to the repository owner with the evidence '
               'hash.']},
    'deploy_key_added': {
        'ar': ['تحققوا من صاحب المفتاح والغرض منه.',
               'إن كان مجهولاً: احذفوا المفتاح فوراً.',
               'راجعوا عمليات الدفع الأخيرة للمستودع.',
               'صعّدوا لمالك المستودع مع بصمة الدليل.'],
        'en': ['Verify the key owner and its purpose.',
               'If unknown: delete the key immediately.',
               'Review recent pushes to the repository.',
               'Escalate to the repository owner with the evidence '
               'hash.']},
    'protection_weakened': {
        'ar': ['أعيدوا حماية الفرع والفحص الإلزامي فوراً.',
               'راجعوا الدمجات التي مرت أثناء غياب الحماية.',
               'تحققوا ممن غيّر الإعداد ولماذا.',
               'صعّدوا لمالك المستودع مع بصمة الدليل.'],
        'en': ['Restore branch protection and the required check '
               'immediately.',
               'Review merges that landed while protection was off.',
               'Verify who changed the setting and why.',
               'Escalate to the repository owner with the evidence '
               'hash.']},
    'visibility_changed': {
        'ar': ['إن صار المستودع عاماً بلا قصد: أعيدوه خاصاً فوراً.',
               'افترضوا أن أي سر فيه مكشوف ودوّروه.',
               'راجعوا من غيّر الرؤية ومتى.',
               'صعّدوا لمالك المستودع مع بصمة الدليل.'],
        'en': ['If the repository went public unintentionally: make '
               'it private again immediately.',
               'Assume any secret in it is exposed and rotate it.',
               'Review who changed visibility and when.',
               'Escalate to the repository owner with the evidence '
               'hash.']},
    'canary_touched': {
        'ar': ['فخ كشف لُمس: عاملوه كدخيل حتى يثبت العكس.',
               'اعزلوا الحساب أو المصدر الذي لمس الفخ.',
               'دوّروا الأسرار الحقيقية المجاورة لمكان الفخ.',
               'صعّدوا فوراً مع الدليل المختوم، ولا تحذفوا الأثر.'],
        'en': ['A canary trap was touched: treat it as an intruder '
               'until proven otherwise.',
               'Isolate the account or source that touched the trap.',
               'Rotate real secrets near the trap location.',
               'Escalate immediately with the sealed evidence; do '
               'not delete the trace.']},
    'code_change': {
        'ar': ['الفحص اللحظي على الملفات المتغيرة هو الحكم.',
               'عند نتيجة خطرة: أوقفوا الدمج ودوّروا السر.',
               'راجعوا الفاعل والفرع قبل الاعتماد.'],
        'en': ['The instant scan on changed files is the verdict.',
               'On a dangerous finding: block the merge and rotate '
               'the secret.',
               'Review the actor and branch before approving.']},
    'firewall_attack': {
        'ar': ['الجدار يحجب الآن: لا تطفئوا الحماية أثناء الموجة.',
               'تحققوا أن الموقع الشرعي يعمل وقائمة السماح تمر.',
               'شدّدوا حد المعدل مؤقتاً على المسار المستهدف.',
               'وثّقوا العدد والوقت وبصمة الدليل، وصعّدوا للعميل.'],
        'en': ['The wall is blocking now: do not disable protection '
               'during the wave.',
               'Verify the legitimate site works and the allowlist '
               'passes.',
               'Tighten the rate limit temporarily on the targeted '
               'path.',
               'Document count, time and evidence hash; escalate to '
               'the client.']},
    'firewall_probe': {
        'ar': ['سجّلوا النمط: مسار وقاعدة ووقت، بلا IP خام.',
               'إن تكرر على مسار حساس: حوّلوا القاعدة للحجب.',
               'راجعوا أسبوعياً مع سجل الجدار عند العميل.'],
        'en': ['Log the pattern: path, rule and time, no raw IP.',
               'If it repeats on a sensitive path: switch the rule '
               'to block.',
               'Review weekly with the client firewall log.']},
    'generic': {
        'ar': ['راجعوا الحدث والفاعل والوقت.',
               'إن كان غير متوقع: اعزلوا وصعّدوا مع بصمة الدليل.'],
        'en': ['Review the event, actor and time.',
               'If unexpected: isolate and escalate with the '
               'evidence hash.']},
}

# ------------------------------------------------------------- event alerts
# (event, action) -> (alert_type, severity, summary_ar, summary_en)
_EVENT_RULES = {
    ('secret_scanning_alert', 'created'):
        ('secret_exposed', 'critical', 'تنبيه تسريب سر من GitHub',
         'GitHub secret-scanning alert created'),
    ('secret_scanning_alert', 'reopened'):
        ('secret_exposed', 'critical', 'أعيد فتح تنبيه تسريب سر',
         'Secret-scanning alert reopened'),
    ('deploy_key', 'created'):
        ('deploy_key_added', 'high', 'أُضيف مفتاح نشر جديد',
         'New deploy key added'),
    ('deploy_key', 'deleted'):
        ('generic', 'low', 'حُذف مفتاح نشر', 'Deploy key deleted'),
    ('member', 'added'):
        ('access_granted', 'high', 'أُضيف عضو للمستودع',
         'Member added to repository'),
    ('member', 'edited'):
        ('access_granted', 'high', 'تغيّرت صلاحية عضو',
         'Member permission changed'),
    ('member', 'removed'):
        ('generic', 'medium', 'أُزيل عضو من المستودع',
         'Member removed from repository'),
    ('membership', 'added'):
        ('access_granted', 'high', 'أُضيف عضو لفريق',
         'Member added to a team'),
    ('team', 'created'):
        ('access_granted', 'medium', 'أُنشئ فريق جديد',
         'New team created'),
    ('branch_protection_rule', 'deleted'):
        ('protection_weakened', 'critical', 'حُذفت قاعدة حماية فرع',
         'Branch protection rule deleted'),
    ('branch_protection_rule', 'edited'):
        ('protection_weakened', 'high', 'عُدّلت قاعدة حماية فرع',
         'Branch protection rule edited'),
    ('branch_protection_rule', 'created'):
        ('generic', 'low', 'أُنشئت قاعدة حماية فرع',
         'Branch protection rule created'),
    ('repository', 'publicized'):
        ('visibility_changed', 'critical', 'صار المستودع عاماً',
         'Repository made public'),
    ('repository', 'privatized'):
        ('visibility_changed', 'medium', 'صار المستودع خاصاً',
         'Repository made private'),
    ('repository', 'transferred'):
        ('access_granted', 'critical', 'نُقلت ملكية المستودع',
         'Repository ownership transferred'),
    ('installation', 'created'):
        ('access_granted', 'high', 'ثُبّت تطبيق GitHub جديد',
         'New GitHub App installed'),
    ('installation_repositories', 'added'):
        ('access_granted', 'medium', 'مُنح تطبيق وصولاً لمستودعات',
         'App granted access to repositories'),
    ('organization', 'member_added'):
        ('access_granted', 'high', 'أُضيف عضو للمنظمة',
         'Member added to organisation'),
    ('code_scanning_alert', 'created'):
        ('secret_exposed', 'high', 'تنبيه فحص كود جديد',
         'New code-scanning alert'),
    ('dependabot_alert', 'created'):
        ('generic', 'medium', 'تنبيه مكتبة ضعيفة جديد',
         'New vulnerable-dependency alert'),
}


def _evidence_hash(payload):
    canonical = json.dumps(payload, sort_keys=True, ensure_ascii=False,
                           default=str)
    return hashlib.sha256(canonical.encode()).hexdigest()[:16]


def classify_event(event_name, payload, now=None):
    """One GitHub webhook event -> one bilingual alert (or None).

    Only event metadata is read; the payload itself is never stored,
    only its hash. Unknown events return None (no noise alerts).
    """
    if not isinstance(payload, dict) or not event_name:
        return None
    action = payload.get('action')
    repo = (payload.get('repository') or {}).get('full_name')
    actor = (payload.get('sender') or {}).get('login')

    if event_name == 'push':
        forced = bool(payload.get('forced'))
        alert_type, severity = 'code_change', 'high' if forced else 'low'
        ar = 'دفع قسري أعاد كتابة التاريخ' if forced else 'دفع كود جديد'
        en = ('Force-push rewrote history' if forced
              else 'New code pushed')
    elif event_name == 'pull_request':
        if action not in ('opened', 'reopened', 'synchronize', 'closed'):
            return None
        merged = bool((payload.get('pull_request') or {}).get('merged'))
        alert_type = 'code_change'
        severity = 'medium' if merged else 'low'
        ar = 'دُمج طلب سحب' if merged else 'طلب سحب يحتاج فحصاً لحظياً'
        en = 'Pull request merged' if merged else \
            'Pull request needs instant scan'
    else:
        rule = _EVENT_RULES.get((event_name, action))
        if rule is None:
            return None
        alert_type, severity, ar, en = rule

    return {'type': alert_type, 'event': event_name, 'action': action,
            'severity': severity, 'repository': repo, 'actor': actor,
            'summary_ar': ar, 'summary_en': en,
            'evidence_sha256': _evidence_hash(payload),
            'at': int(now if now is not None else time.time()),
            'playbook': PLAYBOOKS[alert_type]}


def alert_bilingual(alert):
    """Arabic block, then English block. Never mixed on one line."""
    icon = {'critical': '🚨', 'high': '⛔', 'medium': '⚠️',
            'low': 'ℹ️', 'info': 'ℹ️'}[alert['severity']]
    lines = [f"{icon} سراب وسند — تنبيه دفاع لحظي "
             f"[{alert['severity']}]: {alert['summary_ar']}",
             f"المستودع: {alert['repository']} | الفاعل: "
             f"{alert['actor']} | دليل: {alert['evidence_sha256']}",
             'خطوات الاستجابة:']
    lines += [f"- {s}" for s in alert['playbook']['ar']]
    lines += [f"{icon} Sarab & Sanad — live defense alert "
              f"[{alert['severity']}]: {alert['summary_en']}",
              f"Repository: {alert['repository']} | Actor: "
              f"{alert['actor']} | Evidence: {alert['evidence_sha256']}",
              'Response steps:']
    lines += [f"- {s}" for s in alert['playbook']['en']]
    return '\n'.join(lines)


# ------------------------------------------------------------------- canary
CANARY_PREFIX = 'SARAB-CANARY-TRAP-NOT-A-REAL-SECRET-'
_CANARY_RE = re.compile(re.escape(CANARY_PREFIX) + r'[0-9a-f]{32}')


def generate_canary():
    """A clearly-marked fake key. It grants nothing and is not a secret."""
    return CANARY_PREFIX + secrets.token_hex(16)


def register_canary(registry, token, location, label='', now=None):
    """Hash-only registry entry; the token value is never stored."""
    if not _CANARY_RE.fullmatch(token or ''):
        raise ValueError('not a marked canary token')
    entry = {'id': hashlib.sha256(token.encode()).hexdigest()[:12],
             'token_sha256': hashlib.sha256(token.encode()).hexdigest(),
             'location': location, 'label': label,
             'created_at': int(now if now is not None else time.time()),
             'touches': 0}
    if any(e['token_sha256'] == entry['token_sha256'] for e in registry):
        raise ValueError('canary already registered')
    registry.append(entry)
    return entry


def detect_canary_touch(texts, registry, source='diff', now=None):
    """Find registered canaries appearing in diffs / logs / payloads.

    texts: iterable of (where, text). Returns bilingual-ready alerts;
    the canary value itself never appears in an alert.
    """
    by_hash = {e['token_sha256']: e for e in registry}
    alerts = []
    for where, text in texts:
        if not text:
            continue
        for match in _CANARY_RE.finditer(text):
            digest = hashlib.sha256(match.group(0).encode()).hexdigest()
            entry = by_hash.get(digest)
            if entry is None:
                continue
            entry['touches'] += 1
            alerts.append({
                'type': 'canary_touched', 'event': source,
                'action': 'touched', 'severity': 'critical',
                'repository': where, 'actor': None,
                'summary_ar': f"لُمس فخ كشف ({entry['label'] or entry['id']})",
                'summary_en': f"Canary trap touched "
                              f"({entry['label'] or entry['id']})",
                'canary_id': entry['id'],
                'planted_at': entry['location'],
                'evidence_sha256': hashlib.sha256(
                    f"{digest}|{where}|{source}".encode()
                ).hexdigest()[:16],
                'at': int(now if now is not None else time.time()),
                'playbook': PLAYBOOKS['canary_touched']})
    return alerts


# ------------------------------------------------------------ sealed evidence
def seal_evidence(alert, prev_hash=''):
    """Hash-chain one alert into tamper-evident evidence (hash-only)."""
    body = {k: alert[k] for k in
            ('type', 'event', 'action', 'severity', 'repository',
             'actor', 'evidence_sha256', 'at') if k in alert}
    canonical = json.dumps(body, sort_keys=True, ensure_ascii=False,
                           default=str)
    seal = hashlib.sha256((prev_hash + '|' + canonical).encode()
                          ).hexdigest()
    return {'alert': body, 'prev': prev_hash, 'seal': seal}


def verify_chain(records):
    prev = ''
    for record in records:
        if record.get('prev') != prev:
            return False
        expected = seal_evidence(record['alert'], prev)['seal']
        if expected != record.get('seal'):
            return False
        prev = record['seal']
    return True


def process_event(event_name, payload, registry=(), now=None):
    """Classify one webhook event + scan its text for canary touches."""
    alerts = []
    alert = classify_event(event_name, payload, now=now)
    if alert is not None:
        alerts.append(alert)
    if registry:
        text = json.dumps(payload, ensure_ascii=False, default=str)
        repo = (payload.get('repository') or {}).get('full_name') \
            if isinstance(payload, dict) else None
        alerts += detect_canary_touch([(repo or 'webhook', text)],
                                      list(registry), source='webhook',
                                      now=now)
    return alerts
