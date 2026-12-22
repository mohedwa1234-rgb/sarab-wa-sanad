"""Sixty deep catch-up acceptance cases. All provider/feed transports are fixtures."""
import io
import json
import shutil
from datetime import date, datetime, timedelta, timezone
import os
from pathlib import Path
import subprocess
import tempfile
import time
import unittest
from unittest.mock import patch

from sarab import deep, gemini, groq, mind, run, scheduled, state

UTC = timezone.utc
NOW = datetime(2026, 12, 22, 6, 43, tzinfo=UTC)
DAY = NOW.date()
SRC, CLAIM, RESULT = 'a'*40, 'b'*40, 'c'*40
ENV = {'GITHUB_EVENT_NAME': 'schedule', 'GITHUB_REF': 'refs/heads/main', 'CLOCK': deep.CLOCK,
       'GITHUB_RUN_ID': '7', 'GITHUB_RUN_ATTEMPT': '1', 'SARAB_DEEP_SPLIT_BUDGET_CONFIRMED': 'yes', 'SARAB_DEEP_PAGES_CONFIRMED': 'yes'}
FREE = {'GEMINI_API_KEY': 'fixture-A', 'GROQ_API_KEY': 'fixture-B',
        **{f'SARAB_{p}_FREE_{k}': v for p in ('GEMINI', 'GROQ') for k, v in
           (('CONFIRMED', 'yes'), ('UNTIL', '2027-01-05'))}}
FOUR = ('index.html', 'style.css', 'snapshot.json', '.nojekyll')


def local_time(h, m, day=DAY):
    return datetime(day.year, day.month, day.day, h, m, tzinfo=run.ZONE)


def record(slot='morning', when=NOW, ident='6', done=False):
    row = deep.new_claim(deep.local(when).date(), slot, ident, SRC, when)
    if done:
        row['result'] = {'recorded_at': deep.stamp(when), 'run_id': ident, 'mode': 'claimed',
                         'observation': observation(slot)}
    return row


def observation(slot='morning', trace=None, mode='deterministic'):
    return scheduled.observation('lighthouse', {'status': 'written', 'id': f'{DAY}/{slot}',
                                 'model_evidence': trace or {'story': [], 'critique': []}, 'mode': mode})


def safe_feed(*args, **kw):
    return b'{}'


def model(url, **kw):
    if url == groq.URL:
        keys = kw['body']['response_format']['json_schema']['schema']['required']
        return json.dumps({'choices':[{'finish_reason':'stop','message':{'content':json.dumps({k: 0 for k in keys})}}]}).encode()
    keys = kw['body']['generationConfig']['responseJsonSchema']['required']
    return json.dumps({'candidates':[{'finishReason':'STOP','content':{'parts':[{'text':json.dumps({k: 0 for k in keys})}]}}]}).encode()


class Clock(unittest.TestCase):
    pass


WINTER = DAY
SUMMER = date(2027, 7, 12)
FRONT = ('claim', 'morning')
BACK = ('claim', 'evening')
OUT = ('outside_window', None)
NONE = ('no_due_slot', None)
WAIT = ('claim_pending', None)
CASES = (
    ('winter_early', local_time(7,43), {}, (), OUT),
    ('winter_threshold', NOW, {}, (), FRONT),
    ('winter_late_morning', local_time(12,43), {}, (), FRONT),
    ('winter_before_evening', local_time(20,42), {}, (), FRONT),
    ('winter_evening', local_time(20,43), {}, (), BACK),
    ('winter_evening_late_first', local_time(22,57), {}, (), BACK),
    ('winter_evening_claimed_revisit_morning', local_time(21,50), {'evening':record('evening',local_time(20,43))}, (), FRONT),
    ('winter_evening_done_revisit_morning', local_time(22,43), {}, ('evening',), FRONT),
    ('winter_morning_done', local_time(11,43), {}, ('morning',), NONE),
    ('winter_both_done', local_time(23,43), {}, ('morning','evening'), NONE),
    ('winter_before_cutoff', local_time(23,49), {}, (), BACK),
    ('winter_cutoff', local_time(23,50), {}, (), OUT),
    ('midnight_no_backfill', local_time(0,0,DAY+timedelta(days=1)), {}, (), OUT),
    ('next_day_own_morning', local_time(8,43,DAY+timedelta(days=1)), {}, (), FRONT),
    ('summer_utc_before_morning', datetime(2027,7,12,5,42,tzinfo=UTC), {}, (), OUT),
    ('summer_utc_morning', datetime(2027,7,12,5,43,tzinfo=UTC), {}, (), FRONT),
    ('summer_evening', local_time(20,43,SUMMER), {}, (), BACK),
    ('summer_late_morning', local_time(18,43,SUMMER), {}, (), FRONT),
    ('summer_last_candidate_crosses_midnight', datetime(2027,7,12,21,43,tzinfo=UTC), {}, (), OUT),
    ('wait_before_stale', NOW+timedelta(minutes=29), {'morning':record()}, (), WAIT),
    ('stale_exactly_30', NOW+timedelta(minutes=30), {'morning':record()}, (), ('recover_rules_only','morning')),
    ('completed_claim_excludes_morning', NOW+timedelta(hours=1), {'morning':record(done=True)}, (), NONE),
)


