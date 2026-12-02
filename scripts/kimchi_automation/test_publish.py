"""Offline release state-machine tests; no git writes, credentials or network."""

import hashlib
import io
import json
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch
from urllib.error import HTTPError

if __package__:
    from . import publish as p
else:
    import publish as p


SHA, BASE, OFFICIAL = (n * 40 for n in "abc")
RELEASE_ID = 281


class FakeGitHub:
    def __init__(self):
        self.release = self.ref = None
        self.latest = "2.9.0-kimchi.0"
        self.master = BASE
        self.comparison = "ahead"
        self.writes = []
        self.files = {}
        self.downloads = 0
        self.digest_available = True
        self.interrupt_upload = False
        self.deny_master = False

    def gh(self, *args, data=None, optional=False):
        if args[:2] == ("release", "upload"):
            assert args[2] == self.release["tag_name"] and args[-2:] == ("--repo", "github.com/" + p.FORK)
            assert self.release["draft"] and self.ref["object"]["sha"] == SHA
            for arg in args[3:-2]:
                path = Path(arg)
                blob = path.read_bytes()
                assert path.name not in self.files
                self.writes.append(path.name)
                self.files[path.name] = blob
                self.release["assets"].append({"id": len(self.files), "name": path.name, "state": "uploaded",
                    "size": len(blob), "digest": "sha256:" + hashlib.sha256(blob).hexdigest() if self.digest_available else None})
                if self.interrupt_upload:
                    raise RuntimeError("Upload interrupted")
            return b""
        assert args[:3] == ("api", "--hostname", "github.com")
        repo = "repos/" + p.FORK
        assert args[3] == repo or args[3].startswith(repo + "/")
        path = args[3][len(repo):].lstrip("/")
        if args[-2:] == ("-H", "Accept: application/octet-stream"):
            self.downloads += 1
            assert path.startswith("releases/assets/")
            return next(self.files[a["name"]] for a in self.release["assets"] if a["id"] == int(path.split("/")[-1]))
        assert args[4] == "-X"
        method = args[5]
        if method in ("POST", "PATCH"):
            assert args[6:] == ("--input", "-")
            self.writes.append((method, path))
        if path == "":
            out = {"full_name": p.FORK, "permissions": {"push": True}}
        elif path == "releases?per_page=100":
            assert args[6:] == ("--paginate", "--slurp")
            out = [[], [self.release] if self.release else []]
        elif path == "releases/latest":
            out = {"tag_name": self.latest} if self.latest else None
        elif path == "git/ref/heads/master":
            out = {"object": {"sha": self.master}}
        elif path == f"compare/{self.master}...{SHA}?per_page=1":
            out = {"status": self.comparison}
        elif path == "git/refs/heads/master":
            assert method == "PATCH" and data == {"sha": SHA, "force": False}
            assert self.release["draft"] is False and self.latest == self.release["tag_name"]
            if self.deny_master:
                raise RuntimeError("Branch protection")
            self.master = SHA
            out = {"object": {"sha": SHA}}
        elif path.startswith("git/ref/tags/"):
            out = self.ref
        elif path == "git/refs":
            assert self.ref is None and method == "POST" and data["sha"] == SHA
            self.ref = out = {"ref": data["ref"], "object": {"sha": SHA, "type": "commit"}}
        elif path == "releases":
            assert self.release is None and self.ref and method == "POST"
            assert data["draft"] is True and data["make_latest"] == "false" and p.MARKER in data["body"]
            self.release = out = dict(data, id=17, assets=[], html_url=None)
        elif path == "releases/17":
            out = self.release
            if method == "PATCH":
                assert out["draft"] is True and data["draft"] is False and self.files.keys() == p.NAMES
                out.update(data, html_url=f"https://github.com/{p.FORK}/releases/tag/{out['tag_name']}")
                if data["make_latest"] == "true":
                    assert not out["prerelease"]
                    self.latest = out["tag_name"]
        else:
            raise AssertionError(args)
        if out is None:
            assert optional
            return None
        return json.dumps(out).encode()


class ReleaseTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.assets = Path(self.temp.name)
        for name in p.NAMES:
            (self.assets / name).write_bytes(name.encode())
        self.github = FakeGitHub()
        self.release_id = RELEASE_ID
        self.official = dict(id=RELEASE_ID, tag_name="2.10.0", prerelease=False, draft=False,
                             published_at="2026-12-01T12:30:00Z")
        self.official_latest = self.official
        for name, kwargs in [("_gh", {"side_effect": self.github.gh}), ("urlopen", {"side_effect": self.upstream_get}),
                             ("_candidate", {"return_value": None})]:
            mock = patch.object(p, name, **kwargs)
            self.addCleanup(mock.stop)
            mock.start()

    def upstream_get(self, url, timeout):
        root = "https://api.github.com/repos/crosspoint-reader/crosspoint-reader/"
        if url == root + f"releases/{self.release_id}":
            data = self.official
        elif url == root + "releases/latest":
            data = self.official_latest
        else:
            self.assertTrue(url.startswith(root + "git/ref/tags/"), url)
            data = {"ref": "refs/tags/" + url.split("/")[-1], "object": {"sha": OFFICIAL}}
        if data is None:
            raise HTTPError(url, 404, "Not Found", {}, io.BytesIO())
        return io.BytesIO(json.dumps(data).encode())

    def publish(self, upstream="2.10.0", rc=False, latest=True, release_id=RELEASE_ID):
        tag = p.parse_release(upstream, rc)[1]
        return p.publish(self.assets, SHA, tag, upstream, rc, latest, self.assets, release_id=release_id)

    def test_parser(self):
        for upstream, rc, suffix in [("v1.5.0", False, ""), ("1.5.0rc", True, "rc"),
                                     ("1.5.0rc2", True, "rc2"), ("v1.5.0-rc-4", True, "rc4"),
                                     ("1.5.0rc1", True, "rc1"), ("1.5.0rc10", True, "rc10")]:
            self.assertEqual(p.parse_release(upstream, rc), ("1.5.0-kimchi.0", "1.5.0-kimchi.0" + suffix))
        for tag in ("v2.0", "fonts-2.0.0", "2.0.0-kimchi.0", "2.0.0rc0", "2.0.0rc02", "2.0.0\n", "1.2.3/other", "01.2.0", "4294967296.0.0"):
            for rc in (True, False):
                with self.assertRaises(ValueError):
                    p.parse_release(tag, rc)
        for tag, rc in [("2.0.0rc", False), ("2.0.0", True)]:
            with self.assertRaises(ValueError):
                p.parse_release(tag, rc)

    def test_publish_and_public_replay(self):
        url = self.publish()
        self.assertEqual(url, f"https://github.com/{p.FORK}/releases/tag/2.10.0-kimchi.0")
        self.assertEqual(self.github.master, SHA)
        self.assertEqual(self.github.latest, "2.10.0-kimchi.0")
        self.github.writes.clear()
        self.assertEqual(self.publish(), url)
        self.assertEqual(self.github.writes, [])
        self.assertEqual(self.github.downloads, 0)

    def test_resume_hidden_partial_draft(self):
        self.github.interrupt_upload = True
        with self.assertRaisesRegex(RuntimeError, "interrupted"):
            self.publish()
        self.assertTrue(self.github.release["draft"])
        self.github.interrupt_upload = False
        self.publish()
        self.assertCountEqual([w for w in self.github.writes if isinstance(w, str)], p.NAMES)
        self.assertEqual(self.github.writes.count(("POST", "releases")), 1)

    def test_rc_maintenance_or_opt_out_never_moves_latest_or_master(self):
        for tag, rc, latest in [("v3.0.0-rc-4", True, True), ("2.8.9", False, True), ("3.0.0", False, False)]:
            self.github.release = self.github.ref = None
            self.github.files.clear()
            self.official.update(tag_name=tag, prerelease=rc)
            self.official_latest = None
            self.publish(tag, rc, latest)
            self.assertEqual(self.github.release["make_latest"], "false")
            self.assertEqual(self.github.latest, "2.9.0-kimchi.0")
            self.assertEqual(self.github.master, BASE)

    def test_withdrawn_or_replaced_rc_before_publication(self):
        rc = dict(self.official, tag_name="2.10.0rc1", prerelease=True)
        for changed in [None, dict(rc, draft=True), dict(rc, published_at=None), dict(rc, prerelease=False),
                        dict(rc, tag_name="v2.10.0rc1"), dict(rc, id=RELEASE_ID + 1)]:
            with self.subTest(changed=changed):
                self.official = changed
                with self.assertRaisesRegex(RuntimeError, "HTTP 404" if changed is None else "Official release"):
                    self.publish(rc["tag_name"], True, False)
                self.assertFalse(self.github.writes)

    def test_withdrawn_rc_during_upload_leaves_only_draft(self):
        self.official.update(tag_name="2.10.0rc1", prerelease=True)

        def upstream(url, timeout):
            if self.github.files:
                self.official["draft"] = True
            return self.upstream_get(url, timeout)

        with patch.object(p, "urlopen", side_effect=upstream), self.assertRaisesRegex(RuntimeError, "Official release"):
            self.publish("2.10.0rc1", True, False)
        self.assertTrue(self.github.release["draft"])
        self.assertEqual(self.github.master, BASE)
        self.assertEqual(self.github.latest, "2.9.0-kimchi.0")

    def test_stale_latest_after_build_blocks_promotion(self):
        # Even the same tag on a newly created official release is not the candidate.
        self.official_latest = dict(self.official, id=RELEASE_ID + 1)
        with self.assertRaisesRegex(RuntimeError, "Official release"):
            self.publish()
        self.assertFalse(self.github.writes)

    def test_latest_changes_during_upload_then_retry_as_maintenance(self):
        def upstream(url, timeout):
            if self.github.files:
                self.official_latest = dict(self.official, tag_name="3.0.0", id=RELEASE_ID + 1)
            return self.upstream_get(url, timeout)

        with patch.object(p, "urlopen", side_effect=upstream), self.assertRaisesRegex(RuntimeError, "Official release"):
            self.publish()
        self.assertTrue(self.github.release["draft"])
        self.github.writes.clear()
        self.publish(latest=False)
        self.assertEqual(self.github.writes, [("PATCH", "releases/17")])
        self.assertEqual(self.github.latest, "2.9.0-kimchi.0")
        self.assertEqual(self.github.master, BASE)

    def test_latest_changes_after_public_flip_blocks_master_and_replay(self):
        def upstream(url, timeout):
            if self.github.release and not self.github.release["draft"]:
                self.official_latest = dict(self.official, id=RELEASE_ID + 1)
            return self.upstream_get(url, timeout)

        with patch.object(p, "urlopen", side_effect=upstream), self.assertRaisesRegex(RuntimeError, "Official release"):
            self.publish()
        self.assertFalse(self.github.release["draft"])
        self.assertEqual(self.github.master, BASE)
        self.github.writes.clear()
        with self.assertRaisesRegex(RuntimeError, "Official release"):
            self.publish()
        self.assertFalse(self.github.writes)

    def test_recreated_official_release_cannot_adopt_existing_draft(self):
        self.github.interrupt_upload = True
        with self.assertRaisesRegex(RuntimeError, "interrupted"):
            self.publish()
        self.github.writes.clear()
        self.release_id += 1
        self.official["id"] = self.release_id
        with self.assertRaisesRegex(RuntimeError, "mismatched release"):
            self.publish(release_id=self.release_id)
        self.assertFalse(self.github.writes)

    def test_missing_digest_downloads_but_bad_digest_never_falls_back(self):
        self.github.digest_available = False
        self.publish()
        self.assertGreaterEqual(self.github.downloads, len(p.NAMES))
        self.github.release["assets"][0]["digest"] = "sha256:" + "0" * 64
        with self.assertRaisesRegex(RuntimeError, "SHA-256 mismatch"):
            self.publish()

    def test_wrong_remote_digest_in_partial_draft_stops_before_upload(self):
        self.github.interrupt_upload = True
        with self.assertRaisesRegex(RuntimeError, "interrupted"):
            self.publish()
        self.github.release["assets"][0]["digest"] = "sha256:" + "0" * 64
        self.github.writes.clear()
        with self.assertRaisesRegex(RuntimeError, "SHA-256 mismatch"):
            self.publish()
        self.assertFalse(self.github.writes)
        self.assertTrue(self.github.release["draft"])

    def test_changed_latest_during_upload_leaves_draft(self):
        with patch.object(p, "_latest", side_effect=[self.github.latest, "3.0.0-kimchi.0"]):
            with self.assertRaisesRegex(RuntimeError, "Latest release changed"):
                self.publish()
        self.assertTrue(self.github.release["draft"])
        self.assertEqual(self.github.master, BASE)

    def test_public_missing_asset_not_repaired(self):
        self.publish()
        self.github.release["assets"].pop()
        self.github.writes.clear()
        with self.assertRaisesRegex(RuntimeError, "missing assets"):
            self.publish()
        self.assertFalse(self.github.writes)

    def test_diverged_master_blocks_release_and_replay_recovers_failed_ff(self):
        self.github.comparison = "diverged"
        with self.assertRaisesRegex(RuntimeError, "fast-forward"):
            self.publish()
        self.assertFalse(self.github.writes)
        self.github.comparison, self.github.deny_master = "ahead", True
        with self.assertRaisesRegex(RuntimeError, "Branch protection"):
            self.publish()
        self.github.writes.clear()
        self.github.deny_master = False
        self.publish()
        self.assertEqual(self.github.writes, [("PATCH", "git/refs/heads/master")])
        self.github.master, self.github.comparison = "d" * 40, "behind"
        self.github.writes.clear()
        self.publish()
        self.assertFalse(self.github.writes)

    def test_moved_or_deleted_tag_not_recreated_for_release(self):
        self.publish()
        self.github.writes.clear()
        self.github.ref["object"]["sha"] = BASE
        with self.assertRaisesRegex(RuntimeError, "points elsewhere"):
            self.publish()
        self.github.ref = None
        with self.assertRaisesRegex(RuntimeError, "disappeared"):
            self.publish()
        self.assertFalse(self.github.writes)

    def test_upstream_tag_change_during_upload_stops_before_publication(self):
        with patch.object(p, "_official_ref", side_effect=[OFFICIAL, OFFICIAL, OFFICIAL, BASE]):
            with self.assertRaisesRegex(RuntimeError, "tag moved"):
                self.publish()
        self.assertTrue(self.github.release["draft"])
        self.assertEqual(self.github.master, BASE)

    def test_refuse_local_missing_or_changed_asset_and_unmanaged_notes(self):
        (self.assets / "LICENSE").unlink()
        with self.assertRaisesRegex(RuntimeError, "nine firmware"):
            self.publish()
        self.assertFalse(self.github.writes)
        (self.assets / "LICENSE").write_text("license")
        self.publish()
        self.github.writes.clear()
        (self.assets / "LICENSE").write_text("LICENSE")
        with self.assertRaisesRegex(RuntimeError, "mismatched"):
            self.publish()
        self.github.release["body"] = "manual"
        (self.assets / "LICENSE").write_text("license")
        with self.assertRaisesRegex(RuntimeError, "Unmanaged"):
            self.publish()
        self.assertFalse(self.github.writes)


