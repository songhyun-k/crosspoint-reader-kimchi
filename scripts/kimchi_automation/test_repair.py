import tempfile
import unittest
from pathlib import Path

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
        for p in ('../a.cpp','alias','.git/config','scripts/kimchi_automation/watch.py','AGENTS.md','freeink-sdk/.git'):
            self.assertFalse(allowed(self.root,p))
        edits=[{'path':'a.cpp','old':'old','new':'x'},{'path':'other','old':'','new':'x'}]
        with self.assertRaises(ValueError): apply_edits(self.root,{'a.cpp'},{'edits':edits,'report':'why'})
        self.assertEqual((self.root/'a.cpp').read_text(),'old\n')

    def test_requires_explicit_decision_for_markerless_conflict(self):
        with self.assertRaisesRegex(ValueError,'explicit decisions'):
            apply_edits(self.root,{'a.cpp'},{'edits':[],'report':'ok'},['a.cpp'])
        apply_edits(self.root,{'a.cpp'},{'edits':[{'path':'a.cpp','keep':True}],'report':'keep'},['a.cpp'])
        self.assertEqual((self.root/'a.cpp').read_text(),'old\n')

    def test_conflict_excerpt(self):
        text='line\n'*1000+'<<<<<<< HEAD\nkimchi\n=======\nupstream\n>>>>>>> remote\n'+'line\n'*1000
        self.assertIn('kimchi\n=======\nupstream',extract(text,1000))


if __name__ == '__main__': unittest.main()
