import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import pi_repair as mod


class WorkspaceTests(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory(); self.addCleanup(tmp.cleanup)
        self.root=Path(tmp.name).resolve(); self.repo=self.root/'live'; self.repo.mkdir()
        self.work=self.root/'repo'; self.work.mkdir()
        self.git(self.repo,'init','-qb','develop')
        self.git(self.repo,'config','user.name','Test')
        self.git(self.repo,'config','user.email','test@example.invalid')
        (self.repo/'a.cpp').write_text('common\n')
        (self.repo/'korean.yaml').write_text('old\n')
        (self.repo/'platformio.ini').write_text('safe\n')
        self.git(self.repo,'add','.')
        self.git(self.repo,'commit','-qm','fixture')

    def git(self, repo, *args):
        return mod.git(repo,*args).decode().strip()

    def commit(self, line):
        (self.repo/'a.cpp').write_text(line+'\n')
        self.git(self.repo,'commit','-qam',line)

    def test_snapshot_copies_git_stages_but_not_remote_or_local_secrets(self):
        self.git(self.repo,'remote','add','origin','https://example.invalid')
        self.git(self.repo,'checkout','-qb','official'); self.commit('official')
        self.git(self.repo,'checkout','-q','develop'); self.commit('kimchi')
        (self.repo/'local-secret').write_text('not tracked')
        with self.assertRaises(subprocess.CalledProcessError): self.git(self.repo,'merge','official')
        mod.snapshot(self.repo,self.work)
        for stage,line in (('1','common'),('2','kimchi'),('3','official')):
            self.assertEqual(self.git(self.work,'show',f':{stage}:a.cpp'),line)
        self.assertEqual((self.work/'a.cpp').read_bytes(),(self.repo/'a.cpp').read_bytes())
        self.assertEqual(self.git(self.work,'remote'),'')
        self.assertFalse((self.work/'local-secret').exists())
        self.assertNotEqual((self.work/'.git/index').stat().st_ino,(self.repo/'.git/index').stat().st_ino)

    def before(self):
        mod.snapshot(self.repo,self.work)
        return {p:mod._file(self.work,p) for p in mod.tracked(self.repo)}

    def test_direct_changes_and_explicit_new_text_only(self):
        before=self.before()
        (self.work/'a.cpp').write_text('resolved\n')
        (self.work/'new.h').write_text('new\n')
        (self.work/'build.out').write_text('not approved\n')
        changes,report=mod.collect(self.repo,self.work,before,{'a.cpp'},{'report':'merged','add':['new.h']})
        self.assertEqual((set(changes),report),({'a.cpp','new.h'},'merged'))
        self.assertEqual((self.repo/'a.cpp').read_text(),'common\n')

    def test_protected_file_mode_binary_and_deletion_are_rejected(self):
        before=self.before()
        for name,change in (
            ('platformio.ini',lambda p:p.write_text('unsafe\n')),
            ('a.cpp',lambda p:p.chmod(0o755)),
            ('a.cpp',lambda p:p.write_bytes(b'\x00')),
            ('a.cpp',lambda p:p.unlink()),
        ):
            with self.subTest(name=name), self.assertRaises(ValueError):
                change(self.work/name)
                try: mod.collect(self.repo,self.work,before,set(),{'report':'wrong'})
                finally: shutil.copy2(self.repo/name,self.work/name)
        for p in ('../a.cpp','.git/config','.Git/config','scripts//kimchi_automation/watch.py',
                  'freeink-sdk/file','firmware.bin','.github/workflows/release.yml','partitions.csv'):
            self.assertFalse(mod.allowed(self.repo,p))

    def test_symlink_parent_hardlink_and_unresolved_markers_are_rejected(self):
        before=self.before()
        outside=self.root/'outside'; outside.mkdir(); (outside/'new.h').write_text('outside')
        (self.work/'link').symlink_to(outside,target_is_directory=True)
        with self.assertRaises(OSError): mod.collect(self.repo,self.work,before,set(),{'report':'wrong','add':['link/new.h']})
        (self.work/'borrowed').hardlink_to(outside/'new.h')
        with self.assertRaisesRegex(ValueError,'unsafe repair file'):
            mod.collect(self.repo,self.work,before,set(),{'report':'wrong','add':['borrowed']})
        (self.work/'a.cpp').write_text('<<<<<<< ours\n=======\n>>>>>>> theirs\n')
        with self.assertRaisesRegex(ValueError,'conflicted'):
            mod.collect(self.repo,self.work,before,{'a.cpp'},{'report':'wrong'})
        shutil.copy2(self.repo/'a.cpp',self.work/'a.cpp')
        with self.assertRaisesRegex(ValueError,'unresolved'):
            mod.collect(self.repo,self.work,before,{'a.cpp'},{'report':'no keep'})
        self.assertEqual(mod.collect(self.repo,self.work,before,{'a.cpp'}, {'report':'keep','keep':['a.cpp']})[0],{})

    def test_no_model_after_sandbox_failure(self):
        with patch.object(mod,'probe',side_effect=RuntimeError('blocked')), patch.object(mod,'_ask') as ask:
            with self.assertRaisesRegex(RuntimeError,'blocked'):
                mod.repair(self.root,self.repo,{'a.cpp'},'failure','develop','pinned')
        ask.assert_not_called()

    def test_tool_report_wins_over_conversation_and_blank_stdout(self):
        result=self.root/mod.REPORT_FILE
        report={'report':'수리 보고','keep':[],'add':[]}
        result.write_text(json.dumps(report),encoding='utf-8')
        for stdout in ('','Here is the report: ```json\n{}\n```'):
            self.assertEqual(mod.read_reply(self.root,stdout),report)
        result.write_text('broken receipt')
        with self.assertRaisesRegex(ValueError,'invalid JSON'):
            mod.read_reply(self.root,json.dumps(report))

    def test_legacy_final_report_allows_prose_but_not_ambiguous_payloads(self):
        report={'report':'수리 보고','keep':[],'add':[]}; raw=json.dumps(report)
        fenced=f'```json\n{raw}\n```'
        self.assertEqual(mod.read_reply(self.root,raw),report)
        self.assertEqual(mod.read_reply(self.root,'All conflict markers are gone.\n\n'+fenced+'\nDone.'),report)
        for stdout in ('no report',fenced+'\n'+fenced):
            with self.subTest(stdout=stdout),self.assertRaisesRegex(ValueError,'single repair report'):
                mod.read_reply(self.root,stdout)
        (self.root/mod.REPORT_FILE).symlink_to(self.root/'absent')
        with self.assertRaisesRegex(ValueError,'report file'):
            mod.read_reply(self.root,raw)

    def test_timeout_saves_safe_partial_text_and_resumes_exact_stage_only(self):
        source='pinned'; paths={'a.cpp'}
        def timeout(home,directory,lane,source,failure,conflicts,restored):
            self.assertEqual(restored,{})
            work=directory/'repo'
            (work/'a.cpp').write_text('working partial\n')
            (work/'korean.yaml').write_bytes(b'\x00')
            (work/'platformio.ini').write_text('must not be checkpointed\n')
            (work/'untracked.cpp').write_text('temporary\n')
            raise subprocess.TimeoutExpired('pi',mod.REPAIR_TIMEOUT)
        with patch.object(mod,'probe'), patch.object(mod,'_ask',side_effect=timeout):
            with self.assertRaisesRegex(mod.RepairTimeout,'90분 초과; 미검증 수정 1개') as error:
                mod.repair(self.root,self.repo,paths,'failure','develop',source)
        self.assertTrue(error.exception.progress)
        self.assertEqual(paths,{'a.cpp'})
        self.assertEqual((self.repo/'a.cpp').read_text(),'common\n')
        checkpoint=mod.checkpoint_path(self.root,self.repo,'develop',source)
        self.assertEqual(checkpoint.stat().st_mode & 0o777,0o600)
        self.assertNotEqual(checkpoint,mod.checkpoint_path(self.root,self.repo,'develop','other'))
        original=self.git(self.repo,'rev-parse','HEAD')
        self.commit('changed base')
        self.assertNotEqual(checkpoint,mod.checkpoint_path(self.root,self.repo,'develop',source))
        self.git(self.repo,'checkout','--detach',original)

        def resume(home,directory,lane,source,failure,conflicts,restored):
            self.assertEqual(restored,{'a.cpp':'working partial\n'})
            work=directory/'repo'
            self.assertEqual((work/'a.cpp').read_text(),'working partial\n')
            self.assertEqual((work/'platformio.ini').read_text(),'safe\n')
            self.assertEqual((work/'korean.yaml').read_text(),'old\n')
            self.assertFalse((work/'untracked.cpp').exists())
            (work/'a.cpp').write_text('finished\n')
            return {'report':'fixed'}
        with patch.object(mod,'probe'), patch.object(mod,'_ask',side_effect=resume):
            self.assertEqual(mod.repair(self.root,self.repo,paths,'failure','develop',source),'fixed')
        self.assertEqual((self.repo/'a.cpp').read_text(),'finished\n')
        self.assertFalse(checkpoint.exists())

    @unittest.skipUnless(sys.platform=='darwin','uses production macOS sandbox')
    def test_real_sandbox_blocks_egress_host_data_and_git_mutation(self):
        mod.snapshot(self.repo,self.work)
        mod.probe(mod.configure(self.work,self.root),self.root)
        self.assertEqual((self.root/'outside').read_text(),'not visible to Pi\n')
        self.assertEqual((self.work/'platformio.ini').read_text(),'safe\n')
        self.assertEqual(self.git(self.work,'status','--short','--untracked-files=no'),'')


if __name__ == '__main__': unittest.main()