def clock_test(when, rows, done, expected):
    def check(self):
        self.assertEqual(deep.choose(when, rows, set(done)), expected)
    return check


for name, when, rows, done, expected in CASES:
    setattr(Clock, 'test_' + name, clock_test(when, rows, done, expected))


class FakeGit:
    def __init__(self, events):
        self.tip = self.sha = SRC
        self.events = events
        self.fail = None

    def head(self):
        return self.sha

    def remote(self):
        return self.tip

    def commit(self, paths, reason, must_change):
        self.events.append((reason, paths, must_change))
        if self.fail and self.fail in reason:
            raise deep.Stop('git_unconfirmed')
        self.tip = self.sha = CLAIM if 'Claim' in reason else RESULT
        return self.sha


class Temp(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.p = Path(temp.name)
        self.kill = self.p/'KILL_SWITCH'
        self.kill.write_text('RUN\n')
        self.pages = self.p/'pages'
        self.calls, self.events, self.output = [], [], {}
        self.git = FakeGit(self.events)

    def perform(self, *, at=NOW, env=None, task=None, fixture=None, observe_only=False):
        fixture = fixture or model
        def transport(*a, **kw):
            self.events.append(('provider', self.git.tip))
            self.calls.append(a[0])
            return fixture(*a, **kw)
        def task_default(*a, **kw):
            return run.run(*a, **kw, feed_transport=safe_feed)
        env = {**ENV, **(env or {})}
        base = self.git.head()
        if self.git.remote() != base:
            raise deep.Stop('base_moved')
        plan = deep.plan(self.p, base, env, now=lambda: at)
        env.update({k.upper():v for k,v in plan.items()})
        if plan['claim_state'] == 'claimed':
            base = self.git.commit([plan['path']], 'Claim scheduled Lighthouse deep slot', [plan['path']])
        self.output.update(plan)
        observed = deep.observe(self.p, self.p/'observed', base, env,
                     now=lambda: at, remote=self.git.remote, task=task or task_default,
                     budget_factory=lambda guard: deep.Budget(guard, transport=transport))
        self.output.update(observed)
        if observe_only:
            return
        bundle = self.p/'incoming'
        bundle.mkdir()
        shutil.copyfile(self.p/'observed'/'snapshot.json', bundle/'snapshot.json')
        env.update({k.upper():v for k,v in observed.items()})
        env['OBSERVATION'] = json.dumps(observed['observation'])
        env['REQUESTS'] = str(observed['requests'])
        expected = deep.finalize(self.p, bundle/'snapshot.json', self.pages, env, now=lambda: at)
        sha = self.git.commit([expected['path'], 'public/snapshot.json'], 'Record scheduled Lighthouse deep result', [expected['path']])
        self.output['git_commit'] = sha


class Concurrency(Temp):
    def test_claim_precedes_provider_and_final_commit(self):
        self.perform(env=FREE, observe_only=True)
        self.assertEqual([x[0] for x in self.events], ['Claim scheduled Lighthouse deep slot','provider','provider'])
        self.assertEqual(self.events[1][1], CLAIM)
        self.assertIsNone(self.output.get('git_commit'))

    def test_git_real_local_first_write_wins(self):
        base = self.p/'bare.git'
        source = self.p/'src'
        p1, p2 = self.p/'one', self.p/'two'
        def git(p, *cmd, ok=True):
            return subprocess.run(['git','-C',str(p),*cmd], check=ok, capture_output=True, text=True)
        git(self.p,'init','--bare','--initial-branch=main',str(base))
        git(self.p,'clone',str(base),str(source))
        (source/'KILL_SWITCH').write_text('RUN\n')
        git(source,'add','KILL_SWITCH')
        git(source,'-c','user.name=Fixture','-c','user.email=fixture@example.invalid','commit','-m','base')
        git(source,'push','origin','main')
        for p in (p1,p2):
            git(self.p,'clone',str(base),str(p))
        origin = git(p1,'rev-parse','HEAD').stdout
        self.assertEqual(git(p2,'rev-parse','HEAD').stdout, origin)
        path1, path2 = (deep.write_row(p, DAY, 'morning', record(ident=i), create=True)
                        for p,i in ((p1,'71'),(p2,'72')))
        for root, path in ((p1,path1),(p2,path2)):
            git(root,'add','--',path)
            self.assertEqual(git(root,'diff','--cached','--name-only').stdout.strip(), path)
            git(root,'-c','user.name=Fixture','-c','user.email=fixture@example.invalid','commit','-m','claim')
        git(p1,'push','origin','HEAD:refs/heads/main')
        self.assertNotEqual(git(p2,'push','origin','HEAD:refs/heads/main',ok=False).returncode,0)
        sha=git(p1,'rev-parse','HEAD').stdout.strip()
        self.assertEqual(git(p2,'ls-remote','origin','refs/heads/main').stdout.strip(), sha+'\trefs/heads/main')
        self.assertIn('"71"', git(p1,'show',sha+':'+path1).stdout)

    def test_failed_claim_zero_provider(self):
        self.git.fail = 'Claim'
        with self.assertRaisesRegex(deep.Stop,'git_unconfirmed'):
            self.perform(env=FREE)
        self.assertEqual(self.calls, [])
        self.assertNotIn('claim_state', self.output)

    def test_recovery_uses_no_provider(self):
        deep.write_row(self.p, DAY, 'morning', record(), create=True)
        self.perform(at=NOW+timedelta(minutes=31), env=FREE)
        self.assertEqual(self.calls, [])
        self.assertEqual(len(self.events), 1)
        self.assertEqual(self.output['claim_state'], 'recover_rules_only')
        self.assertEqual(deep.read_row(self.p,DAY,'morning')['result']['run_id'], '7')

    def test_retry_without_inherited_credit(self):
        with self.assertRaisesRegex(deep.Stop,'retry_suppressed'):
            self.perform(env={'GITHUB_RUN_ATTEMPT':'2', **FREE})
        self.assertEqual(self.events, [])

    def test_manual_denied(self):
        with self.assertRaisesRegex(deep.Stop,'bad_metadata'):
            self.perform(env={'GITHUB_EVENT_NAME':'workflow_dispatch'})
        self.assertEqual(self.events, [])

    def test_offbranch_denied(self):
        with self.assertRaisesRegex(deep.Stop,'bad_metadata'):
            self.perform(env={'GITHUB_REF':'refs/heads/review'})
        self.assertEqual(self.events, [])

    def test_wrong_cron_is_not_a_deep_trigger(self):
        with self.assertRaisesRegex(deep.Stop,'bad_metadata'):
            self.perform(env={'CLOCK':'19 * * * *'})
        self.assertEqual(self.events, [])

    def test_same_slot_done_is_not_retried(self):
        deep.write_row(self.p, DAY, 'morning', record(done=True), create=True)
        with self.assertRaisesRegex(deep.Stop,'no_due_slot'):
            self.perform(env=FREE)
        self.assertEqual(self.events, [])

    def test_moved_head_no_claim(self):
        self.git.tip = RESULT
        with self.assertRaisesRegex(deep.Stop,'base_moved'):
            self.perform(env=FREE)
        self.assertEqual(self.events, [])

    def test_final_push_failure_is_not_published(self):
        self.git.fail = 'Record'
        with self.assertRaisesRegex(deep.Stop,'git_unconfirmed'):
            self.perform()
        self.assertFalse(self.calls)
        self.assertNotIn('git_commit', self.output)

    def test_no_trigger_has_no_state_write(self):
        with self.assertRaisesRegex(deep.Stop,'outside_window'):
            self.perform(at=local_time(4,43),env=FREE)
        self.assertFalse((self.p/'ops').exists())
        self.assertEqual(self.events, [])

    def test_old_day_claim_ignored(self):
        old = NOW-timedelta(days=1)
        deep.write_row(self.p,old.date(),'morning',record(when=old),create=True)
        self.perform()
        self.assertEqual(self.output['slot'], f'{DAY}/morning')
        self.assertEqual(deep.read_row(self.p,old.date(),'morning')['result'], None)

    def test_legacy_snapshot_result_prevents_duplicate(self):
        run.run(self.p/'public',self.kill,now=NOW,slot='morning',offline=True)
        with self.assertRaisesRegex(deep.Stop,'no_due_slot'):
            self.perform(env=FREE,at=NOW+timedelta(hours=1))
        self.assertEqual(self.events, [])


class Provider(Temp):
    def test_keys_are_not_cost_evidence(self):
        self.perform(env={k:v for k,v in FREE.items() if k.endswith('_API_KEY')})
        self.assertEqual(self.calls, [])
        self.assertEqual(self.output['observation']['model']['mode'],'deterministic')

    def test_valid_free_flags_allow_only_pinned_models(self):
        self.assertEqual(deep.provider_env(FREE,DAY), {k:v for k,v in FREE.items() if not k.endswith('UNTIL')})

    def test_expired_free_evidence_denied(self):
        self.assertNotIn('GROQ_API_KEY',deep.provider_env({**FREE,'SARAB_GROQ_FREE_UNTIL':'2026-12-21'},DAY))

    def test_far_future_attestation_denied(self):
        self.assertNotIn('GROQ_API_KEY',deep.provider_env({**FREE,'SARAB_GROQ_FREE_UNTIL':'2037-12-21'},DAY))

    def test_model_override_denied(self):
        self.assertNotIn('GROQ_API_KEY',deep.provider_env({**FREE,'GROQ_MODEL':'unverified-override'},DAY))

    def test_budget_four_attempts_two_per_provider(self):
        self.perform(env=FREE, fixture=lambda *a,**k:b'{}', observe_only=True)
        self.assertEqual(self.calls,[groq.URL,gemini.URLS['story'],gemini.URLS['critique'],groq.URL])
        self.assertEqual(self.output['requests'],4)
        self.assertEqual(self.output['observation']['model']['mode'],'deterministic')

    def test_transport_input_size_cap(self):
        budget=deep.Budget(lambda:None)
        with self.assertRaisesRegex(deep.Stop,'request_budget'):
            budget(groq.URL,allowed={groq.URL},body={'x':'a'*9000,'max_completion_tokens':512},headers={},limit=64_000,timeout=12)
        self.assertEqual(budget.count,0)

    def test_transport_output_token_cap(self):
        budget=deep.Budget(lambda:None)
        with self.assertRaisesRegex(deep.Stop,'request_budget'):
            budget(groq.URL,allowed={groq.URL},body={'max_completion_tokens':513},headers={},limit=64_000,timeout=12)
        self.assertEqual(budget.count,0)

    def test_timeout_distinct_from_invalid_response(self):
        def fixture(url,**kw):
            if url == groq.URL:
                raise TimeoutError('fixture-marker')
            return b'{}'
        self.perform(env=FREE,fixture=fixture,observe_only=True)
        tasks=self.output['observation']['model']['tasks']
        self.assertEqual([i['result'] for i in tasks['story']],['transport_unconfirmed','response_rejected'])
        self.assertNotIn('fixture-marker',repr(self.output))

    def test_stop_initial(self):
        self.kill.write_text('STOP')
        with self.assertRaisesRegex(deep.Stop,'paused'):
            self.perform(env=FREE)
        self.assertEqual(self.events, [])

    def test_stop_after_first_transport_denies_new_transport_and_publication(self):
        def fixture(*a,**kw):
            self.kill.write_text('STOP')
            return model(*a,**kw)
        with self.assertRaisesRegex(deep.Stop,'paused'):
            self.perform(env=FREE,fixture=fixture)
        self.assertEqual(self.calls, [groq.URL])
        self.assertNotIn('git_commit',self.output)
        self.assertFalse(self.pages.exists())

    def test_deep_switch_does_not_need_provider(self):
        with self.assertRaisesRegex(deep.Stop,'catchup_disabled'):
            self.perform(env={**FREE,'SARAB_DEEP_CATCHUP_DISABLED':'yes'})
        self.assertEqual(self.events, [])
        with self.assertRaisesRegex(deep.Stop,'runner_budget_unconfirmed'):
            self.perform(env={**FREE,'SARAB_DEEP_SPLIT_BUDGET_CONFIRMED':''})
        with self.assertRaisesRegex(deep.Stop,'pages_target_unconfirmed'):
            self.perform(env={**FREE,'SARAB_DEEP_PAGES_CONFIRMED':''})
        self.assertEqual(self.events, [])


class Receipt(Temp):
    def env(self):
        return {**ENV,'CLAIM':'success','CLAIM_HEAD':CLAIM,'EXECUTE':'success','DEPLOY':'success', 'SOURCE_SHA':SRC, 'GIT_COMMIT':RESULT,
                'CLAIM_ID':'7','CLAIM_STATE':'claimed','SLOT':f'{DAY}/morning','REQUESTS':'0',
                'REASON':'ready_for_pages','OBSERVATION':json.dumps(observation())}

    def test_receipt_links_git_and_deployment(self):
        r=deep.receipt(self.env(),NOW)
        self.assertEqual((r['event'],r['run_id'],r['git_write'],r['pages']),('schedule','7','confirmed','deployed'))

    def test_failed_pages_not_equivalent_to_commit(self):
        r=deep.receipt({**self.env(),'DEPLOY':'failure'},NOW)
        self.assertEqual((r['git_write'],r['pages']),('confirmed','failure'))

    def test_receipt_no_credential_or_external_error(self):
        r=deep.receipt({**self.env(),**FREE,'REASON':'fixture-secret-spill'},NOW)
        self.assertEqual(r['reason'],'no_valid_observation')
        self.assertNotIn('fixture',repr(r))

    def test_forged_provider_count_is_rejected(self):
        r=deep.receipt({**self.env(),'REQUESTS':'2'},NOW)
        self.assertIsNone(r['model'])
        self.assertIsNone(r['git_commit'])

    def test_fixture_cannot_be_provider_evidence(self):
        evidence={'story':[{'provider':'groq','requested_model':groq.DEFAULT_MODEL,'result':'valid_used','transport':'fixture'}],'critique':[]}
        r=deep.receipt({**self.env(),'OBSERVATION':json.dumps(observation(trace=evidence,mode='mind_partial'))},NOW)
        self.assertIsNone(r['model'])

    def test_retries_discard_inherited_payload(self):
        r=deep.receipt({**self.env(),'GITHUB_RUN_ATTEMPT':'2'},NOW)
        self.assertEqual((r['reason'],r['git_commit'],r['model']),('retry_suppressed',None,None))

    def test_pause_receipt_no_success(self):
        r=deep.receipt({**ENV,'EXECUTE':'success','DEPLOY':'skipped','REASON':'paused'},NOW)
        self.assertEqual((r['reason'],r['git_write'],r['pages']),('paused','not_attempted','skipped'))

    def test_response_valid_not_yet_used(self):
        e=[]
        _,_=mind.pick('critique',{'verdict':3},{},FREE,DAY,transport=model,evidence=e)
        self.assertEqual(e[0]['result'],'response_valid')

    def test_editor_consumes_story_and_accepting_critique(self):
        self.perform(env=FREE,observe_only=True)
        tasks=self.output['observation']['model']['tasks']
        self.assertEqual([tasks[k][0]['result'] for k in ('story','critique')],['valid_used','valid_used'])
        self.assertEqual([tasks[k][0]['transport'] for k in ('story','critique')],['fixture','fixture'])
        self.assertEqual(self.output['observation']['model']['selection']['critique']['provider'],'gemini')
        d=state.load(self.p/'observed')
        self.assertEqual(d['runs'][-1]['mode'],'mind_assisted')

    def test_pages_only_allowlisted_files_and_matches_snapshot(self):
        self.perform()
        self.assertEqual({x.name for x in self.pages.iterdir()},set(FOUR))
        self.assertEqual((self.pages/'snapshot.json').read_bytes(),(self.p/'public/snapshot.json').read_bytes())
        self.assertFalse((self.p/'work').exists())
        row=deep.read_row(self.p,DAY,'morning')
        self.assertEqual(row['result']['observation'],self.output['observation'])

    def test_pages_unconfirmed_target_rejected(self):
        with self.assertRaisesRegex(deep.Stop,'pages_target_unconfirmed'):
            deep.deploy_check(self.p,f'{DAY}/morning',now=lambda:NOW,env={})

    def test_pages_previous_day_rejected(self):
        with self.assertRaisesRegex(deep.Stop,'day_closed'):
            deep.deploy_check(self.p,f'{DAY}/morning',now=lambda:NOW+timedelta(days=1),env={'SARAB_DEEP_PAGES_CONFIRMED':'yes'})


class Boundaries(Temp):
    def incoming(self, env=None):
        self.perform(observe_only=True, env=env)
        p=self.p/'incoming';p.mkdir()
        source=p/'snapshot.json'
        shutil.copyfile(self.p/'observed'/'snapshot.json',source)
        normalized={**ENV,**{k.upper(): v for k,v in self.output.items()}}
        normalized['OBSERVATION']=json.dumps(normalized['OBSERVATION'])
        normalized['REQUESTS']=str(normalized['REQUESTS'])
        return source,normalized

    def finish(self,path,env):
        return deep.finalize(self.p,path,self.pages,env,now=lambda:NOW)

    def test_digest_mismatch_does_not_modify_public(self):
        p,env=self.incoming()
        with self.assertRaisesRegex(deep.Stop,'invalid_artifact'):
            self.finish(p,{**env,'SNAPSHOT_SHA256':'1'*64})
        self.assertFalse((self.p/'public').exists())

    def test_extra_file_denied(self):
        p,env=self.incoming(); (p.parent/'extra.txt').write_text('inert')
        with self.assertRaisesRegex(deep.Stop,'invalid_artifact'):
            self.finish(p,env)

    def test_symlink_denied(self):
        p,env=self.incoming(); p.unlink(); p.symlink_to(self.p/'observed'/'snapshot.json')
        with self.assertRaisesRegex(deep.Stop,'invalid_artifact'):
            self.finish(p,env)

    def test_fixture_observation_denied_even_if_artifact_matches(self):
        p,env=self.incoming(FREE)
        with self.assertRaisesRegex(deep.Stop,'invalid_artifact'):
            self.finish(p,env)

    def test_slot_mismatch_denied(self):
        p,env=self.incoming(); obs=json.loads(env['OBSERVATION']);obs['slot']=f'{DAY}/evening'
        with self.assertRaisesRegex(deep.Stop,'invalid_artifact'):
            self.finish(p,{**env,'OBSERVATION':json.dumps(obs)})

    def test_wrong_bound_claim_no_provider(self):
        head=self.git.head()
        info=deep.plan(self.p,head,ENV,now=lambda:NOW)
        args={**ENV,**{k.upper():v for k,v in info.items()},'CLAIM_ID':'19'}
        with self.assertRaisesRegex(deep.Stop,'invalid_claim'):
            deep.observe(self.p,self.p/'raw',head,args,now=lambda:NOW,remote=self.git.remote)
        self.assertFalse((self.p/'raw').exists())

    def test_moved_remote_before_observation_stops_execution(self):
        head=self.git.head()
        args={**ENV,**{k.upper():v for k,v in deep.plan(self.p,head,ENV,now=lambda:NOW).items()}}
        with self.assertRaisesRegex(deep.Stop,'base_moved'):
            deep.observe(self.p,self.p/'raw',head,args,now=lambda:NOW,remote=lambda:RESULT)
        self.assertFalse((self.p/'raw').exists())

    def test_receipt_does_not_call_unconfirmed_claim_committed(self):
        r=deep.receipt({**ENV,'CLAIM':'failure','EXECUTE':'skipped','DEPLOY':'skipped','CLAIM_ID':'7',
                        'CLAIM_STATE':'claimed','SOURCE_SHA':SRC,'SLOT':f'{DAY}/morning',
                        'REASON':'claim_push_unconfirmed'},NOW)
        self.assertEqual((r['claim_id'],r['claim_state'],r['git_commit']), (None,None,None))

    def test_workflow_privileges_separate_keys_and_writes(self):
        flow=(state.ROOT/'.github/workflows/wake.yml').read_text()
        blocks={}; names=('deep-claim','deep-observe','deep-persist','deploy-pages','receipt')
        for a,b in zip(names,names[1:]):
            blocks[a]=flow.split('\n  '+a+':\n',1)[1].split('\n  '+b+':\n',1)[0]
        for name in ('deep-claim','deep-persist'):
            self.assertIn('contents: write',blocks[name]);self.assertNotIn('secrets.',blocks[name])
        self.assertIn('contents: read',blocks['deep-observe']);self.assertNotIn('contents: write',blocks['deep-observe'])
        self.assertIn('secrets.GEMINI_API_KEY',blocks['deep-observe']);self.assertIn('secrets.GROQ_API_KEY',blocks['deep-observe'])
        self.assertNotIn('git push',blocks['deep-observe'])

    def test_no_powers_to_write_git_in_deep_python(self):
        code=(state.ROOT/'sarab/deep.py').read_text()
        for term in ('shell=True','os.system(', 'git push', 'setitimer(', 'signal.signal(', 'eval('):
            self.assertNotIn(term,code)
        self.assertEqual(code.count('subprocess.run('),2)  # Enumerated provider worker and read-only tip probe.
        self.assertIn("['ls-remote', '--exit-code', 'origin', 'refs/heads/main']",code)

    def test_explicit_observation_wall_limit_and_no_manual_deep(self):
        flow=(state.ROOT/'.github/workflows/wake.yml').read_text()
        self.assertIn('timeout --kill-after=5s 110s python -m sarab.deep observe',flow)
        self.assertIn('options: [publish, heartbeat]',flow)
        self.assertNotIn('--force',flow)

    def test_same_day_recovery_does_not_enable_manual_retry(self):
        deep.write_row(self.p, DAY, 'morning', record(ident=ENV['GITHUB_RUN_ID']), create=True)
        with self.assertRaisesRegex(deep.Stop,'retry_suppressed'):
            deep.plan(self.p,SRC,ENV,now=lambda:NOW+timedelta(minutes=31))

    def test_worker_invocation_is_fixed_and_secret_not_in_arguments(self):
        body={'model':groq.DEFAULT_MODEL,'max_completion_tokens':512}
        with patch.object(deep.subprocess,'run',return_value=subprocess.CompletedProcess([],0,b'{}',b'')) as spy:
            result=deep.worker_transport(groq.URL,allowed={groq.URL},body=body,
                headers={'Authorization':'Bearer only-fixture-token'},limit=64_000,timeout=12)
        args, kwargs=spy.call_args
        self.assertEqual(args[0][:4],['timeout','--foreground','--signal=KILL','12s'])
        self.assertEqual(args[0][-4:],['-m','sarab.deep','provider-io','groq'])
        self.assertNotIn('only-fixture-token',repr(args))
        self.assertNotIn('GEMINI_API_KEY',kwargs['env'])
        self.assertEqual(kwargs['env']['SARAB_PROVIDER_TOKEN'],'only-fixture-token')
        self.assertEqual(result,b'{}')

    def test_worker_has_only_approved_endpoint_and_returns_data(self):
        out=io.BytesIO(); env={'SARAB_PROVIDER_PIPE':'1','SARAB_PROVIDER_TOKEN':'test-token'}
        data=io.BytesIO(json.dumps({'model':groq.DEFAULT_MODEL,'max_completion_tokens':512}).encode())
        def fixture(url,**kw):
            self.assertEqual((url,kw['allowed'],kw['timeout']),(groq.URL,{groq.URL},12))
            return b'fixture-data'
        with self.assertRaisesRegex(deep.Stop,'provider_io_unconfirmed'):
            deep.provider_io('arbitrary',env,io.BytesIO(),io.BytesIO(),transport=fixture)
        deep.provider_io('groq',env,data,out,transport=fixture)
        self.assertEqual(out.getvalue(),b'fixture-data')

    def test_timeout_wrapper_kills_benign_sleep_without_network(self):
        command=deep.provider_command('gemini-story')
        probe=command[:3]+['0.1s',command[4],'-c','import time; time.sleep(4)']
        begin=time.monotonic()
        result=subprocess.run(probe,capture_output=True,timeout=3)
        self.assertNotEqual(result.returncode,0)
        self.assertLess(time.monotonic()-begin,3)
