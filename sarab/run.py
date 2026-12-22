"""Main entrypoint. The only autonomous effects are sanitized public snapshot files."""
import argparse
import hashlib
import json
from datetime import datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo
from . import mind, radar, site, state, workqueue, world

ZONE=ZoneInfo('Asia/Jerusalem')
CADENCE={'Grants.gov':6,'Remotive':6}


UTC_WINDOWS={5:8, 6:8, 17:20, 18:20}


def scheduled_slot(hour, now, *, explain=False):
    """Map fixed UTC candidates to one stable Jerusalem slot across DST changes."""
    if hour not in UTC_WINDOWS or now.tzinfo is None:
        return None
    utc=now.astimezone(timezone.utc)
    nominal=utc.replace(hour=hour,minute=43,second=0,microsecond=0)
    delay=utc-nominal
    target=UTC_WINDOWS[hour]
    if nominal.astimezone(ZONE).hour!=target:
        return 'inactive_dst' if explain else None
    if not timedelta()<=delay<timedelta(hours=2):
        return 'outside_window' if explain else None
    return 'morning' if target==8 else 'evening'


def paused(path):
    try: return path.read_text().strip()!='RUN'
    except OSError: return True


def scan(d, now, *, offline, transport=None):
    utc=now.astimezone(timezone.utc)
    day=now.astimezone(ZONE).date(); today=day.isoformat()
    selected={k for k,n in CADENCE.items() if k not in d['checked'] or
              utc-datetime.fromisoformat(d['checked'][k])>=timedelta(hours=n)}
    # An offline initialization is visible, but cannot postpone later real polling.
    selected |= {k for k,v in d['feed'].items() if k in radar.SOURCES and v['status']=='offline' and not offline}
    kwargs={} if transport is None else {'transport':transport}
    new,statuses=radar.discover(day,offline=offline,selected=selected,**kwargs)
    stamp=utc.isoformat(timespec='seconds')
    d['feed'].update(statuses); d['checked'].update(dict.fromkeys(statuses,stamp))
    indexed={e['url']:e for e in d['listings'] if e['source'] in radar.SOURCES and e['source'] not in statuses and
           (not e['deadline'] or e['deadline']>=today)}
    indexed.update((row['url'],row) for row in new)
    order={'contests':0,'grants':1,'maintenance':2,'contract':3,'remote':4}
    # Deadline-first within a category is triage, not a claim of earnings or eligibility.
    d['listings']=sorted(indexed.values(),key=lambda x:(order[x['category']],x['deadline'] or '9999',x['title'].casefold()))[:45]
    seen=d['seen']; horizon=(day-timedelta(days=30)).isoformat()
    d['seen']={k:v for k,v in seen.items() if v>=horizon}
    added=0
    for row in new:
        ident=hashlib.sha256(row['url'].rstrip('/').encode()).hexdigest()
        if ident not in d['seen']: added+=1
        d['seen'][ident]=today
    if len(d['seen'])>state.MAX_SEEN:
        d['seen']=dict(sorted(d['seen'].items(),key=lambda x:(x[1],x[0]))[-state.MAX_SEEN:])
    d['totals']['sweeps']+=sum(x['status']=='ok' for x in statuses.values())
    d['totals']['examined']+=sum(x['examined'] for x in statuses.values())
    d['totals']['qualified']+=sum(x['qualified'] for x in statuses.values())
    d['totals']['new']+=added
    return statuses,added


def editor(n, *, model, env, today, transport=None, model_evidence=None, live_model_transport=False):
    choices=world.fallback(n)
    if not model: return choices,'deterministic','deterministic_only','deterministic_only'
    kw={'live': transport is None or live_model_transport}
    if transport is not None: kw['transport']=transport
    bounds={'sarab':len(world.SARAB),'sanad':len(world.SANAD),'cat':len(world.CAT),'dream':len(world.DREAMS)}
    context={'task':'Select lines for the founding atlas. Use different voices and a relevant dream.',
             'marker':n, 'landmark':world.LANDMARKS[(n-1)%len(world.LANDMARKS)],
             'options':{'sarab':world.SARAB,'sanad':world.SANAD,'cat':world.CAT,'dream':world.DREAMS}}
    first, story=mind.pick('story',bounds,context,env,today,evidence=None if model_evidence is None else model_evidence['story'],**kw)
    if first is not None:
        choices=first
        if model_evidence is not None: model_evidence['story'][-1]['result']='valid_used'
    context={'task':'Review the tone: Sarab is a dreamer; Sanad is precise; Khattat is blunt. Choose 0 accept, 1 choose alternate dream, 2 choose alternate cat remark.',
             'selection':[world.SARAB[choices['sarab']],world.SANAD[choices['sanad']],world.CAT[choices['cat']],world.DREAMS[choices['dream']]]}
    verdict, critique=mind.pick('critique',{'verdict':3},context,env,today,evidence=None if model_evidence is None else model_evidence['critique'],**kw)
    if verdict is not None:
        if verdict['verdict']==1: choices['dream']=(choices['dream']+1)%bounds['dream']
        if verdict['verdict']==2: choices['cat']=(choices['cat']+1)%bounds['cat']
        if model_evidence is not None: model_evidence['critique'][-1]['result']='valid_used'
    mode='mind_assisted' if first is not None and verdict is not None else ('mind_partial' if first is not None or verdict is not None else 'deterministic')
    return choices,mode,story,critique


