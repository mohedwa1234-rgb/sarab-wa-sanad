"""Firewall package for Sarab & Sanad clients (defensive only).

Mohammed's order (2026-12-24): «كيف نعمل جدار حماية وصد هجوم شبكي».
Honest answer built here: we do not build a global network. The wall
is Cloudflare in front of the client's site; our role is install,
tune, monitor and respond, with the client's consent and agreed
scope. This module never touches any external site:

1. Rule generator: importable Cloudflare WAF / rate-limit / bot rules
   (JSON + API instructions + Terraform snippet), tuned per site type
   (shop / company / api), monitor-first then block, allowlist first,
   sensitive paths (login/admin/api/checkout) protected from flooding
   and credential guessing.
2. Config auditor: reads configuration the client grants us (DNS,
   security headers, origin exposure flags) and scores gaps in
   Arabic + English. No attack, no aggressive scanning: it judges
   supplied config only.
3. Install guide: step-by-step Arabic block then English block --
   DNS move, origin-IP hiding, rule activation, verification, safe
   rollback.
4. Alert link: firewall events (blocked / challenged / allowed)
   become live_defense alerts with severity and response playbook;
   client IPs are hash-only in evidence.
"""
import hashlib
import ipaddress
import json
import re
import time

from . import live_defense as ld

PROFILES = {
    'shop': {
        'label_ar': 'متجر', 'label_en': 'shop',
        'sensitive_paths': ['/login', '/admin', '/wp-admin',
                            '/checkout', '/cart', '/account'],
        'login_per_minute': 10, 'general_per_minute': 300,
        'api_per_minute': 120},
    'company': {
        'label_ar': 'شركة', 'label_en': 'company',
        'sensitive_paths': ['/login', '/admin', '/wp-admin',
                            '/contact'],
        'login_per_minute': 10, 'general_per_minute': 200,
        'api_per_minute': 60},
    'api': {
        'label_ar': 'واجهة برمجية', 'label_en': 'api',
        'sensitive_paths': ['/api/auth', '/api/login', '/admin'],
        'login_per_minute': 20, 'general_per_minute': 600,
        'api_per_minute': 600},
}

# Paths that must never be reachable from the public internet.
_FORBIDDEN_PATHS = ['/.env', '/.git/', '/wp-config.php',
                    '/config.php', '/.aws/', '/backup', '/.svn/']
_BAD_BOT_AGENTS = ['sqlmap', 'nikto', 'nmap', 'masscan', 'zgrab',
                   'hydra', 'dirbuster', 'gobuster']


def _check_profile(profile):
    if profile not in PROFILES:
        raise ValueError(f'unknown profile: {profile!r} '
                         f'(shop/company/api)')
    return PROFILES[profile]


def _check_ips(allowlist_ips):
    ips = []
    for raw in allowlist_ips or []:
        net = ipaddress.ip_network(str(raw).strip(), strict=False)
        ips.append(str(net))
    return ips


def _check_paths(paths):
    clean = []
    for raw in paths or []:
        path = str(raw).strip()
        if not path.startswith('/') or any(c in path for c in '"\\ \n'):
            raise ValueError(f'unsafe path: {raw!r}')
        clean.append(path)
    return clean


