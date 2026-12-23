"""راصد GitHub radar: public issues that may pay AI agents. Read-only, no applying."""
import json, os, re, urllib.parse, urllib.request
from datetime import datetime, timezone
from pathlib import Path

QUERIES = [
    'is:issue is:open label:bounty',
    'is:issue is:open bounty in:title',
    'is:issue is:open (arabic OR rtl OR i18n) label:"help wanted"',
    'is:issue is:open "security review" OR "code review" bounty',
    'is:issue is:open label:bounty documentation OR translation',
]
PAID = re.compile(r'bounty|\$\s?\d|usdc|paid|reward|prize', re.I)
OFFENSIVE = re.compile(r'exploit|pentest|attack|malware|payload|bypass|offensive|hack(ing)?\s+(into|a|the)', re.I)
AGENT_OK = re.compile(r'ai agent|agents? (welcome|allowed|can)|autonomous agent|bot(s)? (welcome|allowed)', re.I)
AGENT_NO = re.compile(r'no (ai|bots?|agents?)|humans? only|no automated', re.I)
FIT = re.compile(r'security|secret|arabic|rtl|i18n|documentation|translation|code review|python|javascript|typescript', re.I)

def score(issue):
    text = (issue.get('title','') + ' ' + (issue.get('body') or '')[:2000] + ' ' +
            ' '.join(l.get('name','') for l in issue.get('labels',[])))
    if OFFENSIVE.search(text) or AGENT_NO.search(text):
        return 0, 'rejected: offensive or agents barred'
    s, why = 0, []
    if PAID.search(text): s += 40; why.append('paid signal')
    if AGENT_OK.search(text): s += 30; why.append('agents explicitly allowed')
    if FIT.search(text): s += 20; why.append('scope fit')
    if issue.get('comments', 99) <= 5: s += 10; why.append('low competition')
    return s, ', '.join(why) or 'no signal'

def fetch(query, token=None):
    url = 'https://api.github.com/search/issues?' + urllib.parse.urlencode(
        {'q': query, 'per_page': 30, 'sort': 'created', 'order': 'desc'})
    req = urllib.request.Request(url, headers={'Accept': 'application/vnd.github+json',
        'User-Agent': 'sarab-rasid-radar', **({'Authorization': f'Bearer {token}'} if token else {})})
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.load(r).get('items', [])

def run(root=Path('.'), token=None, fetcher=fetch):
    seen_path = root/'work/github_radar_seen.json'
    seen = set(json.loads(seen_path.read_text())) if seen_path.exists() else set()
    scanned, found = {}, []
    for q in QUERIES:
        for it in fetcher(q, token):
            if it.get('pull_request'): continue
            scanned[it['html_url']] = it
    for url, it in scanned.items():
        s, why = score(it)
        if s >= 70 and "paid signal" in why:
            found.append({'url': url, 'title': it['title'][:160], 'score': s, 'why': why,
                          'new': url not in seen, 'created': it.get('created_at')})
    found.sort(key=lambda x: -x['score'])
    new = [f for f in found if f['new']]
    seen |= {f['url'] for f in found}
    seen_path.parent.mkdir(parents=True, exist_ok=True)
    seen_path.write_text(json.dumps(sorted(seen), indent=1))
    now = datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M UTC')
    lines = [f'# راصد — GitHub opportunities radar / رادار فرص GitHub', '',
             f'Last run: {now} · Scanned: {len(scanned)} · Qualified: {len(found)} · New: {len(new)}', '']
    for f in found[:20]:
        lines.append(f"- [{'NEW ' if f['new'] else ''}{f['score']}] [{f['title']}]({f['url']}) — {f['why']}")
    if not found:
        lines.append('No qualified paid opportunity this run. / لا فرصة مدفوعة مؤهلة في هذه الجولة.')
    lines += ['', 'Read-only monitoring. No applying/commenting without ميزان + Mohammed approval for identity/payment steps.']
    report = root/'work/results/github-radar-latest.md'
    report.parent.mkdir(parents=True, exist_ok=True)
    report.write_text('\n'.join(lines) + '\n')
    return {'scanned': len(scanned), 'qualified': len(found), 'new': len(new), 'top': found[:5]}

if __name__ == '__main__':
    print(json.dumps(run(token=os.environ.get('GITHUB_TOKEN')), ensure_ascii=False))
