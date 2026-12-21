"""Bounded observations from named public sources. No submission routes."""
import json
import re
from datetime import date, datetime
from urllib.error import HTTPError
from urllib.parse import urlsplit
from xml.etree import ElementTree
from .network import read

SOURCES = {
 'Grants.gov': 'https://api.grants.gov/v1/api/search2',
 'Remotive': 'https://remotive.com/api/remote-jobs?category=software-dev&limit=50',
}
# These names still decode historical snapshots. They have no transport URL.
# Never merge them into the runtime request allowlist.
HISTORICAL_ONLY = {
 'Devpost': ('متوقف: عزل القارئ القديم', 'Retired: legacy reader disabled'),
 'Algora': ('معزول: تحويل 301 ثم 404', 'Quarantined: redirect then HTTP 404'),
 'Grants.gov RSS': ('معزول: HTML بدل RSS', 'Quarantined: HTML instead of RSS'),
}
KNOWN_SOURCES = frozenset(SOURCES) | HISTORICAL_ONLY.keys()
CHANNELS = ('contests','grants','maintenance','contract','remote')
RISK = re.compile(r'exploit|vulnerab|pentest|(?:red|attack)\s*team|malware|payload|cve-?|bug\s*bount|zero.?day|ctf|xss|ssrf|bypass|offensive|security|hacking|phishing|defeat|cryptanaly|discrete\s+log|credential|weakness|reverse.engin|intrusion', re.I)
AI = re.compile(r'agentic|\bagents?\b|machine learning|\bai\b|llm|arabic|language model|accessibility',re.I)
ORDINARY = re.compile(r'\b(docs?|documentation|readme|translat\w*|localiz\w*|i18n|accessibility|layout|typography)\b',re.I)
SOFTWARE = re.compile(r'python|javascript|typescript|automation|frontend|back.?end|arabic|localization|developer|software',re.I)


def text(value, size=180):
    if not isinstance(value,str):
        return ''
    return ' '.join(''.join(c for c in value if c.isprintable()).split())[:size]


def link(value, service):
    if not isinstance(value,str) or not 1 <= len(value) <= 320 or any(ord(c)<33 or ord(c)>126 for c in value):
        return ''
    try:
        u=urlsplit(value)
        host=u.hostname or ''
        if u.scheme!='https' or u.netloc!=host or u.query or u.fragment or '%' in u.path or '\\' in u.path:
            return ''
        paths = {'Grants.gov': (('www.grants.gov','grants.gov'), r'/search-results-detail/\d+/?'),
            'Grants.gov RSS': (('www.grants.gov','grants.gov'),r'/search-results-detail/\d+/?'),
            'Remotive': (('remotive.com',),r'/remote-jobs/[A-Za-z0-9/_-]+'),
            'Algora': (('github.com',),r'/[\w.-]+/[\w.-]+/issues/\d+/?')}
        if service=='Devpost':
            valid=bool(re.fullmatch(r'[a-z0-9-]+\.devpost\.com',host) and host!='www.devpost.com' and u.path in ('','/'))
        else:
            hosts,p=paths[service]; valid=host in hosts and re.fullmatch(p,u.path)
        return value if valid else ''
    except (KeyError,ValueError):
        return ''


def deadline(raw):
    if not isinstance(raw,str):
        return None
    for fmt in ('%Y-%m-%d','%m/%d/%Y','%b %d, %Y'):
        try: return datetime.strptime(raw.strip(),fmt).date().isoformat()
        except ValueError: pass
    return None


def listing(source,title,url,kind,due=None, advertised=None):
    title=text(title)
    url=link(url,source)
    if not title or not url or RISK.search(title) or kind not in CHANNELS:
        return None
    return dict(source=source,title=title,url=url,category=kind,deadline=due,
        advertised=text(advertised,72) or None)


def require_rows(rows):
    if not isinstance(rows,list) or len(rows)>1000 or any(not isinstance(x,dict) for x in rows):
        raise ValueError('bad list')
    return rows