def generate_rules(profile='company', mode='monitor',
                   allowlist_ips=(), allowlist_paths=(),
                   extra_sensitive_paths=()):
    """Importable Cloudflare rule set for one client site.

    mode='monitor': every rule only logs (first week, zero breakage).
    mode='block':   forbidden paths and bad bots blocked, sensitive
                    paths challenged, rate limits enforced.
    The allowlist rule is always first and always skips the rest.
    """
    cfg = _check_profile(profile)
    if mode not in ('monitor', 'block'):
        raise ValueError("mode must be 'monitor' or 'block'")
    ips = _check_ips(allowlist_ips)
    allow_paths = _check_paths(allowlist_paths)
    sensitive = cfg['sensitive_paths'] + _check_paths(
        extra_sensitive_paths)
    blocking = mode == 'block'

    def act(block_action):
        return block_action if blocking else 'log'

    custom = []
    if ips or allow_paths:
        parts = []
        if ips:
            parts.append('(ip.src in {' + ' '.join(ips) + '})')
        for path in allow_paths:
            parts.append(f'(http.request.uri.path starts_with "{path}")')
        custom.append({
            'name': 'sarab-allowlist-first',
            'expression': ' or '.join(parts),
            'action': 'skip',
            'description': 'Client allowlist: never challenged or '
                           'rate-limited by Sarab rules.'})
    custom.append({
        'name': 'sarab-forbidden-paths',
        'expression': ' or '.join(
            f'(http.request.uri.path starts_with "{p}")'
            for p in _FORBIDDEN_PATHS),
        'action': act('block'),
        'description': 'Secrets/config/backup paths are never public.'})
    custom.append({
        'name': 'sarab-known-attack-tools',
        'expression': ' or '.join(
            f'(lower(http.user_agent) contains "{a}")'
            for a in _BAD_BOT_AGENTS),
        'action': act('block'),
        'description': 'Known offensive scanner user-agents.'})
    custom.append({
        'name': 'sarab-sensitive-paths-challenge',
        'expression': ' or '.join(
            f'(http.request.uri.path starts_with "{p}")'
            for p in sensitive),
        'action': act('managed_challenge'),
        'description': 'Login/admin/checkout: human check before '
                       'credential guessing.'})

    def rate(name, paths, per_minute, mitigation_seconds):
        expr = ' or '.join(
            f'(http.request.uri.path starts_with "{p}")' for p in paths)
        return {'name': name, 'expression': expr,
                'characteristics': ['ip.src'],
                'period_seconds': 60,
                'requests_per_period': per_minute,
                'mitigation_timeout_seconds': mitigation_seconds,
                'action': act('block')}

    login_paths = [p for p in sensitive
                   if any(k in p for k in ('login', 'admin', 'auth'))]
    rate_limits = [
        rate('sarab-login-guessing-limit', login_paths,
             cfg['login_per_minute'], 600),
        rate('sarab-api-flood-limit', ['/api/'],
             cfg['api_per_minute'], 60),
        {'name': 'sarab-general-flood-limit',
         'expression': '(http.request.uri.path starts_with "/")',
         'characteristics': ['ip.src'], 'period_seconds': 60,
         'requests_per_period': cfg['general_per_minute'],
         'mitigation_timeout_seconds': 60,
         'action': act('block')},
    ]
    return {
        'profile': profile, 'mode': mode,
        'custom_rules': custom,
        'rate_limiting_rules': rate_limits,
        'bot_settings': {
            'bot_fight_mode': True,
            'browser_integrity_check': True,
            'security_level': 'medium' if blocking else 'essentially_off',
            'note_ar': 'وضع البوتات يُفعَّل من لوحة Cloudflare؛ '
                       'القواعد أعلاه لا تعتمد عليه وحده.',
            'note_en': 'Bot Fight Mode is toggled in the Cloudflare '
                       'dashboard; the rules above do not rely on it '
                       'alone.'},
        'ddos': {
            'note_ar': 'صد إغراق DDoS من شبكة Cloudflare نفسها عند '
                       'تفعيل البروكسي البرتقالي؛ دورنا الضبط '
                       'والمراقبة، لا شبكة عالمية من عندنا.',
            'note_en': 'DDoS absorption is Cloudflare network itself '
                       'once the orange-cloud proxy is on; our role '
                       'is tuning and monitoring, not a global '
                       'network of our own.'},
        'api_instructions': [
            'Create the zone ruleset phase '
            'http_request_firewall_custom with custom_rules in order '
            '(allowlist first).',
            'Create phase http_ratelimit with rate_limiting_rules.',
            'Run mode=monitor for the first week; review logs with '
            'the client, then regenerate mode=block.',
            'Keep the API token scoped to this zone only, stored by '
            'the client, never in chat or git.'],
    }


