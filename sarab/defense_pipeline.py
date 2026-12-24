"""One wired pipeline over every defensive layer.

Audit finding (2026-12-24): each layer worked alone, but nothing
connected them -- a client event had no single entry point that
produced alerts, an intruder record, an isolation decision and a
sealed bilingual report. This module is that entry point. It runs
locally end to end; what still needs the client is only the feeds:
their GitHub webhook, their Cloudflare log export, planted decoys,
and written approval for isolation grades.
"""
import json
import sys
import time

from . import deception_defense as dd
from . import firewall as fw
from . import instant_scan as iscan
from . import live_defense as ld

_SEVERITY_RANK = {'info': 0, 'low': 1, 'medium': 2, 'high': 3,
                  'critical': 4}


def run_pipeline(bundle, now=None):
    """bundle keys (all optional):
    github_events: [(event_name, payload)], diff_files: [(path, text)],
    firewall_events: [event], decoy_events: [{path, ip}],
    canary_registry, decoy_registry, approved_isolation_grades,
    installed_layers, client.
    Returns alerts, intruder log, isolation decision, layer audit,
    scan result and a bilingual report. Defensive only."""
    bundle = bundle or {}
    now = int(now if now is not None else time.time())
    alerts = []

    scan = None
    if bundle.get('diff_files'):
        scan = iscan.scan_files(bundle['diff_files'])
        if scan['verdict'] == 'FAIL':
            alerts.append({
                'type': 'secret_in_diff', 'event': 'instant_scan',
                'action': 'blocked', 'severity': 'critical',
                'repository': bundle.get('client', 'client'),
                'actor': None,
                'summary_ar': f"فحص لحظي أوقف {len(scan['findings'])} "
                              'نتيجة خطرة قبل الدمج',
                'summary_en': f"Instant scan blocked "
                              f"{len(scan['findings'])} dangerous "
                              'finding(s) before merge',
                'evidence_sha256': ld._evidence_hash(
                    json.dumps(scan['findings'], sort_keys=True,
                               default=str)),
                'at': now, 'playbook': ld.PLAYBOOKS['secret_exposed']})

    for event_name, payload in bundle.get('github_events') or []:
        alerts += ld.process_event(
            event_name, payload,
            registry=bundle.get('canary_registry') or (), now=now)

    fw_summary = fw.summarize_events(
        bundle.get('firewall_events') or [], now=now)
    alerts += fw_summary['alerts']
    if fw_summary['burst_alert']:
        alerts.append(fw_summary['burst_alert'])

    decoy_alerts = dd.detect_decoy_touch(
        bundle.get('decoy_events') or [],
        bundle.get('decoy_registry') or [], now=now)
    alerts += decoy_alerts

    # Intruder evidence: every decoy touch and blocked sensitive
    # firewall event with an IP becomes a sealed record.
    log = []
    for event in bundle.get('decoy_events') or []:
        if event.get('ip'):
            dd.record_intruder(log, event['ip'],
                               event.get('path', '/'),
                               note='decoy touch', now=now)
    for event in bundle.get('firewall_events') or []:
        if event.get('ip') and str(event.get('action', '')).lower() \
                == 'block':
            dd.record_intruder(log, event['ip'],
                               event.get('path', '/'),
                               note='firewall block', now=now)

    # Isolation decision from worst severity, honouring approvals.
    worst = max((_SEVERITY_RANK.get(a.get('severity'), 0)
                 for a in alerts), default=0)
    grade = 3 if worst >= 4 else 2 if worst >= 3 else \
        1 if worst >= 2 else 0
    isolation = dd.isolation_plan(
        grade, approved_grades=bundle.get(
            'approved_isolation_grades') or ()) if grade else {
        'grade': 0, 'allowed': True,
        'name_ar': 'لا عزل مطلوب', 'name_en': 'No isolation needed'}

    layers = dd.audit_layers(bundle.get('installed_layers') or ())
    sealed, prev = [], ''
    for alert in alerts:
        record = ld.seal_evidence(alert, prev_hash=prev)
        sealed.append(record)
        prev = record.get('seal') or record.get('hash') or prev

    report_ar = [f"سراب وسند — تقرير دفاع {bundle.get('client', '')}: "
                 f"{len(alerts)} تنبيهاً، أسوأ خطورة "
                 f"{max((a.get('severity') for a in alerts), default='لا شيء')}، "
                 f"عزل درجة {grade} "
                 f"({'مسموح' if isolation.get('allowed') else 'ينتظر موافقة العميل'})، "
                 f"جدران قائمة {layers['score']}/{layers['max']}، "
                 f"سجل مخترق {len(log)} قيداً مختوماً."]
    report_en = [f"Sarab & Sanad -- defense report "
                 f"{bundle.get('client', '')}: {len(alerts)} alert(s), "
                 f"isolation grade {grade} "
                 f"({'allowed' if isolation.get('allowed') else 'awaiting client approval'}), "
                 f"walls standing {layers['score']}/{layers['max']}, "
                 f"{len(log)} sealed intruder record(s)."]
    return {'alerts': alerts, 'scan': scan, 'intruder_log': log,
            'intruder_chain_ok': dd.verify_intruder_log(log)['ok'],
            'isolation': isolation, 'layers': layers,
            'sealed_alerts': sealed,
            'report_ar': '\n'.join(report_ar),
            'report_en': '\n'.join(report_en), 'at': now}


def main(argv=None):
    """CLI: read a JSON bundle from a file path or stdin, print the
    bilingual report and counts. Exit 2 when a critical alert fired."""
    argv = argv if argv is not None else sys.argv[1:]
    raw = open(argv[0]).read() if argv else sys.stdin.read()
    result = run_pipeline(json.loads(raw))
    print(result['report_ar'])
    print(result['report_en'])
    critical = any(a.get('severity') == 'critical'
                   for a in result['alerts'])
    return 2 if critical else 0


if __name__ == '__main__':
    raise SystemExit(main())