def parse(source, raw, day):
    # Legacy parsers remain usable on archived bytes and offline fixtures only.
    found=[]
    if source=='Grants.gov RSS':
        if b'<!' in raw.upper(): raise ValueError('XML declarations other than header forbidden')
        root=ElementTree.fromstring(raw)
        if root.tag!='rss' or root.find('channel') is None: raise ValueError('not RSS')
        rows=root.findall('./channel/item')[:50]
        for x in rows:
            title=x.findtext('title','')
            if AI.search(title):
                # Updates may be closed. Do not treat a headline as an active grant.
                found.append(listing(source,title,x.findtext('link',''),'grants'))
        # Only the authoritative search adapter confirms posted status.
        return [], len(rows)
    d=json.loads(raw)
    if not isinstance(d,dict): raise ValueError('bad feed')
    if source=='Devpost':
        rows=require_rows(d['hackathons'])[:50]
        for x in rows:
            title=text(x.get('title')); themes=x.get('themes')
            labels=' '.join(text(t.get('name')) for t in themes[:10] if isinstance(t,dict)) if isinstance(themes,list) else ''
            raw_due=x.get('submission_period_dates')
            due=deadline(re.split(r'\s+[–—-]\s+',raw_due)[-1]) if isinstance(raw_due,str) else None
            if x.get('open_state')=='open' and x.get('invite_only') is False and not RISK.search(title+' '+labels) and AI.search(title+' '+labels):
                # total pool is not payable amount for one applicant, don't rank it as such.
                prize=text(x.get('prize_amount'),40)
                if not re.fullmatch(r'(?:[A-Z]{3}\s*)?[$€£]?\s*[\d,. ]{1,28}(?:\s*[A-Z]{3})?',prize): prize=None
                found.append(listing(source,title,x.get('url'),'contests',due,prize))
    elif source=='Grants.gov':
        if d.get('errorcode') not in (0,'0'): raise ValueError('failed API')
        rows=require_rows(d['data']['oppHits'])[:25]
        for x in rows:
            id_=str(x.get('id','')); title=text(x.get('title'))
            if id_.isdigit() and x.get('oppStatus')=='posted' and AI.search(title):
                found.append(listing(source,title,f'https://www.grants.gov/search-results-detail/{id_}',
                    'grants',deadline(x.get('closeDate'))))
    elif source=='Algora':
        rows=require_rows(d['items'])[:15]
        for x in rows:
            issue=x.get('issue'); issue=issue if isinstance(issue,dict) else {}
            title=text(issue.get('title')); body=text(issue.get('body'),10000)
            if (x.get('status')=='active' and issue.get('state')=='open' and issue.get('locked') is False
                    and ORDINARY.search(title) and not RISK.search(title+' '+body)):
                # Provider sample is integer; units and payout rules require owner review.
                found.append(listing(source,title,issue.get('html_url'),'maintenance'))
    elif source=='Remotive':
        rows=require_rows(d['jobs'])[:50]
        for x in rows:
            title=text(x.get('title')); descr=text(x.get('description'),8192)
            if SOFTWARE.search(title) and not RISK.search(title+' '+descr):
                kind='contract' if x.get('job_type') in ('contract','freelance') else 'remote'
                found.append(listing(source,title,x.get('url'),kind))
    else: raise ValueError('unknown source')
    return [x for x in found if x and (not x['deadline'] or date.fromisoformat(x['deadline'])>=day)],len(rows)


def discover(day, offline=False, transport=read, selected=None):
    candidates={}; statuses={}
    for source, url in SOURCES.items():
        if selected is not None and source not in selected: continue
        if offline:
            statuses[source]={'status':'offline','examined':0,'qualified':0}; continue
        body={'rows':25,'keyword':'artificial intelligence','oppStatuses':'posted'} if source=='Grants.gov' else None
        try:
            raw=transport(url,allowed=frozenset(SOURCES.values()),body=body,limit=1_500_000,timeout=6)
            results,examined=parse(source, raw, day)
            statuses[source]={'status':'ok','examined':examined,'qualified':len(results)}
            candidates.update((row['url'],row) for row in results)
        except Exception as exc:
            statuses[source]={'status':'failed','examined':0,'qualified':0,
                'reason': (f'HTTP {exc.code}' if isinstance(exc, HTTPError) and 100 <= exc.code <= 599 else 'fetch_or_format')}
    return list(candidates.values())[:45],statuses