def terraform_snippet(profile='company', mode='monitor',
                      allowlist_ips=(), allowlist_paths=()):
    """Minimal Terraform for the custom rules (client applies it)."""
    rules = generate_rules(profile, mode, allowlist_ips,
                           allowlist_paths)
    lines = ['# Sarab & Sanad firewall rules -- client applies with '
             'their own Cloudflare token.',
             'resource "cloudflare_ruleset" "sarab_waf" {',
             '  zone_id = var.zone_id',
             '  name    = "sarab-wa-sanad-waf"',
             '  kind    = "zone"',
             '  phase   = "http_request_firewall_custom"']
    for rule in rules['custom_rules']:
        lines += ['  rules {',
                  f'    action      = "{rule["action"]}"',
                  f'    expression  = {json.dumps(rule["expression"])}',
                  f'    description = {json.dumps(rule["name"])}',
                  '    enabled     = true',
                  '  }']
    lines.append('}')
    return '\n'.join(lines) + '\n'


# ------------------------------------------------------------ config audit
# check id -> (weight, gap_ar, gap_en, fix_ar, fix_en)
_CHECKS = {
    'proxied': (20, 'النطاق غير ممرر عبر Cloudflare (سحابة رمادية)',
                'Domain not proxied through Cloudflare (grey cloud)',
                'فعّلوا البروكسي البرتقالي على سجلات الموقع.',
                'Enable the orange-cloud proxy on site records.'),
    'origin_hidden': (20, 'IP السيرفر الأصلي مكشوف أو قابل للتخمين',
                      'Origin server IP exposed or guessable',
                      'غيّروا IP الأصل بعد التفعيل واقبلوا اتصال '
                      'Cloudflare فقط.',
                      'Rotate the origin IP after activation and '
                      'accept Cloudflare connections only.'),
    'ssl_strict': (15, 'تشفير SSL ليس Full (Strict)',
                   'SSL mode is not Full (Strict)',
                   'اضبطوا SSL على Full (Strict) بشهادة أصل صالحة.',
                   'Set SSL to Full (Strict) with a valid origin '
                   'certificate.'),
    'https_redirect': (10, 'لا تحويل قسري إلى HTTPS',
                       'No forced HTTPS redirect',
                       'فعّلوا Always Use HTTPS.',
                       'Enable Always Use HTTPS.'),
    'hsts': (10, 'ترويسة HSTS غائبة', 'HSTS header missing',
             'أضيفوا Strict-Transport-Security.',
             'Add Strict-Transport-Security.'),
    'headers': (10, 'ترويسات أمان ناقصة (CSP/X-Content-Type-Options)',
                'Security headers incomplete '
                '(CSP/X-Content-Type-Options)',
                'أضيفوا CSP وX-Content-Type-Options وReferrer-Policy.',
                'Add CSP, X-Content-Type-Options and Referrer-Policy.'),
    'waf_rules': (10, 'لا قواعد جدار مفعلة', 'No WAF rules active',
                  'استوردوا قواعد سراب وسند بوضع المراقبة أولاً.',
                  'Import Sarab rules in monitor mode first.'),
    'dnssec': (5, 'DNSSEC غير مفعل', 'DNSSEC not enabled',
               'فعّلوا DNSSEC عند المسجل.',
               'Enable DNSSEC at the registrar.'),
}


