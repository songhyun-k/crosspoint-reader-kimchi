import os
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

if __package__:
    from . import integrate as mod, pi_repair
else:
    import integrate as mod
    import pi_repair


class IntegrationTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.repo = Path(temp.name)
        env = patch.dict(os.environ, GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM="1")
        env.start()
        self.addCleanup(env.stop)
        self.git("init", "-qb", "develop")
        self.git("config", "user.name", "Test")
        self.git("config", "user.email", "test@example.invalid")
        self.root = self.commit("text", "common\n")
        self.git("checkout", "-qb", "official")
        self.source = self.commit("text", "official\n")
        self.git("checkout", "-q", "develop")
        self.base = self.commit("version", "kimchi\n")
        self.prepare = Mock()
        self.verify = Mock(side_effect=self.verified)
        self.repair = Mock(side_effect=AssertionError("unexpected repair"))

    def git(self, *args):
        return subprocess.run(["git", *args], cwd=self.repo, capture_output=True, text=True,
                              check=True).stdout.strip()

    def commit(self, path, content):
        (self.repo / path).write_text(content)
        self.git("add", path)
        self.git("commit", "-qm", "fixture")
        return self.git("rev-parse", "HEAD")

    def verified(self, repo, sha):
        self.assertEqual(self.git("rev-parse", "HEAD"), sha)
        self.assertEqual(self.git("status", "--porcelain"), "")

    def integrate(self, branch="develop", **kwargs):
        return mod.integrate(self.repo, branch, self.base, self.source, self.prepare,
                             self.verify, self.repair, **kwargs)

    def test_merge_overlay_and_already_included(self):
        self.prepare.side_effect = lambda r: (r / "version").write_text("2\n")
        sha, report = self.integrate()
        self.assertEqual(self.git("show", "-s", "--format=%P", sha), f"{self.base} {self.source}")
        self.assertEqual(self.git("show", "-s", "--format=%s", sha), f"sync(upstream): develop @ {self.source[:7]}")
        self.assertEqual(self.git("show", sha + ":version"), "2")
        self.assertEqual(self.git("rev-parse", "develop"), self.base)
        self.assertEqual(report, "")
        self.base = sha
        self.assertEqual(self.integrate(), (sha, ""))
        self.assertEqual(self.verify.call_count, 2)

    def test_fast_forward_still_records_merge(self):
        self.base = self.root
        sha, _ = self.integrate("sync/upstream-2")
        self.assertEqual(self.git("show", "-s", "--format=%P", sha), f"{self.root} {self.source}")
        self.assertEqual(self.git("show", "-s", "--format=%s", sha), f"sync: upstream-2 @ {self.source[:7]}")

    def test_conflict(self):
        self.base = self.commit("text", "fork\n")
        sync_order = []

        def sync(repo):
            sync_order.append((repo / ".git/MERGE_HEAD").is_file())

        def resolve(repo, paths, failure):
            self.assertEqual(sync_order, [False, True])
            self.assertEqual(paths, {"text"})
            self.assertIn("CONFLICT", failure)
            (repo / "text").write_text("fork + official\n")
            return "combined both edits"

        self.repair.side_effect = resolve
        with patch.object(mod, "_sync_sdk", side_effect=sync):
            sha, report = self.integrate()
        self.assertEqual(self.git("show", sha + ":text"), "fork + official")
        self.assertEqual(report, "combined both edits")

    def test_markers_and_out_of_scope_repair_fail_closed(self):
        self.base = self.commit("text", "fork\n")
        self.repair.side_effect = lambda *_: "did not resolve"
        with self.assertRaises(subprocess.CalledProcessError):
            self.integrate()
        self.git("merge", "--abort")
        self.repair.side_effect = lambda r, *_: (r / "version").write_text("unrelated") and "edited"
        with self.assertRaisesRegex(ValueError, "scope"):
            self.integrate()
        self.verify.assert_not_called()

    def test_verification_repair_once(self):
        self.prepare.side_effect = lambda r: (r / "version").write_text("2\n")
        self.verify.side_effect = [RuntimeError("text mismatch"), RuntimeError("text mismatch"), None]

        def resolve(repo, paths, failure):
            self.assertEqual(paths, {"text"})
            self.assertEqual(failure, "text mismatch")
            (repo / "text").write_text("correct\n")
            return "corrected text"

        self.repair.side_effect = resolve
        sha, report = self.integrate()
        self.assertEqual(self.git("show", "-s", "--format=%P", sha), f"{self.base} {self.source}")
        self.assertEqual(report, "corrected text")
        self.verify.side_effect = RuntimeError("text mismatch")
        with self.assertRaisesRegex(RuntimeError, "text mismatch"):
            self.integrate()
        self.assertEqual(self.repair.call_count, 2)
        self.assertEqual(self.verify.call_count, 6)

    def test_verified_repair_edits_unchanged_tracked_file_in_workspace(self):
        self.base = self.commit('korean.yaml', 'existing keys\n')
        resolution = '새 공식 문구에 맞춰 번역을 추가'

        def check(repo, sha):
            self.verified(repo, sha)
            if 'new key' not in (repo/'korean.yaml').read_text():
                raise RuntimeError('missing Korean key')

        def ask(home, directory, lane, source, failure, conflicts, restored):
            self.assertFalse(restored)
            work=directory/'repo'
            self.assertEqual((self.repo/'korean.yaml').read_text(),'existing keys\n')
            self.assertEqual((work/'korean.yaml').read_text(),'existing keys\n')
            self.assertEqual(pi_repair.git(work,'show','HEAD:korean.yaml'),b'existing keys\n')
            self.assertEqual(pi_repair.git(work,'remote'),b'')
            (work/'korean.yaml').write_text('existing keys\nnew key\n')
            return {'report':resolution}

        self.verify.side_effect = check
        with tempfile.TemporaryDirectory() as home:
            self.repair.side_effect = lambda repo, paths, error: pi_repair.repair(Path(home),repo,paths,error,'develop',self.source)
            with patch.object(pi_repair,'probe'), patch.object(pi_repair,'_ask',side_effect=ask) as queried:
                sha, report = self.integrate()
        self.assertEqual(self.git('show', f'{sha}:korean.yaml'), 'existing keys\nnew key')
        self.assertEqual(self.git('show', '-s', '--format=%P', sha), f'{self.base} {self.source}')
        self.assertEqual(report,resolution)
        self.assertEqual((queried.call_count,self.verify.call_count),(1,3))

    def test_transient_failure_does_not_wake_pi(self):
        self.verify.side_effect = [RuntimeError("test timed out"), None]
        self.integrate()
        self.repair.assert_not_called()
        self.verify.side_effect = [RuntimeError("failed check A"), RuntimeError("failed check B")]
        with self.assertRaises(mod.InfrastructureError):
            self.integrate()
        self.repair.assert_not_called()

    def test_matching_diagnostic_key_allows_repair_despite_different_logs(self):
        if __package__:
            from .verify import CommandFailure
        else:
            from verify import CommandFailure
        key=(('ctest',),8,(('Migration',('missing member',)),))
        self.verify.side_effect=[CommandFailure('run in tmpA',key), CommandFailure('run in tmpB',key), None]
        def fix(repo,paths,reason):
            (repo / 'text').write_text('corrected'); return 'fixed'
        self.repair.side_effect=fix
        self.integrate(); self.repair.assert_called_once()
        self.repair.reset_mock()
        self.verify.side_effect=[CommandFailure('same displayed summary',key),CommandFailure('same displayed summary',('different cause',))]
        with self.assertRaises(mod.InfrastructureError): self.integrate()
        self.repair.assert_not_called()

    def test_infra_skips_repair(self):
        self.verify.side_effect = mod.InfrastructureError("offline")
        with self.assertRaises(mod.InfrastructureError):
            self.integrate()
        self.repair.assert_not_called()

    def test_dirty_invalid_lane_and_symbolic_oid(self):
        for branch in ("master", "sync/a..b", "sync/a:refs/heads/master", mod.FORK):
            with self.subTest(branch=branch), self.assertRaises((ValueError, subprocess.CalledProcessError)):
                self.integrate(branch)
        (self.repo / "mine").touch()
        with self.assertRaisesRegex(ValueError, "dirty"):
            self.integrate()
        self.assertTrue((self.repo / "mine").exists())
        self.source = "official"
        with self.assertRaisesRegex(ValueError, "oid"):
            self.integrate()
        self.assertEqual(self.git("branch", "--show-current"), "develop")

    def test_generated_output(self):
        self.git("checkout", "official")
        self.source = self.commit("firmware.bin", "output")
        with self.assertRaisesRegex(ValueError, "generated"):
            self.integrate()
        self.verify.assert_not_called()

    def test_publish_checks_both_heads_and_targets_only_lane(self):
        sha, _ = self.integrate()
        ref = "refs/heads/develop"
        real = mod._git
        heads = iter([self.root, self.base, self.root, self.base, sha])
        pushes = []

        def offline(repo, *args, **kwargs):
            if args[0] == "ls-remote":
                self.assertEqual(args, ("ls-remote", "--refs", mod.FORK, ref))
                return subprocess.CompletedProcess(args, 0, f"{next(heads)}\t{ref}\n".encode())
            if args[0] == "push":
                pushes.append(args)
                return subprocess.CompletedProcess(args, 0)
            return real(repo, *args, **kwargs)

        with patch.object(mod, "_git", offline):
            with self.assertRaisesRegex(ValueError, "expected base"):
                mod._publish(self.repo, "develop", self.base, sha)
            with self.assertRaises(mod.InfrastructureError):
                mod._publish(self.repo, "develop", self.base, sha)
            mod._publish(self.repo, "develop", self.base, sha)
            self.git("config", "url.https://example.invalid/.pushInsteadOf", mod.FORK)
            with self.assertRaisesRegex(ValueError, "destination"):
                mod._publish(self.repo, "develop", self.base, sha)
        self.assertEqual(pushes, [("push", "--no-follow-tags", "--recurse-submodules=no",
                                   "--no-force", mod.FORK, f"{sha}:{ref}")] * 2)


if __name__ == "__main__":
    unittest.main()
