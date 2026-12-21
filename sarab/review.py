"""Local only, never called by GitHub Actions or Render. No send/publish path."""
import argparse
import json
import os
import re
import stat
import tempfile
from datetime import date, datetime, timedelta
from decimal import Decimal, InvalidOperation
from pathlib import Path
from . import radar, state
from .run import ZONE

PRODUCTS=(
 ('MemoryWard','https://mohedwa1234-rgb.github.io/memory-ward/',
  'شو لو خطأ صغير بذاكرة وكيلك صار تعليمات ثابتة؟ على منارة الحروف، سند يقارن اللي كان موجود باللي تغيّر. MemoryWard طريقة لتبدأ تفحص سلامة ذاكرة وكيلك.',
  'What if one bad memory turned into standing instructions? At the lighthouse, Sanad compares what was there with what changed. MemoryWard is a starting point for checking agent-memory integrity.'),
 ('أثر / ATHAR','https://t.me/AtharFamilyBot',
  'أشياء العيلة الصغيرة بتضيع لو ما تركنا إلها مكان. سراب جمع أسماء القوارب في دفتر، وفكرة أثر بتبدأ من سؤال قريب: شو بتحب تخلّي محفوظ؟',
  'Small family details get lost if they have nowhere to go. Sarab keeps boat names in a notebook. ATHAR starts from a related question: what would you want to preserve?'),
 ('Agent Integrity Gate','https://mohedwa1234-rgb.github.io/agent-integrity-gate-site/',
  'على باب المنارة سند ما بسأل مين حكى «تم»، بسأل وين سجلّ المراجعة. Agent Integrity Gate يركّز على وجود دليل موقّع على الدمج.',
  'At the lighthouse door, Sanad asks where the review record is. Agent Integrity Gate focuses on signed merge evidence.'),
)
PLAN=(
 ('Days 1–7','Check 30 feed rows, verify 3 candidates, prepare 1 review-ready application and 1 product sample. Establish baseline.'),
 ('Days 8–14','Check 40 rows, verify 4 candidates, prepare 2 review-ready applications; ask owner to review the product sample and 1 promotional draft.'),
 ('Days 15–21','Check 40 rows, verify 4 candidates, prepare 2 review-ready applications; if owner chooses to publish, log 1 product or promotion with evidence.'),
 ('Days 22–30','Check 50 rows, verify 5 candidates, prepare 2 review-ready applications; review real replies, payouts and effort, then narrow the shortlist.'),
)
OWNER_KINDS={'income','interest','product_published','promotion_published'}


def private_dir(target):
    p=target.expanduser().resolve()
    if p.is_relative_to(state.ROOT) or state.ROOT.is_relative_to(p):
        raise ValueError('review location must be a separate private directory outside the checkout')
    p.mkdir(parents=True,exist_ok=True,mode=0o700)
    st=p.stat()
    if st.st_uid!=os.getuid() or stat.S_IMODE(st.st_mode)&0o077:
        raise ValueError('review directory must be owned by you and mode 0700')
    return p


def local_write(p,text):
    tmp=None
    try:
        with tempfile.NamedTemporaryFile(dir=p.parent,delete=False,mode='w',encoding='utf8') as f:
            tmp=Path(f.name); f.write(text)
        os.replace(tmp,p)
    finally:
        if tmp and tmp.exists(): tmp.unlink()


def load_local(p,default):
    if not p.exists(): return default
    if p.is_symlink() or p.stat().st_mode&0o077 or p.stat().st_size>1_000_000: raise ValueError('private input mode or size')
    return json.loads(p.read_bytes())


def decimal(v):
    if isinstance(v,bool) or not isinstance(v,(str,int,float)) or len(str(v))>24: raise ValueError('amount')
    try: x=Decimal(str(v))
    except InvalidOperation as exc: raise ValueError('amount') from exc
    if not x.is_finite() or abs(x)>Decimal('1000000000') or x.as_tuple().exponent < -8: raise ValueError('amount')
    return x


def currency(x):
    if not isinstance(x,str) or not re.fullmatch(r'[A-Z]{3}',x): raise ValueError('currency')
    return x


def evidence(x):
    if not isinstance(x,str) or not 3<=len(x.strip())<=300 or any(not c.isprintable() for c in x):
        raise ValueError('explicit owner evidence reference required')
    return x.strip()


def estimate(row, config, today):
    try:
        if not isinstance(config,dict) or config.get('eligibility_verified') is not True or config.get('immediately_actionable') is not True: return None
        evidence(config['evidence']); due=date.fromisoformat(config['verified_deadline']); cc=currency(config['currency']);
        award,prob,hours=[decimal(config[k]) for k in ('eligible_award','probability','hours')]
        if not(today<=due and award>0 and 0<prob<=1 and hours>0): return None
        return cc,(award*prob/hours),due
    except (KeyError,TypeError,ValueError):
        return None