def audit_config(config):
    """Score client-granted configuration. Judges supplied config only.

    config keys (all optional, missing = gap): proxied, origin_hidden,
    ssl_mode, always_https, headers (dict), waf_rules_active, dnssec.
    """
    if not isinstance(config, dict):
        raise ValueError('config must be a dict')
    headers = {str(k).lower() for k in (config.get('headers') or {})}
    passed = {
        'proxied': bool(config.get('proxied')),
        'origin_hidden': bool(config.get('origin_hidden')),
        'ssl_strict': str(config.get('ssl_mode', '')).lower()
                      in ('full_strict', 'full (strict)', 'strict'),
        'https_redirect': bool(config.get('always_https')),
        'hsts': 'strict-transport-security' in headers,
        'headers': {'content-security-policy',
                    'x-content-type-options'} <= headers,
        'waf_rules': bool(config.get('waf_rules_active')),
        'dnssec': bool(config.get('dnssec')),
    }
    score = sum(_CHECKS[k][0] for k, ok in passed.items() if ok)
    gaps = [{'check': k, 'weight': _CHECKS[k][0],
             'gap_ar': _CHECKS[k][1], 'gap_en': _CHECKS[k][2],
             'fix_ar': _CHECKS[k][3], 'fix_en': _CHECKS[k][4]}
            for k, ok in passed.items() if not ok]
    gaps.sort(key=lambda g: -g['weight'])
    grade = ('strong' if score >= 85 else
             'partial' if score >= 50 else 'exposed')
    return {'score': score, 'max': 100, 'grade': grade,
            'passed': sorted(k for k, ok in passed.items() if ok),
            'gaps': gaps,
            'note_ar': 'الدرجة من إعدادات منحها العميل بإذنه فقط؛ '
                       'لا مسح عدواني ولا هجوم.',
            'note_en': 'Score is from client-granted configuration '
                       'only; no aggressive scan, no attack.'}


def audit_bilingual(result, domain=''):
    lines = [f"سراب وسند — تدقيق جدار الحماية {domain}: "
             f"{result['score']}/100 ({result['grade']})"]
    lines += [f"- {g['gap_ar']} ← {g['fix_ar']}"
              for g in result['gaps']] or ['- لا فجوات.']
    lines.append(f"Sarab & Sanad — firewall audit {domain}: "
                 f"{result['score']}/100 ({result['grade']})")
    lines += [f"- {g['gap_en']} -> {g['fix_en']}"
              for g in result['gaps']] or ['- No gaps.']
    return '\n'.join(lines)


# ------------------------------------------------------------- install guide
def install_guide(domain='example.com', profile='company'):
    _check_profile(profile)
    if not re.fullmatch(r'[a-z0-9.-]+\.[a-z]{2,}', domain or ''):
        raise ValueError(f'unsafe domain: {domain!r}')
    ar = [
        f'دليل تركيب جدار حماية سراب وسند — {domain}',
        '1. بإذن العميل ونطاق مكتوب: أضيفوا النطاق لحساب Cloudflare '
        'العميل نفسه، لا حسابنا.',
        '2. انقلوا خوادم الأسماء عند المسجل لقيم Cloudflare، '
        'وانتظروا التفعيل قبل أي خطوة أخرى.',
        '3. فعّلوا البروكسي البرتقالي على سجلات الموقع فقط، '
        'واتركوا البريد رمادياً.',
        '4. أخفوا الأصل: غيّروا IP السيرفر بعد التفعيل، واقبلوا '
        'اتصالات Cloudflare فقط على السيرفر.',
        '5. اضبطوا SSL على Full (Strict) وفعّلوا Always Use HTTPS '
        'وHSTS وترويسات الأمان.',
        '6. استوردوا قواعد سراب وسند بوضع المراقبة أسبوعاً كاملاً؛ '
        'راجعوا السجل مع العميل، ثم حوّلوا لوضع الحجب.',
        '7. تحققوا: الموقع يعمل، تسجيل الدخول يعمل، قائمة السماح '
        'تمر، وطلب تجريبي لمسار ممنوع يُحجب ويصل تنبيهه.',
        '8. التراجع الآمن: أوقفوا القواعد أولاً، ثم البروكسي، '
        'وأخيراً خوادم الأسماء؛ لا ترجعوا IP الأصل القديم المكشوف.',
        'صدق: الجدار وصد الإغراق من شبكة Cloudflare؛ دور سراب وسند '
        'التركيب والضبط والمراقبة والاستجابة، لا شبكة عالمية منا.']
    en = [
        f'Sarab & Sanad firewall install guide — {domain}',
        '1. With client consent and written scope: add the domain to '
        "the client's own Cloudflare account, not ours.",
        '2. Move nameservers at the registrar to the Cloudflare '
        'values; wait for activation before anything else.',
        '3. Enable the orange-cloud proxy on website records only; '
        'leave mail records grey.',
        '4. Hide the origin: rotate the server IP after activation '
        'and accept Cloudflare connections only.',
        '5. Set SSL to Full (Strict); enable Always Use HTTPS, HSTS '
        'and security headers.',
        '6. Import Sarab rules in monitor mode for a full week; '
        'review logs with the client, then switch to block mode.',
        '7. Verify: site works, login works, allowlist passes, and a '
        'test request to a forbidden path is blocked and alerted.',
        '8. Safe rollback: disable rules first, then the proxy, then '
        'nameservers; never restore the old exposed origin IP.',
        'Honesty: the wall and flood absorption are Cloudflare '
        'network; Sarab & Sanad install, tune, monitor and respond '
        '-- not a global network of our own.']
    return '\n'.join(ar + [''] + en)


