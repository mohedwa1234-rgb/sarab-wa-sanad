"""Registered work queue: cheap check, batch of up to five per wake."""
import json, re
from datetime import datetime, timezone
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
QUEUE=ROOT/'work'/'queue.json'; RESULTS=ROOT/'work'/'results'
MAX_BATCH=5; MAX_BATCHES_PER_DAY=6
def load(path=QUEUE):
    d=json.loads(Path(path).read_text())
    if set(d)!={'tasks','meta'} or not isinstance(d['tasks'],list): raise ValueError('queue schema')
    ids=set()
    for t in d['tasks']:
        if set(t)!={'id','title','status','created'} or not re.fullmatch(r'[a-z0-9][a-z0-9-]{2,63}',t['id']) or t['id'] in ids: raise ValueError('task schema')
        if t['status'] not in {'pending','done'} or not (3<=len(t['title'])<=300): raise ValueError('task values')
        ids.add(t['id'])
    return d
def pending(d): return [t for t in d['tasks'] if t['status']=='pending']
def check(path=QUEUE):
    d=load(path); p=pending(d)
    return {'pending':len(p),'batch':[t['id'] for t in p[:MAX_BATCH]]}
def run_batch(path=QUEUE, results=RESULTS, now=None):
    now=now or datetime.now(timezone.utc); today=now.date().isoformat()
    d=load(path); p=pending(d)
    if not p: return {'status':'idle','processed':[]}
    meta=d['meta']
    if meta.get('day')!=today: meta.update(day=today,batches=0)
    if meta.get('batches',0)>=MAX_BATCHES_PER_DAY:
        return {'status':'daily_cap','processed':[],'pending':len(p)}
    batch=p[:MAX_BATCH]; Path(results).mkdir(parents=True,exist_ok=True)
    for t in batch:
        (Path(results)/f"{t['id']}.md").write_text(
            f"# {t['title']}\n\n- Task: `{t['id']}`\n- Registered: {t['created']}\n- Worked: {now.isoformat(timespec='seconds')}\n\n"
            "## Sanad's plan\n1. Verify the opportunity and its rules from the original source.\n"
            "2. Score expected value against effort and deadline; reject in writing if weak.\n"
            "3. Draft the deliverable; no submission, contract, payment or account without the owner's tap.\n\n"
            "## Sarab's note\nWorked in a batch wake; deep review happens at the next deep wake.\n")
        t['status']='done'
    meta['batches']=meta.get('batches',0)+1
    Path(path).write_text(json.dumps(d,ensure_ascii=False,indent=2)+'\n')
    return {'status':'worked','processed':[t['id'] for t in batch],'pending':len(pending(d))}
