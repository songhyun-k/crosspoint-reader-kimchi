"""Build and verify an ancestry-preserving candidate in a dedicated checkout."""

import os
import re
import subprocess
from pathlib import Path


FORK = "https://github.com/songhyun-k/crosspoint-reader-kimchi.git"


class InfrastructureError(RuntimeError):
    """Verification could not run; editing merge files cannot fix it."""


def _git(repo, *args, check=True):
    return subprocess.run(
        ["git", "--no-replace-objects", "--literal-pathspecs", "-c", "core.hooksPath=/dev/null",
         "-c", "http.followRedirects=false", "-c", "protocol.allow=never", "-c", "protocol.https.allow=always",
         *args], cwd=repo, capture_output=True, check=check,
    )


def _out(repo, *args):
    return os.fsdecode(_git(repo, *args).stdout).removesuffix("\n")


def _paths(repo, *args):
    return set(os.fsdecode(_git(repo, *args).stdout).split("\0")) - {""}


def _clean(repo):
    if _out(repo, "status", "--porcelain=v1", "--untracked-files=all", "--ignore-submodules=none"):
        raise ValueError("dirty checkout; controller must recover it")


def _sync_sdk(repo):
    # Follow pinned gitlinks, never a moving SDK branch or a URL supplied by a resolver.
    for parent, path, url in ((repo, "freeink-sdk", "https://github.com/Free-Ink/freeink-sdk.git"),
                              (repo / "freeink-sdk", "libs/assets/Icons/lucide", "https://github.com/lucide-icons/lucide")):
        if not (parent / ".gitmodules").is_file():
            return
        if _out(parent, "config", "--file", ".gitmodules", "--get", f"submodule.{path}.url") != url:
            raise InfrastructureError(f"unapproved submodule source: {path}")
        try:
            _git(parent, "config", f"submodule.{path}.url", url)
            _git(parent, "submodule", "update", "--init", "--checkout", "--", path)
            _git(parent / path, "remote", "set-url", "--push", "origin", "disabled://dependency-read-only")
        except subprocess.CalledProcessError as exc:
            raise InfrastructureError(f"pinned dependency unavailable: {path}") from exc


def _publish(repo, branch, base, sha):
    ref = f"refs/heads/{branch}"
    # A literal URL can still be a configured remote name or be rewritten by Git.
    rewrites = _git(repo, "config", "--get-regexp", r"^url\..*\.(pushinsteadof|insteadof)$", check=False)
    if rewrites.returncode != 1 or FORK in _out(repo, "remote").splitlines():
        raise ValueError("ambiguous fork destination")

    def remote_head():
        line = _out(repo, "ls-remote", "--refs", FORK, ref)
        if line and not re.fullmatch(r"[0-9a-f]{40}\t" + re.escape(ref), line):
            raise ValueError("unexpected remote ref")
        return line.partition("\t")[0]

    old = remote_head()
    if old == sha:
        return
    if old != base and (old or branch == "develop"):
        raise ValueError("fork head is not the expected base")
    # Prove fast-forward locally; the normal push also rejects a concurrent divergent head.
    _git(repo, "merge-base", "--is-ancestor", base, sha)
    _git(repo, "push", "--no-follow-tags", "--recurse-submodules=no", "--no-force",
         FORK, f"{sha}:{ref}")
    if remote_head() != sha:
        raise InfrastructureError("fork head does not match verified candidate")


