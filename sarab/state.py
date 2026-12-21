import fcntl
import json
import os
import re
import tempfile
from contextlib import contextmanager
from datetime import date, datetime
from pathlib import Path
from . import radar, world

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_STORE = ROOT/'public'
STATE_FILE = 'snapshot.json'
PUBLIC_FILES = ('index.html','style.css','snapshot.json','.nojekyll')
VERSION = 1
MAX_RUNS = 180
MAX_PULSES = 768
MAX_SEEN = 1000
MAX_EPISODES = 24
MODES = {'deterministic','gemini_assisted','gemini_partial','mind_assisted','mind_partial'}
VAR_MAX = 2_000_000


def fresh():
    return {'version':VERSION,'start':None,'updated':None,'total':0,'episodes':[],
        'runs':[],'pulses':[],'seen':{},'feed':{},'checked':{},'listings':[],
        'totals':{'examined':0,'sweeps':0,'qualified':0,'new':0,'pulses':0}}


def iso_day(x):
    return isinstance(x,str) and date.fromisoformat(x).isoformat()==x


def slot_key(x):
    return isinstance(x,str) and bool(re.fullmatch(r'\d{4}-\d{2}-\d{2}/(?:morning|evening)',x)) and iso_day(x[:10])


def integer(n,low=0,up=10**10):
    return type(n) is int and low<=n<=up


def stamp(s):
    return isinstance(s,str) and len(s)<=35 and datetime.fromisoformat(s).utcoffset() is not None


def canon_state(d):
    """Allowlisted public snapshot. Reconstruct fiction from safe indices."""
    if set(d)!=set(fresh()) or d['version']!=VERSION or not integer(d['total'],0,999999): raise ValueError('state schema')
    if set(d['totals'])!=set(fresh()['totals']) or not all(integer(x) for x in d['totals'].values()): raise ValueError('totals')
    if not all(isinstance(d[k],list) for k in ('episodes','runs','pulses','listings')): raise ValueError('list types')
    if len(d['episodes'])>MAX_EPISODES or len(d['runs'])>MAX_RUNS or len(d['pulses'])>MAX_PULSES or len(d['seen'])>MAX_SEEN or len(d['listings'])>45: raise ValueError('list limits')
    if not d['runs'] and not d['pulses']:
        if d!=fresh(): raise ValueError('nonempty baseline')
        return fresh()
    if not iso_day(d['start']) or not stamp(d['updated']): raise ValueError('times')
    out=fresh(); out.update({k:d[k] for k in ('start','updated','total','totals','seen','pulses','feed','checked')})
    if not isinstance(d['seen'],dict) or not all(re.fullmatch(r'[a-f0-9]{64}', k) and iso_day(v) for k,v in d['seen'].items()): raise ValueError('dedupe schema')
    if not isinstance(d['feed'],dict) or not set(d['feed']) <= radar.KNOWN_SOURCES: raise ValueError('feed schema')
    def source_status(s):
        if not {'status','examined','qualified'}<=set(s)<= {'status','examined','qualified','reason'} or s['status'] not in {'ok','failed','offline'} or not integer(s['examined'],0,50) or not integer(s['qualified'],0,s['examined']):
            raise ValueError('source')
        if 'reason' in s and (s['status']!='failed' or not re.fullmatch(r'HTTP \d{3}|fetch_or_format',s['reason'])):
            raise ValueError('source reason')
        if s['status']!='ok' and (s['examined'] or s['qualified']): raise ValueError('source counts')
    if set(d['checked']) != set(d['feed']) or not all(stamp(v) for v in d['checked'].values()): raise ValueError('source timestamps')
    for v in d['feed'].values(): source_status(v)
    last_pulse=''
    for e in d['pulses']:
        if set(e)!={'id','day','sources','new'} or not re.fullmatch(r'\d{4}-\d{2}-\d{2}T\d{2}',e['id']) or e['id']<=last_pulse or not iso_day(e['day']) or not integer(e['new'],0,50) or not set(e['sources'])<=radar.KNOWN_SOURCES:
            raise ValueError('pulse')
        datetime.fromisoformat(e['id']); last_pulse=e['id']
        for v in e['sources'].values(): source_status(v)
    seen=set(); verdicts={'selected','selected:groq','selected:gemini','disabled_or_review_expired','unavailable_or_invalid','deterministic_only'}
    for r in d['runs']:
        if set(r)!= {'id','n','utc','sources','critique','story','mode'} or not slot_key(r['id']) or r['id'] in seen or r['id'][:10]<d['start']:
            raise ValueError('run')
        if (not integer(r['n'],1,999999) or not stamp(r['utc']) or not set(r['sources'])<=radar.KNOWN_SOURCES
                or r['mode'] not in MODES or r['critique'] not in verdicts or r['story'] not in verdicts):
            raise ValueError('run provenance')
        for s in r['sources'].values(): source_status(s)
        seen.add(r['id']); out['runs'].append(r)
    if [r['n'] for r in out['runs']]!=list(range(out['total']-len(out['runs'])+1,out['total']+1)):
        raise ValueError('run order')
    expected=out['runs'][-MAX_EPISODES:]
    if len(d['episodes'])!=len(expected): raise ValueError('episode count')
    for e,r in zip(d['episodes'],expected):
        if set(e)!={'id','n','mode','choices'} or (e['id'],e['n'],e['mode'])!=(r['id'],r['n'],r['mode']) or set(e['choices'])!=set(world.fallback(0)):
            raise ValueError('episode link')
        world.episode(e['id'],e['n'],e['choices'],e['mode']); out['episodes'].append(e)
    urls=set()
    for row in d['listings']:
        if set(row)!={'source','title','url','category','deadline','advertised'}: raise ValueError('listing schema')
        if row['source'] not in radar.KNOWN_SOURCES or d['feed'].get(row['source'],{}).get('status')!='ok' or row['url'] in urls:
            raise ValueError('listing provenance')
        ad=row['advertised']
        if ad is not None and (row['source']!='Devpost' or not re.fullmatch(r'(?:[A-Z]{3}\s*)?[$€£]?\s*[\d,. ]{1,28}(?:\s*[A-Z]{3})?',ad)):
            raise ValueError('listing amount')
        if row['deadline'] is not None and not iso_day(row['deadline']): raise ValueError('listing deadline')
        if radar.listing(row['source'],row['title'],row['url'],row['category'],row['deadline'],ad)!=row: raise ValueError('listing values')
        urls.add(row['url']); out['listings'].append(row)
    return out


def decode(data):
    if len(data)>VAR_MAX: raise ValueError('snapshot capacity')
    return canon_state(json.loads(data))


def load(store):
    path=store/STATE_FILE
    if not path.exists(): return fresh()
    with path.open('rb') as f:
        return decode(f.read(VAR_MAX+1))


def write(path, data):
    path.parent.mkdir(parents=True,exist_ok=True)
    raw=data.encode() if isinstance(data,str) else data
    with tempfile.NamedTemporaryFile(dir=path.parent,delete=False) as f:
        temp=Path(f.name)
        try:
            f.write(raw); f.flush(); os.fsync(f.fileno()); os.chmod(temp,0o644); os.replace(temp,path)
        finally:
            if temp.exists(): temp.unlink()


@contextmanager
def locked(store):
    store.mkdir(parents=True,exist_ok=True)
    lock=store.parent/f'.{store.name}.sarab.lock'
    with lock.open('a') as f:
        fcntl.flock(f,fcntl.LOCK_EX)
        yield


def latest(d):
    if not d['episodes']: return None
    e=d['episodes'][-1]
    return world.episode(e['id'],e['n'],e['choices'],e['mode'])
