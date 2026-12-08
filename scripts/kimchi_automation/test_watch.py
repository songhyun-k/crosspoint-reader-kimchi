import json
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

import watch as w
from notify import deliver
from publish import NAMES


class WatchTests(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory(); self.addCleanup(tmp.cleanup)
        self.home=Path(tmp.name).resolve(); self.state=self.home/'state'/'ledger.json'
        for name,value in [('HOME',self.home),('STATE',self.state),('REPO',self.home/'repo')]:
            p=patch.object(w,name,value); p.start(); self.addCleanup(p.stop)

    def test_bootstrap_baselines_all_public_releases_and_only_plans_new_events(self):
        tags={'2.0.0':'s','2.1.0rc':'r'}; releases=[(10,'2.0.0',False,'a'),(11,'2.1.0rc',True,'b')]
        data=({'master':'s','release/2.1':'r'}, {'master':'m'}, tags, {}, releases, '2.0.0')
        self.stub('refresh',return_value=data); self.stub('tag_oids',return_value=tags)
        self.stub('ancestor',return_value=True)
        with patch('builtins.print') as log:
            w.process('init'); w.process('plan'); log.assert_not_called()
            tags['2.1.0rc2']='r2'; releases.append((12,'2.1.0rc2',True,'c'))
            w.process('init')  # Existing ledger: do not baseline a newly arrived RC.
            self.assertEqual(log.call_args.args[0],'rc sync/upstream-2.1.0rc ← r2 2.1.0-kimchi.0rc2')
        ledger=json.loads(self.state.read_text())
        self.assertEqual([(j.release_id,j.kind) for j in w.release_jobs(releases,tags,tags,ledger)],[('12','rc')])
        # A real publication of the final tag is distinct, even at an already-seen SHA.
        tags['2.1.0']='r'; ledger['tags']['2.1.0']=ledger['tag_oids']['2.1.0']='r'
        releases.remove((11,'2.1.0rc',True,'b')); releases.append((11,'2.1.0',False,'d'))
        self.assertEqual([(j.kind,j.lane) for j in w.release_jobs(releases,tags,tags,ledger)],
                         [('rc','sync/upstream-2.1.0rc'),('stable','sync/upstream-2.1.0')])

    def test_rc_base_is_existing_rc_and_stable_can_build_on_it(self):
        rc='sync/upstream-2.1.0rc'; refs={'master':'m',rc:'r'}
        self.stub('compatible',return_value=True); self.stub('configured',return_value='2.0.0-kimchi.0')
        for lane,kind in [(rc,'rc'),('sync/upstream-2.1.0','stable')]:
            self.assertEqual(w.verified_base(w.Job(lane,'u',kind,'2.1.0-kimchi.0'),{},refs,{}),'r')

    def test_previously_completed_shared_branch_rc_is_not_replayed_on_upgrade(self):
        tags={'2.1.0rc':'u1','2.1.0rc2':'u2'}
        ledger={'historical':[],'tags':tags,'tag_oids':tags,'results':{'sync/upstream-2.1.0:rc:1:u1':'c1'}}
        events=[(1,'2.1.0rc',True,'a'),(2,'2.1.0rc2',True,'b')]
        jobs=list(w.release_jobs(events,tags,tags,ledger))
        self.assertEqual([(j.lane,j.upstream_tag) for j in jobs],[('sync/upstream-2.1.0rc','2.1.0rc2')])

    def test_moved_tag_does_not_suppress_other_lane_or_republish(self):
        tags={'2.1.0rc':'original','v2.2.0-rc-2':'new'}
        ledger={'historical':['8'],'tags':tags,'tag_oids':tags,'results':{}}
        releases=[(8,'2.1.0rc',True,'a'),(9,'v2.2.0-rc-2',True,'b')]
        jobs=list(w.release_jobs(releases,tags,{**tags,'2.1.0rc':'new annotation, same commit'},ledger))
        self.assertEqual([j.tag for j in jobs],['2.2.0-kimchi.0rc2']); self.assertEqual(len(list((self.home/'outbox').iterdir())),1)

    def test_old_ledger_pins_pre_fetch_annotation_without_baselining_missed_release(self):
        tags={'2.0.0':'s','1.9.1':'u'}; releases=[(1,'2.0.0',False,'a'),(2,'1.9.1',False,'b')]
        w.write_json(self.state,{'historical':['1'],'tags':{'2.0.0':'s'},'observed':{},'errors':{},'results':{}})
        self.stub('tag_oids',side_effect=[{'2.0.0':'old'},{**tags,'2.0.0':'new'}])
        self.stub('refresh',side_effect=[w.InfrastructureError('interrupted'),({}, {}, tags, {}, releases,'2.0.0')])
        with self.assertRaises(w.InfrastructureError): w.process('plan')
        with patch('builtins.print') as log: w.process('plan')
        ledger=json.loads(self.state.read_text()); self.assertEqual(ledger['tag_oids']['2.0.0'],'old')
        self.assertEqual(ledger['historical'],['1']); self.assertIn('1.9.1',log.call_args.args[0])
        self.assertEqual(len(list((self.home/'outbox').iterdir())),1)

    def test_release_and_branch_same_sha_are_independent_events(self):
        tags={'2.1.0rc':'s','2.1.0':'s'}
        jobs=list(w.release_jobs([(12,'2.1.0rc',True,'a'),(13,'2.1.0',False,'b')],tags,tags,
                                 {'historical':[],'tags':tags,'tag_oids':tags,'results':{}}))
        self.assertEqual({(j.kind,j.tag) for j in jobs},{('rc','2.1.0-kimchi.0rc'),('stable','2.1.0-kimchi.0')})

    def test_maintenance_patch_never_bases_on_newer_master(self):
        job=w.Job('sync/upstream-2.1.1','u','stable','2.1.1-kimchi.0')
        with patch.object(w,'configured',return_value='3.0.0-kimchi.0'),patch.object(w,'git',return_value='b'),patch.object(w,'ancestor',return_value=True):
            self.assertEqual(w.verified_base(job,{'develop':'d'},{'master':'m'},{'2.1.0-kimchi.0':'old','3.0.0-kimchi.0':'m'}),'old')
            with self.assertRaises(ValueError): w.verified_base(job,{'develop':'d'},{'master':'m'},{})

    def stub(self,name,**kwargs):
        p=patch.object(w,name,**kwargs); self.addCleanup(p.stop); return p.start()

    def worker(self):
        remote={'master':'m'}; tags={'2.1.0rc':'u1','2.1.0rc2':'u2'}
        data=({'master':'bad-version'},remote,tags,{},[(1,'2.1.0rc',True,'a'),(2,'2.1.0rc2',True,'b')],'2.0.0')
        self.stub('refresh',return_value=data); self.stub('tag_oids',return_value=tags)
        self.stub('recover'); self.stub('check_checkout'); self.stub('git',return_value='')
        self.stub('branch_version',side_effect=ValueError('unsupported branch version'))
        self.stub('verified_base',side_effect=lambda j,b,r,t:r.get(j.lane,'m'))
        self.stub('ancestor',side_effect=lambda a,b:a==b or (a,b) in
                  [('m','c1'),('u1','c1'),('c1','c2'),('u2','c2')])
        def merge(repo,lane,base,source,overlay,gate,repair,*,push):
            self.assertFalse(push); sha={'u1':'c1','u2':'c2'}[source]; gate(repo,sha); return sha,'병합 근거'
        self.merges=self.stub('integrate',side_effect=merge)
        def verify(repo,sha,kind,version,directory):
            directory.mkdir(parents=True)
            for name in NAMES: (directory/name).write_bytes((sha+name).encode())
        self.check=self.stub('verify',side_effect=verify)
        self.push=self.stub('_publish'); self.release=self.stub('publish',return_value='fork URL')
        w.write_json(self.state,{'tags':{},'observed':{},'errors':{},'historical':[],'results':{}})
        return remote

    def test_develop_resumes_one_progressing_tip_without_retrying_its_descendant(self):
        branches={'develop':'u3'}; remote={'develop':'base','master':'master'}
        self.stub('refresh',return_value=(branches,remote,{}, {}, [], '2.0.0'))
        self.stub('tag_oids',return_value={}); self.stub('recover'); self.stub('check_checkout')
        checkout=self.stub('git',return_value=''); self.stub('branch_version',return_value='2.1.0-kimchi.0')
        self.stub('ancestor',side_effect=lambda a,b: a==b or (a,b)==('u3','u4'))
        candidate=self.stub('candidate',side_effect=[w.RepairTimeout(2,True),w.RepairTimeout(2,False),('fixed','report')])
        push=self.stub('_publish')
        w.write_json(self.state,{'historical':[],'tags':{},'observed':{},'errors':{},'results':{}})
        (self.state.parent/'live').touch()
        with patch.object(w.time,'time',return_value=100): w.process('work')
        self.assertEqual(candidate.call_count,1); push.assert_not_called()
        self.assertEqual(json.loads(self.state.read_text())['develop_repair'],{'base':'base','source':'u3'})
        branches['develop']='u4'
        with patch.object(w.time,'time',return_value=699): w.process('work')
        self.assertEqual(candidate.call_count,1)  # no competing attempt while the checkpoint is cooling down
        with patch.object(w.time,'time',return_value=700): w.process('work')
        self.assertEqual(candidate.call_count,2); push.assert_not_called()
        self.assertNotIn('develop_repair',json.loads(self.state.read_text()))
        with patch.object(w.time,'time',return_value=701): w.process('work')
        self.assertEqual([call.args[0].source for call in candidate.call_args_list],['u3','u3','u4'])
        self.assertTrue(all(c.args[0]=='status' for c in checkout.call_args_list))
        push.assert_called_once_with(w.REPO,'develop','base','fixed')

    def test_interrupted_release_reuses_pin_after_rc2_and_bad_branch(self):
        remote=self.worker(); (self.state.parent/'live').touch()
        def check_pin(repo,lane,base,sha):
            rid={'c1':'1','c2':'2'}[sha]; pin=json.loads(self.state.read_text())['candidates'][rid]
            self.assertEqual((pin['sha'],pin['base'],pin['report']),(sha,base,'병합 근거'))
            self.assertEqual(pin['assets'],w.artifact_hashes(self.home/'artifacts'/sha/'rc'))
        self.push.side_effect=check_pin
        self.release.side_effect=[RuntimeError('upload interrupted'),'RC2 URL','RC1 URL']
        with patch.object(w.time,'time',return_value=1): w.process('work')
        self.assertEqual(remote['sync/upstream-2.1.0rc'],'c2')
        self.assertNotIn('sync/upstream-2.1.0',remote)
        errors=json.loads(self.state.read_text())['errors']
        self.assertTrue(any('bad-version' in key for key in errors))
        first=self.release.call_args_list[0]; self.assertEqual(first.kwargs,{'release_id':1})
        # Fail closed even if the per-SHA sidecar and directory were both replaced.
        assets=first.args[-1]; file=assets/'LICENSE'; original=file.read_bytes(); file.write_text('replacement')
        w.write_json(assets.with_suffix('.json'),w.artifact_hashes(assets))
        with patch.object(w.time,'time',return_value=30000): w.process('work')
        self.assertEqual(self.release.call_count,2)
        file.write_bytes(original)
        with patch.object(w.time,'time',return_value=60000): w.process('work')
        self.assertEqual(self.release.call_args,first); self.assertEqual(self.push.call_count,2)
        self.assertEqual(self.merges.call_count,2); self.assertEqual(self.check.call_count,2)
        self.assertEqual(remote['sync/upstream-2.1.0rc'],'c2')

    def test_arm_requires_new_full_gate_then_waits_until_next_invocation(self):
        self.worker(); arm=self.state.parent/'arm-on-pass'; live=self.state.parent/'live'; arm.touch()
        cached=self.home/'artifacts/c1/rc'; verify=self.check.side_effect
        verify(w.REPO,'c1','rc','2.1.0-kimchi.0',cached); w.write_json(cached.with_suffix('.json'),w.artifact_hashes(cached))
        self.check.side_effect=w.InfrastructureError('offline')
        with patch.object(w.time,'time',return_value=1): w.process('work'); w.process('work')
        self.assertEqual(self.check.call_count,1); self.assertFalse(live.exists()); self.assertTrue(arm.exists())
        with patch.object(w.time,'time',return_value=602): w.process('work')
        notices=list((self.home/'outbox').iterdir()); self.assertEqual(len(notices),1)
        self.check.side_effect=verify
        with patch.object(w.time,'time',return_value=1203),patch('builtins.print'): w.process('work')
        self.assertTrue(live.exists()); self.assertFalse(arm.exists()); self.push.assert_not_called(); self.release.assert_not_called()
        self.assertEqual(self.check.call_args.args[2],'rc'); self.assertNotEqual(self.check.call_args.args[-1],cached)
        self.assertIn('실기 검사: 미실시',notices[0].read_text())
        self.assertEqual(json.loads(self.state.read_text())['candidates']['1']['sha'],'c1')
        with patch.object(w.time,'time',return_value=1805): w.process('work')
        self.assertEqual(self.release.call_args_list[0].args[1],'c1')
        self.assertEqual(self.check.call_args_list[-1].args[1],'c2')  # only RC2 needed another build

    def test_failed_first_branch_push_does_not_orphan_earlier_rc(self):
        self.worker(); (self.state.parent/'live').touch()
        self.push.side_effect=w.InfrastructureError('push interrupted')
        with patch.object(w.time,'time',return_value=1): w.process('work')
        self.assertEqual(self.check.call_count,1); self.release.assert_not_called()
        self.push.side_effect=None
        with patch.object(w.time,'time',return_value=800): w.process('work')
        self.assertEqual([c.args[1] for c in self.release.call_args_list],['c1','c2'])

    def test_crash_between_pin_and_arming_does_not_rebuild(self):
        self.worker(); arm=self.state.parent/'arm-on-pass'; live=self.state.parent/'live'; arm.touch()
        original=Path.replace
        def interrupt(path,target):
            if path==arm: raise KeyboardInterrupt
            return original(path,target)
        with patch.object(Path,'replace',interrupt), patch('builtins.print'), self.assertRaises(KeyboardInterrupt): w.process('work')
        self.assertTrue(arm.exists()); self.assertFalse(live.exists()); self.assertEqual(self.check.call_count,1)
        self.stub('obj',return_value='c1')
        w.process('work')
        self.assertTrue(live.exists()); self.assertFalse(arm.exists()); self.assertEqual(self.check.call_count,1)
        self.push.assert_not_called(); self.release.assert_not_called()

    def test_latest_stable_merges_compatible_master_locally_before_gate(self):
        job=w.Job('sync/upstream-2.1.0','official','stable','2.1.0-kimchi.0')
        anc=self.stub('ancestor',side_effect=lambda a,b:b=='final')
        compat=self.stub('compatible',return_value=False)
        def merge(repo,lane,base,source,overlay,gate,repair,*,push):
            self.assertFalse(push); sha='local' if source=='master' else 'final'; gate(repo,sha); return sha,source
        merges=self.stub('integrate',side_effect=merge); check=self.stub('verify'); self.stub('artifact_hashes',return_value={})
        with self.assertRaisesRegex(ValueError,'incompatible'): w.candidate(job,'lane','master',True,{},False)
        merges.assert_not_called(); compat.return_value=True
        self.assertEqual(w.candidate(job,'lane','master',True,{},False),('final','master\nofficial'))
        self.assertEqual([c.args[2:4] for c in merges.call_args_list],[('lane','master'),('local','official')])
        self.assertEqual([c.args for c in anc.call_args_list[-3:]],[('lane','final'),('official','final'),('master','final')])
        check.assert_called_once()

    def test_recover_empty_merge_and_sdk_pin_only_with_active_record(self):
        def git(repo,*args):
            return subprocess.check_output(['git','-c','user.name=fixture','-c','user.email=f@localhost','-c','commit.gpgsign=false',
                        '-c','core.hooksPath=/dev/null','-C',repo,*args],text=True,stderr=subprocess.PIPE).strip()
        sdk=self.home/'dep'; sdk.mkdir(); git(sdk,'init'); f=sdk/'f'; f.write_text('a'); git(sdk,'add','f'); git(sdk,'commit','-m','a')
        first=git(sdk,'rev-parse','HEAD'); f.write_text('b'); git(sdk,'commit','-am','b')
        repo=w.REPO; repo.mkdir(); git(repo,'init'); git(repo,'-c','protocol.file.allow=always','submodule','add',str(sdk),'sdk')
        git(repo,'commit','-m','pin'); git(repo/'sdk','checkout','--detach',first)
        merge=repo/'.git/MERGE_HEAD'; merge.touch(); (repo/'notes').write_text('recover me')
        w.recover(); self.assertTrue(merge.exists()); self.assertTrue((repo/'notes').exists())
        active=self.state.parent/'active.json'; w.write_json(active,{'key':'job'}); w.recover()
        self.assertFalse(active.exists()); self.assertFalse(merge.exists()); self.assertEqual(git(repo,'status','--porcelain'),'')
        self.assertEqual(git(repo,'show','stash^3:notes'),'recover me')
        self.assertIn(first,git(repo/'sdk','for-each-ref','--format=%(objectname)','refs/kimchi-recovery/'))
        # A merge with no tracked or untracked changes still needs recovery.
        merge.touch(); w.write_json(active,{'key':'job'}); w.recover(); self.assertFalse(merge.exists())

    def test_no_dm_target_never_guesses_a_recipient(self):
        w.notice('e','message'); w.notice('e','message'); deliver(self.home)
        self.assertEqual(len(list((self.home/'outbox').iterdir())),1)
        (self.home/'dm-target').write_text('slack:C0123')
        with self.assertRaises(ValueError): deliver(self.home)


if __name__=='__main__': unittest.main()
