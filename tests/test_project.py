import json
import tempfile
import threading
import unittest
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta, timezone
from http.client import HTTPConnection
from pathlib import Path
from urllib.error import HTTPError
from sarab import gemini, radar, review, run, site, state, web
from sarab.network import read, NoRedirect

NOW=datetime(2026,12,19,12,19,tzinfo=timezone.utc)
DEADLINE='2027-01-19'
GOOD={'id':11,'title':'Open Agentic Web fixture','url':'https://fixture-web.devpost.com/',
      'themes':[{'name':'Machine Learning/AI'}],'open_state':'open','invite_only':False,
      'submission_period_dates':'Dec 19, 2026 - Jan 19, 2027','prize_amount':'$ 120,000'}
OUR_URL=GOOD['url']
GRANT_URL='https://www.grants.gov/search-results-detail/212121'
FIXTURES={
    'Devpost':{'hackathons':[GOOD]},
    'Grants.gov':{'errorcode':0,'token':'IGNORED','data':{'oppHits':[{'id':'212121','title':'AI agents public research fixture','oppStatus':'posted','closeDate':'01/19/2027'}]}},
    'Algora':{'items':[{'status':'active','amount':400,'issue':{'state':'open','locked':False,'title':'Update documentation','html_url':'https://github.com/fake/fixture/issues/22','body':'Improve headings'}}]},
    'Remotive':{'jobs':[{'title':'Python developer contract','job_type':'contract','url':'https://remotive.com/remote-jobs/software-dev/python-12'},
                         {'title':'TypeScript developer remote','job_type':'full_time','url':'https://remotive.com/remote-jobs/software-dev/ts-14'}]},
}


def feed(url,**kw):
    src=next(k for k,v in radar.SOURCES.items() if v==url)
    assert url in kw['allowed']
    if src!='Grants.gov': assert kw['body'] is None
    return json.dumps(FIXTURES[src]).encode()


def response(payload):
    return json.dumps({'candidates':[{'finishReason':'STOP','content':{'parts':[{'text':json.dumps(payload)}]}}]}).encode()