class GuardTest(unittest.TestCase):
    def test_candidate_checks_pinned_blobs_and_official_ancestry(self):
        workflow = (Path(p.__file__).resolve().parents[2] / p.WORKFLOW).read_bytes()
        outputs = [f"https://github.com/{p.FORK}.git\n".encode(), b"commit", OFFICIAL.encode(),
                   b"", b"[crosspoint]\nversion=1.0.0-kimchi.0", workflow]
        for broken, value, error in [(None, None, None), (0, b"https://github.com/other/repo.git", "fork"),
                                     (2, BASE.encode(), "tag changed"), (3, subprocess.CalledProcessError(1, "git"), None),
                                     (4, b"[crosspoint]\nversion=wrong", "version"), (5, b"untrusted", "workflow")]:
            results = list(outputs)
            if broken is not None:
                results[broken] = value
            with patch.object(subprocess, "check_output", side_effect=results) as git:
                args = (Path("/fake"), SHA, "1.0.0-kimchi.0", "1.0.0", OFFICIAL)
                if broken is None:
                    p._candidate(*args)
                    self.assertIn(["git", "--no-lazy-fetch", "--no-replace-objects", "-C", args[0], "merge-base", "--is-ancestor",
                                   OFFICIAL + "^{commit}", SHA], [call.args[0] for call in git.call_args_list])
                elif error:
                    with self.assertRaisesRegex(RuntimeError, error):
                        p._candidate(*args)
                else:
                    with self.assertRaises(subprocess.CalledProcessError):
                        p._candidate(*args)

    def test_only_http_404_is_optional(self):
        for code in (404, 403, 502):
            result = subprocess.CompletedProcess([], 1, b"", f"gh: Not Found (HTTP {code})\n".encode())
            with patch.object(subprocess, "run", return_value=result):
                if code == 404:
                    self.assertIsNone(p._api("releases/latest", optional=True))
                else:
                    with self.assertRaises(RuntimeError):
                        p._api("releases/latest", optional=True)

    def test_workflow_skips_tag_events_and_managed_releases(self):
        workflow = (Path(p.__file__).resolve().parents[2] / p.WORKFLOW).read_text()
        self.assertNotIn("  push:", workflow)
        self.assertIn("types: [published]", workflow)
        self.assertIn(f"!contains(github.event.release.body, '{p.MARKER}')", workflow)
        self.assertIn("needs: build-release", workflow)
        self.assertNotIn("--clobber", workflow)


if __name__ == "__main__":
    unittest.main()
