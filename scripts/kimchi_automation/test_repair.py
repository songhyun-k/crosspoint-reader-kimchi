import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import pi_repair
from pi_repair import allowed, apply_edits, extract


class PacketTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(); self.addCleanup(tmp.cleanup)
        self.root=Path(tmp.name).resolve(); (self.root/'a.cpp').write_text('old\n')

    def test_exact_replacement_and_report(self):
        report=apply_edits(self.root,{'a.cpp'},{'edits':[{'path':'a.cpp','old':'old','new':'new'}],'report':'동작과 근거'})
        self.assertEqual(report,'동작과 근거'); self.assertEqual((self.root/'a.cpp').read_text(),'new\n')

    def test_outside_scope_symlink_and_protected_paths(self):
        (self.root/'alias').symlink_to(self.root/'a.cpp')
        for p in ('../a.cpp','alias','.git/config','.github/workflows/release.yml','AGENTS.md','freeink-sdk/file',
                  'scripts/kimchi_automation/watch.py','scripts//kimchi_automation/watch.py','partitions.csv',
                  'platformio.ini','test/CMakeLists.txt','scripts/check_app_size.py','firmware.bin'):
            self.assertFalse(allowed(self.root,p))
        edits=[{'path':'a.cpp','old':'old','new':'x'},{'path':'other','old':'','new':'x'}]
        with self.assertRaises(ValueError): apply_edits(self.root,{'a.cpp'},{'edits':edits,'report':'why'})
        self.assertEqual((self.root/'a.cpp').read_text(),'old\n')

    def test_requires_explicit_decision_for_markerless_conflict(self):
        with self.assertRaisesRegex(ValueError,'explicit decisions'):
            apply_edits(self.root,{'a.cpp'},{'edits':[],'report':'ok'},['a.cpp'])
        apply_edits(self.root,{'a.cpp'},{'edits':[{'path':'a.cpp','keep':True}],'report':'keep'},['a.cpp'])
        self.assertEqual((self.root/'a.cpp').read_text(),'old\n')

    def init_catalog(self):
        for path in ('b.yaml','untracked.yaml','platformio.ini'):
            (self.root/path).write_text('original\n')
        subprocess.run(['git','init','-q'],cwd=self.root,check=True)
        subprocess.run(['git','add','a.cpp','b.yaml','platformio.ini'],cwd=self.root,check=True)

    def test_unsupplied_edit_first_requests_context_without_applying(self):
        self.init_catalog()
        approved={'a.cpp'}
        proposed={'edits':[{'path':'b.yaml','old':'original','new':'correct'}],'report':'fix'}
        supplied=[]
        def answer(home,prompt,packet,timeout):
            self.assertEqual((self.root/'b.yaml').read_text(),'original\n')
            self.assertNotIn('platformio.ini',packet['catalog'])
            self.assertNotIn('untracked.yaml',packet['catalog'])
            supplied.append(set(packet['files']))
            return proposed
        with patch.object(pi_repair,'_ask',side_effect=answer):
            self.assertEqual(pi_repair.repair(self.root,self.root,approved,'failure','develop','sha'),'fix')
        self.assertEqual(supplied,[{'a.cpp'},{'a.cpp','b.yaml'}])
        self.assertEqual(approved,{'a.cpp','b.yaml'})
        self.assertEqual((self.root/'b.yaml').read_text(),'correct\n')

    def test_catalog_rejects_protected_untracked_and_repeated_requests(self):
        self.init_catalog()
        for name in ('platformio.ini','untracked.yaml','b.yaml'):
            approved={'a.cpp'}
            with self.subTest(path=name), patch.object(pi_repair,'_ask',return_value={'read_files':[name]}):
                with self.assertRaisesRegex(ValueError,'eligible repo repair scope'):
                    pi_repair.repair(self.root,self.root,approved,'failure','develop','sha')
            self.assertEqual(approved,{'a.cpp'})
            self.assertEqual((self.root/name).read_text(),'original\n')

    def test_file_request_budget_is_visible_and_enforced(self):
        self.init_catalog()
        approved={'a.cpp'}
        for name in ('c.json','d.h'):
            (self.root/name).write_text('original\n')
        subprocess.run(['git','add','c.json','d.h'],cwd=self.root,check=True)
        choices=iter(['b.yaml','c.json','d.h'])
        remaining=[]
        def ask(home,prompt,packet,timeout):
            remaining.append(packet['file_requests_remaining'])
            return {'read_files':[next(choices)]}
        with patch.object(pi_repair,'_ask',side_effect=ask):
            with self.assertRaisesRegex(ValueError,'budget'):
                pi_repair.repair(self.root,self.root,approved,'failure','develop','sha')
        self.assertEqual(remaining,[2,1,0])
        self.assertEqual(approved,{'a.cpp'})

    def test_non_conflict_cannot_delete_whole_file(self):
        with self.assertRaisesRegex(ValueError,'deletion'):
            apply_edits(self.root,{'a.cpp'},{'edits':[{'path':'a.cpp','delete':True}],'report':'delete'})
        self.assertTrue((self.root/'a.cpp').exists())

    def test_conflict_excerpt(self):
        text='line\n'*1000+'<<<<<<< HEAD\nkimchi\n=======\nupstream\n>>>>>>> remote\n'+'line\n'*1000
        self.assertIn('kimchi\n=======\nupstream',extract(text,1000))


if __name__ == '__main__': unittest.main()