def agent_rule(item):
    kind=item.get('agent_eligibility')
    if kind not in ('expressly allowed','prohibited'): return 'unknown; check official rules'
    try: return f'{kind} (owner evidence: {evidence(item["agent_rule_evidence"])})'
    except (KeyError,TypeError,ValueError): return 'unknown; check official rules'


def rank(rows, estimates, day):
    verified=[]; pending=[]
    for r in rows:
        s=estimate(r,estimates.get(r['url']),day)
        if s: verified.append((s,r))
        else: pending.append(r)
    # Orders separately per currency. No FX guessing or choosing silently across currencies.
    verified.sort(key=lambda x:(x[0][0],-x[0][1],x[0][2],x[1]['title']))
    return verified,pending


def owner_ledger(events):
    if not isinstance(events,list) or len(events)>3000: raise ValueError('owner ledger')
    ids=set(); out=[]
    for event in events:
        if not isinstance(event,dict) or set(event)-{'id','kind','day','verified','evidence','amount','currency'}: raise ValueError('event schema')
        ident=evidence(event['id']); ev=evidence(event['evidence']); kind=event['kind']
        if ident in ids or event['verified'] is not True or kind not in OWNER_KINDS or not state.iso_day(event['day']):
            raise ValueError('event is duplicate, unverified or malformed')
        ids.add(ident); row={'id':ident,'kind':kind,'day':event['day'],'evidence':ev}
        if kind=='income':
            amount=decimal(event['amount']); cc=currency(event['currency']);
            if amount<=0: raise ValueError('income must be a confirmed positive receipt')
            row.update(amount=amount,currency=cc)
        elif 'amount' in event or 'currency' in event: raise ValueError('nonpayment has amount')
        out.append(row)
    return out


def summary(events):
    counts={k:0 for k in OWNER_KINDS}; income={}
    for e in events:
        counts[e['kind']]+=1
        if e['kind']=='income': income[e['currency']]=income.get(e['currency'],Decimal(0))+e['amount']
    return counts,income