# --------------------------------------------------------------- alert link
_ACTION_SEVERITY = {'block': 'high', 'managed_challenge': 'medium',
                    'challenge': 'medium', 'js_challenge': 'low',
                    'log': 'low', 'allow': 'info', 'skip': 'info'}


def firewall_event_to_alert(event, now=None):
    """One Cloudflare firewall event -> live_defense-shaped alert.

    Client IP is hash-only in evidence. Allowed/logged events stay
    low/info so the client is not spammed; blocks on sensitive paths
    escalate. Returns None for malformed events.
    """
    if not isinstance(event, dict):
        return None
    action = str(event.get('action', '')).lower()
    if action not in _ACTION_SEVERITY:
        return None
    domain = event.get('domain') or event.get('host') or 'client-site'
    path = str(event.get('path') or '/')
    rule = str(event.get('rule') or 'cloudflare')
    sensitive = any(k in path for k in
                    ('login', 'admin', 'auth', 'checkout', '.env',
                     '.git'))
    severity = _ACTION_SEVERITY[action]
    if action == 'block' and sensitive:
        severity = 'critical'
    alert_type = ('firewall_attack' if action == 'block'
                  else 'firewall_probe')
    ip = str(event.get('ip') or '')
    evidence = hashlib.sha256(
        f'{domain}|{action}|{rule}|{path}|'
        f'{hashlib.sha256(ip.encode()).hexdigest() if ip else ""}'
        .encode()).hexdigest()[:16]
    return {'type': alert_type, 'event': 'cloudflare_firewall',
            'action': action, 'severity': severity,
            'repository': domain, 'actor': rule,
            'summary_ar': f'حدث جدار حماية: {action} على {path} '
                          f'(قاعدة {rule})',
            'summary_en': f'Firewall event: {action} on {path} '
                          f'(rule {rule})',
            'evidence_sha256': evidence,
            'at': int(now if now is not None else time.time()),
            'playbook': ld.PLAYBOOKS[alert_type]}


def summarize_events(events, burst_threshold=50, now=None):
    """Aggregate a firewall log window; a block burst escalates."""
    alerts = [a for a in (firewall_event_to_alert(e, now=now)
                          for e in events or []) if a]
    counts = {}
    for alert in alerts:
        counts[alert['action']] = counts.get(alert['action'], 0) + 1
    blocked = counts.get('block', 0)
    burst = None
    if blocked >= burst_threshold:
        burst = {'type': 'firewall_attack',
                 'event': 'cloudflare_firewall', 'action': 'burst',
                 'severity': 'critical',
                 'repository': alerts[0]['repository'],
                 'actor': 'cloudflare',
                 'summary_ar': f'موجة حجب: {blocked} طلباً محجوباً '
                               f'في النافذة — هجوم جارٍ محتمل والجدار '
                               f'يصدّه',
                 'summary_en': f'Block burst: {blocked} requests '
                               f'blocked in window -- likely ongoing '
                               f'attack being absorbed by the wall',
                 'evidence_sha256': hashlib.sha256(
                     json.dumps(counts, sort_keys=True).encode()
                 ).hexdigest()[:16],
                 'at': int(now if now is not None else time.time()),
                 'playbook': ld.PLAYBOOKS['firewall_attack']}
    return {'total': len(alerts), 'counts': counts,
            'alerts': alerts, 'burst_alert': burst}