def integrate(repo: Path, branch, base, source, prepare, verify, repair, *, push=False):
    """Leave HEAD detached. On failure leave evidence for the controller; never reset/clean."""
    if branch != "develop" and not re.fullmatch(r"sync/[A-Za-z0-9][A-Za-z0-9._/-]*", branch):
        raise ValueError("invalid fork lane")
    _git(repo, "check-ref-format", "--branch", branch)
    if repo.resolve() != Path(_out(repo, "rev-parse", "--show-toplevel")).resolve():
        raise ValueError("not a checkout root")
    for oid in (base, source):
        if not re.fullmatch(r"[0-9a-f]{40}", oid) or _out(repo, "cat-file", "-t", oid) != "commit":
            raise ValueError("expected full commit oid")
    gitdir = Path(_out(repo, "rev-parse", "--absolute-git-dir"))
    if any((gitdir / state).exists() for state in (
        "MERGE_HEAD", "CHERRY_PICK_HEAD", "REVERT_HEAD", "rebase-merge", "rebase-apply", "sequencer", "BISECT_START",
    )):
        raise ValueError("checkout has an unfinished operation")
    _clean(repo)
    _git(repo, "checkout", "--no-overwrite-ignore", "--detach", base)
    _sync_sdk(repo)
    reports = []

    def fix(paths, reason):
        index = _git(repo, "ls-files", "--stage", "-z").stdout
        approved = set(paths)  # The trusted resolver adds only files it supplied to Pi.
        report = repair(repo, approved, reason)
        if not isinstance(report, str) or not report.strip():
            raise ValueError("repair must explain its resolution")
        edits = (_paths(repo, "diff", "--no-renames", "--name-only", "-z")
                 | _paths(repo, "ls-files", "--others", "--exclude-standard", "-z"))
        if index != _git(repo, "ls-files", "--stage", "-z").stdout or edits - approved:
            raise ValueError("repair modified files outside its worktree scope")
        if edits:
            _git(repo, "add", "-A", "--", *sorted(edits))
        reports.append(report)

    result = _git(repo, "-c", "rerere.enabled=false", "merge", "--no-ff", "--no-commit", "--no-autostash",
                  "--no-overwrite-ignore", source, check=False)
    merging = (gitdir / "MERGE_HEAD").exists()
    conflicts = _paths(repo, "diff", "--name-only", "--diff-filter=U", "-z")
    if result.returncode and (result.returncode != 1 or not merging or not conflicts):
        result.check_returncode()
    if conflicts & {".gitmodules", "freeink-sdk"}:
        raise ValueError("unmerged SDK source or pin requires manual repair")
    # A staged pin change is from Git, not an edit by Pi. Align it before snapshotting repair scope.
    _sync_sdk(repo)
    if conflicts:
        fix(conflicts, os.fsdecode(result.stdout + result.stderr))
    _git(repo, "diff", "--quiet", "--ignore-submodules=none")
    merge_paths = conflicts | _paths(repo, "diff", "--cached", "--no-renames", "--name-only", "-z", base)

    def stage_overlay():
        prepare(repo)
        _git(repo, "add", "-u")
        if _paths(repo, "ls-files", "--others", "--exclude-standard", "-z") or _out(repo, "ls-files", "-u"):
            raise ValueError("unexpected files in candidate")
        changed = _paths(repo, "diff", "--cached", "--no-renames", "--name-only", "-z", base)
        ignored = _paths(repo, "ls-files", "--cached", "--ignored", "--exclude-standard", "-z")
        if changed & ignored or any(p.endswith((".elf", ".bin", ".generated.h")) for p in changed):
            raise ValueError("generated output in candidate")
        _git(repo, "-c", "core.whitespace=-trailing-space,-space-before-tab", "diff", "--cached", "--check", base)
        return changed

    changed = stage_overlay()
    if changed or merging:
        title = "sync(upstream): develop" if branch == "develop" else f"sync: {branch.removeprefix('sync/')}"
        _git(repo, "commit", "-m", f"{title} @ {_out(repo, 'rev-parse', '--short=7', source)}")
    for attempt in range(2):
        sha = _out(repo, "rev-parse", "HEAD")
        parents = _out(repo, "show", "-s", "--format=%P", sha).split()
        if sha != base and parents != ([base, source] if merging else [base]):
            raise ValueError("unexpected candidate parents")
        _git(repo, "merge-base", "--is-ancestor", source, sha)
        _clean(repo)
        try:
            verify(repo, sha)
        except InfrastructureError:
            raise
        except (RuntimeError, ValueError, AssertionError, subprocess.CalledProcessError) as exc:
            if attempt or not merge_paths or sha == base:
                raise
            _clean(repo)
            if _out(repo, "rev-parse", "HEAD") != sha:
                raise ValueError("verifier moved HEAD") from exc
            reason = str(exc)
            if isinstance(exc, subprocess.CalledProcessError) and (exc.stderr or exc.output):
                reason += "\n" + os.fsdecode(exc.stderr or exc.output)
            # Verify the same SHA again. A one-off tool/test failure is not a code conflict.
            try:
                verify(repo, sha)
            except InfrastructureError:
                raise
            except (RuntimeError, ValueError, AssertionError, subprocess.CalledProcessError) as again:
                if type(again) is not type(exc) or getattr(again, 'signature', again.args) != getattr(exc, 'signature', exc.args):
                    raise InfrastructureError('different verification failures on identical SHA; no model repair') from again
            else:
                break
            _clean(repo)
            if _out(repo, "rev-parse", "HEAD") != sha:
                raise ValueError("verifier moved HEAD")
            # Existing Kimchi callers named by a compiler diagnostic are valid repair scope too.
            for path in re.findall(r'((?:src|lib|test)/[\w./-]+\.(?:cpp|cc|hpp|h|py))(?::\d+|", line \d+)', reason):
                if ".." not in Path(path).parts and _paths(repo,"ls-files","-z","--",path):
                    merge_paths.add(path)
            fix(merge_paths, reason)
            stage_overlay()
            if not _paths(repo, "diff", "--cached", "--name-only", "-z", sha):
                raise ValueError("verification repair made no change") from exc
            _git(repo, "commit", "--amend", "--no-edit")
            continue
        break
    _clean(repo)
    if _out(repo, "rev-parse", "HEAD") != sha:
        raise ValueError("verifier moved HEAD")
    if push:
        _publish(repo, branch, base, sha)
    return sha, "\n".join(reports)