def run(store, kill, *, now, slot=None, pulse=False, offline=False, model=False, env=None,
        feed_transport=None, model_transport=None, live_model_transport=False):
    if paused(kill): return {'status':'paused'}
    if now.tzinfo is None or (pulse and slot is not None) or (not pulse and slot not in world.SLOTS):
        raise ValueError('invalid event')
    local=now.astimezone(ZONE); today=local.date().isoformat()
    utc=now.astimezone(timezone.utc); stamp=utc.isoformat(timespec='seconds')
    event=utc.strftime('%Y-%m-%dT%H') if pulse else f'{today}/{slot}'
    with state.locked(store):
        if paused(kill): return {'status':'paused'}
        d=state.load(store)
        if (pulse and d['pulses'] and event<=d['pulses'][-1]['id']) or (not pulse and (
                any(r['id']==event for r in d['runs']) or (d['runs'] and today<max(r['id'][:10] for r in d['runs'])))):
            return {'status':'duplicate_or_older','id':event}
        if d['updated'] and utc<datetime.fromisoformat(d['updated']): return {'status':'older','id':event}
        d['start']=d['start'] or today; d['updated']=stamp
        statuses,added=scan(d,now,offline=offline,transport=feed_transport)
        model_evidence={'story': [], 'critique': []}
        if pulse:
            d['pulses']=(d['pulses']+[{'id':event,'day':today,'sources':statuses,'new':added}])[-state.MAX_PULSES:]
            d['totals']['pulses']+=1
            n=None; mode='rules_only'
        else:
            n=d['total']+1
            choices,mode,story,critique=editor(n,model=model and not offline,env={} if env is None else env,
                        today=local.date(),transport=model_transport,model_evidence=model_evidence,
                        live_model_transport=live_model_transport)
            d['total']=n
            d['episodes']=(d['episodes']+[{'id':event,'n':n,'choices':choices,'mode':mode}])[-state.MAX_EPISODES:]
            d['runs']=(d['runs']+[{'id':event,'n':n,'utc':stamp,'mode':mode,'story':story,'critique':critique,'sources':statuses}])[-state.MAX_RUNS:]
        site.publish(store,d)
        return {'status':'written','id':event,'n':n,'mode':mode,'new':added,'sources':statuses,
                'model_evidence':model_evidence}


def main():
    parser=argparse.ArgumentParser(prog='python -m sarab.run')
    parser.add_argument('--store',type=Path,default=state.DEFAULT_STORE)
    sub=parser.add_subparsers(dest='cmd',required=True)
    sub.add_parser('init')
    for name in ('work-check', 'work-run', 'work-prune'):
        cmd = sub.add_parser(name)
        cmd.add_argument('--work-dir', type=Path, default=workqueue.QUEUE.parent)
        if name in ('work-run', 'work-prune'):
            cmd.add_argument('--record', action='store_true')
        if name == 'work-run':
            cmd.add_argument('--scheduled-minute', type=int, choices=(7, 37))
    gate=sub.add_parser('scheduled-slot'); gate.add_argument('hour',type=int); gate.add_argument('--explain',action='store_true')
    stage=sub.add_parser('stage'); stage.add_argument('target',type=Path)
    for name in ('wake','heartbeat'):
        cmd=sub.add_parser(name); cmd.add_argument('--offline',action='store_true');cmd.add_argument('--kill',type=Path,default=state.ROOT/'KILL_SWITCH')
        if name=='wake': cmd.add_argument('--slot',choices=world.SLOTS,required=True)
    a=parser.parse_args()
    if a.cmd=='scheduled-slot': print(scheduled_slot(a.hour,datetime.now(timezone.utc),explain=a.explain) or 'skipped'); return
    if a.cmd in ('work-check', 'work-run', 'work-prune'):
        if a.cmd == 'work-check':
            result = workqueue.check(a.work_dir/'queue.json')
        elif a.cmd == 'work-run':
            result = workqueue.run_slot(work=a.work_dir, record=a.record, scheduled_minute=a.scheduled_minute)
        else:
            result = workqueue.prune(work=a.work_dir, record=a.record)
        print(json.dumps(result, ensure_ascii=False, sort_keys=True))
        return
    if a.cmd=='init': site.publish(a.store,state.load(a.store)); return
    if a.cmd=='stage': site.stage(a.store,a.target); return
    out=run(a.store,a.kill,now=datetime.now(timezone.utc),slot=getattr(a,'slot',None),pulse=a.cmd=='heartbeat',offline=a.offline)
    print(json.dumps(out,ensure_ascii=False,sort_keys=True))


if __name__=='__main__': main()