class Tmp(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory(); self.addCleanup(self.temp.cleanup)
        self.p=Path(self.temp.name); self.store=self.p/'public'; self.kill=self.p/'switch'; self.kill.write_text('RUN\n'); self.private=self.p/'private'
    def wake(self,**kw):
        simple=dict(now=NOW,slot='morning',feed_transport=feed)
        simple.update(kw)
        return run.run(self.store,self.kill,**simple)
    def state(self): return state.load(self.store)
    def private_file(self,name,data):
        p=review.private_dir(self.private)/name; review.local_write(p,json.dumps(data)); return p


class Wakes(Tmp):
    def test_deterministic_fallback_and_english_arabic(self):
        self.wake(offline=True)
        static=(self.store/'index.html').read_text()
        self.assertIn('Hamza Quay',static);self.assertIn('رصيف الهمزة',static);self.assertIn('no model',static)
        self.assertIn('<svg',static);self.assertIn('Khattat',static)
        self.assertEqual(self.state()['total'],1)
    def test_memory_and_two_local_slots(self):
        self.wake(); self.wake(now=NOW+timedelta(hours=3),slot='evening')
        d=self.state(); self.assertEqual([r['id'] for r in d['runs']],['2026-12-19/morning','2026-12-19/evening'])
        self.assertIn('Hamza Quay',state.latest(d)['canon'][1]);self.assertEqual(d['total'],2)
    def test_duplicate_zero_side_effects(self):
        self.wake(); before={f:(self.store/f).read_bytes() for f in state.PUBLIC_FILES}
        result=self.wake(feed_transport=lambda *a,**k:self.fail('duplicate called a source'))
        self.assertEqual(result['status'],'duplicate_or_older');self.assertEqual(before,{f:(self.store/f).read_bytes() for f in state.PUBLIC_FILES})
    def test_concurrent_same_slot(self):
        with ThreadPoolExecutor(max_workers=4) as pool:
            results=list(pool.map(lambda _:self.wake(offline=True),range(4)))
        self.assertEqual(sum(r['status']=='written' for r in results),1)
    def test_kill_switch_denies_nonrun_and_missing(self):
        self.assertTrue(self.kill.exists()); self.kill.write_text('STOP');self.assertEqual(self.wake()['status'],'paused')
        self.kill.unlink(); self.assertEqual(self.wake()['status'],'paused');self.assertFalse(self.store.exists())
    def test_sweeps_dedupe_and_throttle(self):
        self.wake(); self.assertEqual(self.state()['totals']['new'],3)
        p=self.wake(slot=None,pulse=True,now=NOW+timedelta(hours=1)); self.assertEqual(p['sources'],{});self.assertEqual(p['new'],0)
        p=self.wake(slot=None,pulse=True,now=NOW+timedelta(hours=6));self.assertEqual(len(p['sources']),2); self.assertEqual(p['new'],0)
        self.assertEqual(self.state()['totals']['new'],3)
    def test_repeated_utc_pulse_does_not_repeat_model_or_scan(self):
        out=self.wake(slot=None,pulse=True,model=True,model_transport=lambda *a,**k:self.fail('pulse attempted model'))
        self.assertEqual(out['mode'],'rules_only');self.assertEqual(self.state()['total'],0)
        out=self.wake(slot=None,pulse=True,now=NOW+timedelta(minutes=5));self.assertEqual(out['status'],'duplicate_or_older')
    def test_local_date_uses_jerusalem(self):
        out=self.wake(now=datetime(2026,12,19,23,0,tzinfo=timezone.utc));self.assertTrue(out['id'].startswith('2026-12-20/'))
    def test_scheduler_two_slots_winter_and_summer_and_reject_delayed(self):
        for month,expected in ((1,{6:'morning',18:'evening'}),(7,{5:'morning',17:'evening'})):
            for h in run.UTC_WINDOWS:
                now=datetime(2027,month,12,h,44,tzinfo=timezone.utc)
                self.assertEqual(run.scheduled_slot(h,now),expected.get(h))
        self.assertIsNone(run.scheduled_slot(6,datetime(2027,1,12,11,tzinfo=timezone.utc)))
    def test_held_sources_do_not_erase_current_listings(self):
        self.wake(); self.wake(slot=None,pulse=True,now=NOW+timedelta(hours=1))
        self.assertEqual(len(self.state()['listings']),3)
    def test_failure_does_not_invent_or_retain_rechecked_rows(self):
        self.wake()
        def bad(url,**kw): raise HTTPError(url,429,'rate limit',{},None)
        self.wake(slot='evening',now=NOW+timedelta(hours=6),feed_transport=bad)
        d=self.state(); self.assertFalse(d['listings']);self.assertEqual(len(d['feed']),2)
        self.assertTrue(all(r['status']=='failed' and r['reason']=='HTTP 429' for r in d['feed'].values()))
        self.assertEqual(d['totals']['new'],3)
    def test_reject_malformed_fetched_snapshot(self):
        self.wake(); d=self.state(); d['owner_income']='private';
        with self.assertRaises(ValueError): state.decode(json.dumps(d).encode())
    def test_stage_regenerates_allowlist(self):
        self.wake(); (self.store/'secret.txt').write_text('private');(self.store/'index.html').write_text('injected')
        stage=self.p/'stage'; site.stage(self.store,stage)
        self.assertEqual({f.name for f in stage.iterdir()},set(state.PUBLIC_FILES));self.assertNotIn('injected',(stage/'index.html').read_text())
        with self.assertRaises(ValueError): site.stage(self.store,stage)
    def test_preview_does_not_claim_wake(self):
        rendered=site.render(state.fresh());self.assertIn('Preview · no wake recorded',rendered);self.assertIn('30-day plan',rendered)
    def test_older_slots_cannot_replace_latest(self):
        self.wake();o=self.wake(now=NOW-timedelta(days=1),slot='evening');self.assertEqual(o['status'],'duplicate_or_older')


class Feeds(unittest.TestCase):
    def test_explicit_ssrf_and_redirect_controls(self):
        with self.assertRaises(ValueError):read('https://127.0.0.1/',allowed=radar.SOURCES.values())
        self.assertIsNone(NoRedirect().redirect_request(None,None,302,'',{},'https://127.0.0.1/'))
        for url in ('javascript:alert(1)','https://evil.devpost.com.evil.invalid/','https://devpost.com@evil.invalid/','https://foo.devpost.com/?do=send','https://foo.devpost.com\\@evil.invalid/'):
            self.assertEqual(radar.link(url,'Devpost'),'')
    def test_rss_html_and_dtd_denied(self):
        for raw in (b'<html>not a feed</html>',b'<!DOCTYPE rss [<!ENTITY x SYSTEM "file:///etc/passwd">]><rss/>'):
            with self.assertRaises(ValueError):radar.parse('Grants.gov RSS',raw,NOW.date())
    def test_retired_and_quarantined_sources_have_no_runtime_routes(self):
        historical = {'Devpost', 'Algora', 'Grants.gov RSS'}
        self.assertEqual(set(radar.HISTORICAL_ONLY), historical)
        self.assertEqual(set(run.CADENCE), set(radar.SOURCES))
        self.assertEqual(set(radar.SOURCES), {'Grants.gov', 'Remotive'})
        def forbidden(*args, **kwargs):
            self.fail('legacy source reached the request transport')
        self.assertEqual(radar.discover(NOW.date(), selected=historical, transport=forbidden), ([], {}))
        observed = []
        def collect(url, **kwargs):
            observed.append(url)
            self.assertEqual(kwargs['allowed'], frozenset(radar.SOURCES.values()))
            return feed(url, **kwargs)
        _, statuses = radar.discover(NOW.date(), selected=radar.KNOWN_SOURCES, transport=collect)
        self.assertEqual(set(observed), set(radar.SOURCES.values()))
        self.assertEqual(set(statuses), set(radar.SOURCES))

    def test_existing_snapshot_valid_and_legacy_candidates_not_current(self):
        d = state.load(state.DEFAULT_STORE)
        historic = {k: v for k, v in d['checked'].items() if k in radar.HISTORICAL_ONLY}
        history = (list(d['pulses']), list(d['runs']))
        rendered = site.render(d)
        self.assertIn('Quarantined: HTML instead of RSS', rendered)
        self.assertIn('Retired: legacy reader disabled', rendered)
        for row in d['listings']:
            if row['source'] in radar.HISTORICAL_ONLY:
                self.assertNotIn(row['url'], rendered)
        now = datetime.fromisoformat(d['updated']) + timedelta(hours=7)
        statuses, _ = run.scan(d, now, offline=False, transport=feed)
        self.assertEqual(set(statuses), set(radar.SOURCES))
        self.assertEqual({k: d['checked'][k] for k in historic}, historic)
        self.assertEqual((d['pulses'], d['runs']), history)
        self.assertTrue(all(row['source'] in radar.SOURCES for row in d['listings']))
        state.canon_state(d)

    def test_non_http_exception_code_is_not_http_status(self):
        class Unexpected(Exception):
            code = 4
        def invalid(*args, **kwargs):
            raise Unexpected()
        _, statuses = radar.discover(NOW.date(), transport=invalid)
        self.assertTrue(all(v['reason'] == 'fetch_or_format' for v in statuses.values()))

    def test_grants_bad_shape_is_failure(self):
        with self.assertRaises(ValueError):radar.parse('Grants.gov',b'{"errorcode":7}',NOW.date())
    def test_real_deadline_pool_is_not_individual_payout(self):
        r,n=radar.parse('Devpost',json.dumps(FIXTURES['Devpost']).encode(),NOW.date())
        self.assertEqual(n,1);self.assertEqual(r[0]['deadline'],DEADLINE);self.assertEqual(r[0]['advertised'],'$ 120,000')
        self.assertIsNone(review.estimate(r[0],{'eligible_award':120000},NOW.date()))
    def test_closed_expired_invitational_and_offensive_dropped(self):
        rows=[dict(GOOD,open_state='closed'),dict(GOOD,invite_only=True),dict(GOOD,title='AI CTF hackathon'),dict(GOOD,submission_period_dates='Dec 1 - Dec 2, 2026')]
        result,n=radar.parse('Devpost',json.dumps({'hackathons':rows}).encode(),NOW.date())
        self.assertEqual((result,n),([],4))
    def test_bounties_conservative_filter(self):
        source=FIXTURES['Algora']['items'][0]
        dangerous=dict(source,issue=dict(source['issue'],body='Exploit the weakness and bypass authorization'))
        safe,d=radar.parse('Algora',json.dumps({'items':[source,dangerous]}).encode(),NOW.date())
        self.assertEqual(d,2);self.assertEqual(len(safe),1);self.assertIsNone(safe[0]['advertised'])
    def test_grants_response_token_never_output(self):
        result,n=radar.parse('Grants.gov',json.dumps(FIXTURES['Grants.gov']).encode(),NOW.date())
        self.assertEqual(n,1); self.assertNotIn('IGNORED',repr(result))
    def test_untrusted_text_escaped(self):
        d=state.fresh(); d['listings']=[radar.listing('Grants.gov','<b>outside title</b>',GRANT_URL,'grants')]
        html=site.render(d)
        self.assertIn('&lt;b&gt;outside title',html);self.assertNotIn('<b>outside title',html);self.assertNotIn('<script',html)
    def test_remote_and_contract_separate(self):
        parsed,_=radar.parse('Remotive',json.dumps(FIXTURES['Remotive']).encode(),NOW.date())
        self.assertEqual([r['category'] for r in parsed],['contract','remote'])


class Models(Tmp):
    def test_default_no_external_key_calls(self):
        self.wake(model=True,env={'GEMINI_API_KEY':'FIXTURE'},model_transport=lambda *a,**k:self.fail('called model'))
        self.assertEqual(self.state()['episodes'][0]['mode'],'deterministic')
    def test_two_bounded_calls_and_no_raw_feed_forwarded(self):
        calls=[]
        def model(url,**kw):
            self.assertNotIn(GOOD['title'],repr(kw['body']));self.assertNotIn('tools',kw['body']);calls.append(url)
            if url==gemini.URLS['story']:return response({'sarab':1,'sanad':1,'cat':1,'dream':1})
            return response({'verdict':1})
        env={'GEMINI_API_KEY':'FIXTURE','SARAB_GEMINI_FREE_CONFIRMED':'yes'}
        out=self.wake(model=True,env=env,model_transport=model); self.assertEqual(out['mode'],'mind_assisted')
        self.wake(model=True,env=env,model_transport=model)
        self.assertEqual(calls,list(gemini.URLS.values()));self.assertNotIn('FIXTURE',(self.store/'snapshot.json').read_text())
    def test_reject_model_output_injection_and_bool(self):
        for semantic in ({'verdict':True},{'verdict':1,'execute':'curl attack'}, {'verdict':99}):
            out,status=gemini.pick('critique',{'verdict':3},{'fixed':'fiction'},
                {'SARAB_GEMINI_FREE_CONFIRMED':'yes','GEMINI_API_KEY':'FIXTURE'},NOW.date(),lambda *args,**kw:response(semantic))
            self.assertEqual((out,status),(None,'unavailable_or_invalid'))
    def test_expiry_fails_closed_without_request(self):
        out=gemini.pick('critique',{'verdict':3},{},{'SARAB_GEMINI_FREE_CONFIRMED':'yes','GEMINI_API_KEY':'FIX'},
                        date(2027,1,19),lambda *a,**k:self.fail('pricing review expired'))
        self.assertEqual(out,(None,'disabled_or_review_expired'))
    def test_provider_errors_redacted(self):
        out=gemini.pick('story',{'dream':3},{},{'SARAB_GEMINI_FREE_CONFIRMED':'yes','GEMINI_API_KEY':'FIX'},NOW.date(),
            lambda *a,**k: (_ for _ in ()).throw(RuntimeError('SECRET')))
        self.assertEqual(out,(None,'unavailable_or_invalid'))


class Private(Tmp):
    def test_no_receipts_or_eligibility_assumed(self):
        self.wake(); out=review.report(self.store,self.private,NOW.date())
        self.assertEqual(out['review_ready_drafts'],0);self.assertEqual(out['promo_drafts_refreshed'],1)
        self.assertIn('no confirmed receipts recorded',(self.private/'2026-12-19-plan.txt').read_text())
        self.assertEqual((self.private.stat().st_mode&0o777),0o700)
        self.assertEqual(((self.private/'2026-12-19-plan.txt').stat().st_mode&0o777),0o600)
    def test_owner_score_verified_draft_and_receipt_only_private(self):
        self.wake()
        self.private_file('estimates.json',{GRANT_URL:{'eligibility_verified':True,'immediately_actionable':True,'evidence':'fixture rule',
            'verified_deadline':DEADLINE,'currency':'USD','eligible_award':'200','probability':'0.25','hours':'5',
            'agent_eligibility':'expressly allowed','agent_rule_evidence':'test rule section 3'}})
        self.private_file('owner-events.json',[dict(id='event-fixture',kind='income',day='2026-12-19',verified=True,evidence='PRIVATE-RECEIPT',amount='30',currency='USD')])
        out=review.report(self.store,self.private,NOW.date());self.assertEqual(out['review_ready_drafts'],1)
        draft=(self.private/'2026-12-19-application-USD.txt').read_text(); self.assertIn('USD 10.00/hour',draft);self.assertIn('expressly allowed',draft)
        self.assertIn('USD 30',(self.private/'2026-12-19-plan.txt').read_text())
        self.assertNotIn('PRIVATE-RECEIPT',(self.store/'snapshot.json').read_text())
    def test_owner_receipts_no_inference_no_duplicates(self):
        e=dict(id='good-id',kind='interest',day='2026-12-19',verified=False,evidence='page viewed')
        with self.assertRaises(ValueError):review.owner_ledger([e])
        e['verified']=True
        with self.assertRaises(ValueError):review.owner_ledger([e,e])
    def test_invalid_or_expired_estimates_not_ranked(self):
        a={'eligibility_verified':True,'immediately_actionable':True,'evidence':'ok-row','verified_deadline':'2025-05-01','currency':'USD','eligible_award':100,'hours':2,'probability':.3}
        self.assertIsNone(review.estimate({},a,NOW.date()))
        for value in ('NaN','Inf','1e1000',True):
            with self.assertRaises(ValueError):review.decimal(value)
    def test_private_path_boundary(self):
        with self.assertRaises(ValueError): review.private_dir(state.ROOT/'private')
        with self.assertRaises(ValueError): review.report(self.store,self.store/'leak',NOW.date())
    def test_weekly_output_written_once_window_reached(self):
        self.wake();review.report(self.store,self.private,NOW.date()+timedelta(days=6))
        w=(self.private/'weekly-2026-12-19.txt').read_text();self.assertIn('PRIVATE WEEKLY REPORT',w);self.assertIn('no confirmed receipts',w)


class Serve(Tmp):
    def test_health_public_paths_and_denied_writes(self):
        self.wake(offline=True)
        ss=web.Snapshot(self.store,remote=False,transport=lambda *a,**k:self.fail('local network call'))
        with web.Server(('127.0.0.1',0),ss) as server:
            thread=threading.Thread(target=server.serve_forever);thread.start()
            try:
                h=HTTPConnection('127.0.0.1',server.server_port,timeout=2)
                for method,path,expected,needle in [('GET','/health',200,b'read-only'),('GET','/',200,b'Hamza Quay'),
                        ('GET','/style.css',200,b':root'),('GET','/snapshot.json',200,b'morning'),
                        ('GET','/owner-events.json',404,b'Not found'),('GET','/../KILL_SWITCH',404,b'Not found'),
                        ('POST','/',405,b'Read-only'),('HEAD','/',200,b'')]:
                    h.request(method,path);r=h.getresponse();self.assertEqual(r.status,expected);self.assertIn(needle,r.read());self.assertIsNotNone(r.getheader('Content-Security-Policy'))
                h.close()
            finally:
                server.shutdown();thread.join(timeout=2)
    def test_render_snapshot_cache_and_failure_after_success(self):
        self.wake(offline=True); raw=(self.store/'snapshot.json').read_bytes(); t=[0]; calls=[]
        def fetch(url,**kw):
            self.assertEqual(url,web.PUBLIC_SNAPSHOT); calls.append(url)
            if len(calls)>1:raise OSError('network')
            return raw
        ss=web.Snapshot(self.p/'empty',clock=lambda:t[0],retry=10,transport=fetch)
        first,_=ss.get(); self.assertEqual(first['total'],1); ss.get();self.assertEqual(len(calls),1)
        t[0]+=10; second,status=ss.get();self.assertEqual(status,'last_good');self.assertEqual(second['total'],1)
    def test_render_restart_baked_fallback(self):
        self.wake(offline=True)
        def bad(*a,**k):raise OSError('network')
        ss=web.Snapshot(self.store,transport=bad)
        snapshot,status=ss.get();self.assertEqual((snapshot['total'],status),(1,'baked'))


if __name__=='__main__': unittest.main()

class Team(Tmp):
    def test_three_specialists_route_by_need(self):
        from sarab import team
        self.assertEqual([m['name'] for m in team.TEAM],['راصد','صائغ','ميزان'])
        self.assertEqual([m['id'] for m in team.route('مراجعة فرص اليوم')],['rasid','mizan'])
        self.assertEqual([m['id'] for m in team.route('كتابة طلب لمنحة')],['rasid','saigh','mizan'])
        self.assertEqual([m['id'] for m in team.route('ترتيب الملفات')],['mizan'])

class FormalTeam(Tmp):
    def test_official_handoff_validation(self):
        from sarab import team
        good={k:'x' for k in team.ARTIFACTS['rasid'][1]}
        self.assertTrue(team.validate_handoff('rasid',good))
        self.assertFalse(team.validate_handoff('rasid',{'المصدر الأصلي':'x'}))
        self.assertFalse(team.validate_handoff('rasid',{**good,'زائد':'y'}))
        self.assertIn('حق الرفض',team.formal_section(team.TEAM[2]))