def report(store, dest, today, *, observed=None):
    intended=dest.expanduser().resolve(); public=store.resolve()
    if intended.is_relative_to(public) or public.is_relative_to(intended):
        raise ValueError('review directory and public store must not overlap')
    p=private_dir(dest); d=state.load(store) if observed is None else state.canon_state(observed)
    estimates=load_local(p/'estimates.json',{})
    if not isinstance(estimates,dict): raise ValueError('estimates schema')
    events=owner_ledger(load_local(p/'owner-events.json',[]))
    rows=[r for r in d['listings'] if r['source'] in radar.SOURCES and (not r['deadline'] or r['deadline']>=today.isoformat()) and
          datetime.fromisoformat(d['checked'][r['source']]).astimezone(ZONE).date()>=today-timedelta(days=1)]
    # Never draft against a stale unconfirmed feed snapshot.
    if d['updated'] and datetime.fromisoformat(d['updated']).astimezone(ZONE).date()<today-timedelta(days=1): rows=[]
    ranked, pending=rank(rows,estimates,today)
    winners={}
    for score, row in ranked: winners.setdefault(score[0],(score,row))
    if winners:
        for cc,(score,row) in winners.items():
            denom, rate, due=score
            local_write(p/f'{today}-application-{cc}.txt',
                f'PRIVATE • REVIEW REQUIRED • NOT SENT\nListing: {row["title"]}\nOfficial listing: {row["url"]}\n'
                f'Owner-verified date (check local submission time): {due}\nEstimated {denom} {rate:.2f}/hour (not actual income).\n'
                f'AI applicants: {agent_rule(estimates.get(row["url"],{}))}. No submission path.\n\n'
                'Subject: Proposal for '+row['title']+'\n\n'
                'I propose a narrow first milestone: agree on one measurable outcome, document current behavior, '
                'then deliver the smallest useful prototype or contribution with a repeatable test and a short handoff. '
                'I would check the listing rules and confirm ownership, timeline, scope, and payout terms before starting.\n\n'
                'Before sending: add only substantiated work examples; fill the recipient, deliverable and timeline; verify submission channel/eligibility and final wording.\n')
    else:
        suggestion=f'{pending[0]["title"]}\n{pending[0]["url"]}' if pending else 'No current sourced candidate. Review the included LetterLog kit as the first product sample.'
        local_write(p/f'{today}-candidate-review.txt','PRIVATE • NOT APPLICATION-READY\n'+suggestion+
                    '\nCheck official deadline/time zone, eligibility, actual payout per recipient, terms and effort before proceeding. No automatic submission.\n')
    promo_count=0
    if d['runs']:
        # Each recorded wake has a stable draft filename; this does not post it anywhere.
        for r in d['runs'][-42:]:
            nm,url,ar,en=PRODUCTS[(r['n']-1)%len(PRODUCTS)]
            local_write(p/f'promo-{r["id"].replace("/","-")}.txt',f'PRIVATE DRAFT • NOT POSTED\n{nm}\n\n{ar}\n\n{en}\n\n{url}\n')
            promo_count+=1
    elapsed=(today-date.fromisoformat(d['start'])).days+1 if d['start'] else 0
    active=[x for x in events if d['start'] and d['start']<=x['day']<=min(today,date.fromisoformat(d['start'])+timedelta(days=29)).isoformat()]
    out=['PRIVATE • 30-day plan and reporting',f'As of {today}; plan day {elapsed or "not started"}. No income is guaranteed.',
         'Source counts refer to feed rows, not unique eligible leads. Promotions drafted are not posted. Product kit is not a sale.',
         f'{len(ranked)} ranked candidates with explicit owner evidence; {len(winners)} review-ready starting drafts grouped by currency; {promo_count} recent draft copy files refreshed.',
         'After reviewing, only the owner chooses whether to reach out, commit or publish.', '']
    for idx,(label,target) in enumerate(PLAN):
        out += [label+' — '+target]
        if not d['start']: continue
        baseline=date.fromisoformat(d['start']); a=(baseline+timedelta(days=idx*7)).isoformat(); b=(baseline+timedelta(days=(idx+1)*7-1 if idx<3 else 29)).isoformat()
        ep=[r for r in d['runs'] if a<=r['id'][:10]<=b]; pulses=[e for e in d['pulses'] if a<=e['day']<=b]
        metrics=[s for r in ep+pulses for s in r['sources'].values()]
        counts,income=summary([e for e in active if a<=e['day']<=b])
        out += [f'  {a} to {b}: checked {sum(x["examined"] for x in metrics)} feed rows; {len(ep)} wakes; {len(pulses)} heartbeats; {sum(x["status"]=="failed" for x in metrics)} failed source checks.',
                f'  Owner evidence: {counts["product_published"]} products published; {counts["promotion_published"]} promotions published; {counts["interest"]} explicit interest events.',
                f'  Actual money received: {", ".join(f"{cc} {v}" for cc,v in sorted(income.items())) if income else "no confirmed receipts recorded"}.']
        if b<=today.isoformat():
            local_write(p/f'weekly-{a}.txt','\n'.join(['PRIVATE WEEKLY REPORT • NOT SENT',*out[-4:],
                f'Current decision queue: {len(winners)} application drafts with owner verification; see dated local packet.',
                'Next: '+('keep the track with receipts, check hours actually spent.' if income else 'prefer the shortest eligible deadline and lowest effort; if no verified candidate, finish the kit demo and verify who needs it.')])+'\n')
    if d['runs']:
        r=d['runs'][-1]; failed=[name for name,v in r['sources'].items() if v['status']=='failed']
        out += ['',f'Editorial reflection (proposal, not fact): verified {r["id"]} recorded in the snapshot; fiction mode {r["mode"]}.',
            f'Sources failed at that wake: {", ".join(failed) or "none among polled endpoints"}.',
            'Proposed change: when a provider fails, keep the status explicit and add a fixture before changing any adapter. No code change, branch or PR was made.']
    local_write(p/f'{today}-plan.txt','\n'.join(out)+'\n')
    return {'review_ready_drafts':len(winners),'pending_leads':len(pending),'promo_drafts_refreshed':promo_count,'private_only':True}


def main():
    parser=argparse.ArgumentParser(); parser.add_argument('--store',type=Path,default=state.DEFAULT_STORE)
    parser.add_argument('--out',type=Path,default=Path.home()/'.local/share/sarab-wa-sanad')
    parser.add_argument('--remote',action='store_true',help='GET the fixed public GitHub snapshot; do not update the checkout')
    arg=parser.parse_args(); observed=None
    if arg.remote:
        from .web import PUBLIC_SNAPSHOT
        from .network import read
        try: observed=state.decode(read(PUBLIC_SNAPSHOT,allowed={PUBLIC_SNAPSHOT},limit=state.VAR_MAX))
        except Exception: raise SystemExit('Public snapshot unavailable; did not write a private report.') from None
    print(json.dumps(report(arg.store,arg.out,datetime.now(ZONE).date(),observed=observed)))


if __name__=='__main__': main()
