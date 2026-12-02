"""Publish already-built Kimchi assets. The caller must serialize fork release writers.

Import this module from the trusted automation checkout. repo is the fork checkout
containing the prepared candidate and its pinned refs/upstream-tags/<upstream_tag>; sha is the
full candidate commit already available on the fork. assets must contain only the nine
release .bin files and LICENSE. Keep these bytes for retries.
"""

import configparser
import hashlib
import json
from pathlib import Path
import re
import subprocess
from urllib.error import HTTPError
from urllib.request import urlopen


FORK = "songhyun-k/crosspoint-reader-kimchi"
MARKER = "<!-- kimchi-maintainer-v1 -->"
WORKFLOW = ".github/workflows/release.yml"
NAMES = {"LICENSE", "firmware.bin"} | {
    f"firmware-{device}.bin" for device in
    "sticky x4pro x4c papermono metalio_eink4 eego_a4 picco onepage".split()
}
NUMBER = r"(?:0|[1-9][0-9]*)"
VERSION = rf"{NUMBER}\.{NUMBER}\.{NUMBER}"


def parse_release(tag: str, prerelease: bool) -> tuple[str, str]:
    """Return (platformio version, fork tag) for an official firmware release."""
    match = re.fullmatch(rf"v?({VERSION})(-?rc(?:[-.]?([1-9][0-9]*))?)?", tag)
    if not match or bool(match[2]) is not prerelease:
        raise ValueError(f"Invalid upstream firmware tag or prerelease flag: {tag!r}")
    if len(tag) > 100 or any(int(n) > 0xffffffff for n in match[1].split(".")):
        raise ValueError("Upstream tag exceeds OTA version limits")
    version = match[1] + "-kimchi.0"
    number = match[3] or ""
    return version, version + ("rc" + number if prerelease else "")


def _check(ok, message):
    if not ok:
        raise RuntimeError(message)


def _oid(value):
    _check(isinstance(value, str) and re.fullmatch(r"[0-9a-f]{40}", value), "Expected a full Git object ID")
    return value


def _id(value):
    _check(type(value) is int and value > 0, "Invalid GitHub ID")
    return value


def _gh(*args, data=None, optional=False):
    result = subprocess.run(["gh", *args], input=json.dumps(data).encode() if data is not None else b"",
                            capture_output=True, timeout=600)
    if result.returncode:
        error = result.stderr.decode(errors="replace").strip()
        if optional and error.endswith("(HTTP 404)"):
            return None
        raise RuntimeError(f"gh failed: {error}")
    return result.stdout


def _api(path, method="GET", data=None, optional=False, pages=False):
    flags = ["--input", "-"] if data is not None else []
    if pages:
        flags += ["--paginate", "--slurp"]
    raw = _gh("api", "--hostname", "github.com", f"repos/{FORK}/{path}".rstrip("/"), "-X", method,
              *flags, data=data, optional=optional)
    return None if raw is None else json.loads(raw)


def _official_get(path):
    # Deliberately separate from gh: the upstream must never receive fork credentials.
    url = f"https://api.github.com/repos/crosspoint-reader/crosspoint-reader/{path}"
    try:
        with urlopen(url, timeout=30) as reply:
            return json.load(reply)
    except HTTPError as exc:
        exc.close()
        raise RuntimeError(f"Official GET {path}: HTTP {exc.code}") from exc


def _official_ref(tag):
    ref = _official_get(f"git/ref/tags/{tag}")
    _check(ref["ref"] == f"refs/tags/{tag}", "Unexpected upstream ref")
    return _oid(ref["object"]["sha"])


def _check_official_release(path, release_id, tag, prerelease):
    r = _official_get(path)
    _check(_id(r["id"]) == release_id and r["tag_name"] == tag and r["draft"] is False
           and r["prerelease"] is prerelease and isinstance(r["published_at"], str) and r["published_at"],
           f"Official release {release_id} no longer matches {path} for {tag}")


def _candidate(repo, sha, version, upstream_tag, official):
    def git(*args):
        return subprocess.check_output(["git", "--no-lazy-fetch", "--no-replace-objects", "-C", repo, *args])

    origin = git("remote", "get-url", "origin").decode().strip().removesuffix(".git")
    _check(origin == f"https://github.com/{FORK}", "Expected the Kimchi fork checkout")
    _check(git("cat-file", "-t", sha).strip() == b"commit", "Candidate is not a commit")
    pin = git("rev-parse", "--verify", f"refs/upstream-tags/{upstream_tag}").decode().strip()
    _check(pin == official, "Upstream tag changed since candidate preparation")
    git("merge-base", "--is-ancestor", official + "^{commit}", sha)
    config = configparser.ConfigParser(interpolation=None)
    config.read_string(git("show", sha + ":platformio.ini").decode())
    _check(config["crosspoint"]["version"] == version, "Candidate firmware version mismatch")
    trusted = Path(__file__).resolve().parents[2] / WORKFLOW
    _check(git("show", sha + ":" + WORKFLOW) == trusted.read_bytes(), "Candidate lacks trusted release workflow")


def _manifest(directory):
    _check({p.name for p in directory.iterdir()} == NAMES, "Expected exactly nine firmware binaries and LICENSE")
    result = {}
    for name in sorted(NAMES):
        path = directory / name
        _check(not path.is_symlink() and path.is_file() and path.stat().st_size, f"Invalid local asset: {name}")
        with path.open("rb") as stream:
            result[name] = (path.stat().st_size, "sha256:" + hashlib.file_digest(stream, "sha256").hexdigest())
    return result


def _missing(release, manifest):
    missing = set(manifest)
    for asset in release["assets"]:
        name = asset["name"]
        _check(name in missing, f"Unexpected or duplicate release asset: {name}")
        missing.remove(name)
        size, expected = manifest[name]
        _check(asset["state"] == "uploaded" and asset["size"] == size, f"Incomplete or wrong size: {name}")
        digest = asset.get("digest")
        if digest is None:
            raw = _gh("api", "--hostname", "github.com", f"repos/{FORK}/releases/assets/{_id(asset['id'])}",
                      "-H", "Accept: application/octet-stream")
            digest = "sha256:" + hashlib.sha256(raw).hexdigest()
        _check(digest == expected, f"SHA-256 mismatch: {name}")
    return sorted(missing)


def _stable_version(tag):
    m = re.fullmatch(rf"v?({VERSION})(?:-kimchi\.({NUMBER}))?", tag)
    _check(m, f"Unrecognized current stable release: {tag}")
    return (*map(int, m[1].split(".")), int(m[2]) if m[2] else -1)


def _latest():
    release = _api("releases/latest", optional=True)
    return release["tag_name"] if release else None


def _master(sha, replay):
    base = _oid(_api("git/ref/heads/master")["object"]["sha"])
    if base == sha:
        return base
    comparison = _api(f"compare/{base}...{sha}?per_page=1")
    _check(comparison["status"] == "ahead" or (replay and comparison["status"] == "behind"),
           "master cannot fast-forward to this candidate")
    return base if comparison["status"] == "ahead" else None


def publish(repo: Path, sha: str, tag: str, upstream_tag: str, prerelease: bool, latest: bool, assets: Path,
            *, release_id: int) -> str:
    """Verify and resume a managed draft or verify an already public release; return its GitHub URL.

    latest permits promotion only while release_id is the official latest stable release
    and the fork would not be downgraded.
    A failure can leave a pinned tag, draft, or published release awaiting master FF;
    never delete or replace them to retry. Competing manual writers must be excluded.
    """
    _oid(sha)
    _id(release_id)
    version, expected = parse_release(upstream_tag, prerelease)
    _check(tag == expected and type(latest) is bool, "Invalid Kimchi tag or latest flag")
    manifest = _manifest(assets)
    official = _official_ref(upstream_tag)
    _candidate(repo, sha, version, upstream_tag, official)
    info = _api("")
    _check(info["full_name"] == FORK and info["permissions"]["push"], "Wrong fork or cannot list drafts")
    notes = (f"{MARKER}\n\nUpstream release {release_id}: `{upstream_tag}` (`{official}`)\n\nFirmware commit: `{sha}`\n\n"
             + "```text\n" + "".join(f"{digest[7:]}  {name}\n" for name, (_, digest) in manifest.items()) + "```")
    # /releases/tags/{tag} alone misses drafts. An authenticated writer sees them in this list.
    matches = [r for page in _api("releases?per_page=100", pages=True) for r in page if r["tag_name"] == tag]
    _check(len(matches) <= 1, "Multiple releases use this tag")
    release = matches[0] if matches else None
    url = f"https://github.com/{FORK}/releases/tag/{tag}"
    title = "Kimchi " + version.split("-", 1)[0] + (" " + tag[len(version):].upper() if prerelease else "")

    def metadata(r):
        # target_commitish is only a creation hint; the actual ref is verified separately.
        _check(r["tag_name"] == tag and r["name"] == title and r["prerelease"] is prerelease
               and r["body"] == notes and type(r["draft"]) is bool, "Unmanaged or mismatched release")

    if release:
        metadata(release)
    public = release is not None and not release["draft"]
    previous = _latest()
    promote = (latest and not prerelease and
               (previous is None or previous == tag or _stable_version(tag) > _stable_version(previous)))
    if promote and public:
        _check(previous == tag, "Will not edit the latest status of a published release")
    base = _master(sha, public) if promote else None

    def check_official():
        _check_official_release(f"releases/{release_id}", release_id, upstream_tag, prerelease)
        if promote:
            _check_official_release("releases/latest", release_id, upstream_tag, prerelease)

    ref_path = f"git/ref/tags/{tag}"
    ref = _api(ref_path, optional=True)
    if ref is None:
        _check(release is None, "Release tag disappeared")
        check_official()
        ref = _api("git/refs", "POST", {"ref": f"refs/tags/{tag}", "sha": sha})
    _check(ref["ref"] == f"refs/tags/{tag}", "Wrong release ref")
    obj = ref["object"]
    # Preserve annotated tags too; pin the tag object, not just its peeled commit.
    while obj["type"] == "tag":
        obj = _api("git/tags/" + _oid(obj["sha"]))["object"]
    _check(obj["type"] == "commit" and obj["sha"] == sha, "Release tag points elsewhere")

    def standstill():
        _check(_api(ref_path)["object"] == ref["object"] and _official_ref(upstream_tag) == official,
               "Release or upstream tag moved")
        check_official()

    if release is None:
        standstill()
        release = _api("releases", "POST", {"tag_name": tag, "target_commitish": sha, "name": title, "body": notes,
                                            "draft": True, "prerelease": prerelease, "make_latest": "false"})
    path = f"releases/{_id(release['id'])}"

    def inspect(draft):
        r = _api(path)
        metadata(r)
        _check(r["id"] == release["id"] and r["draft"] is draft, "Release identity or visibility changed")
        if not draft:
            _check(r["html_url"] == url, "Unexpected published URL")
        return _missing(r, manifest)

    if not public:
        missing = inspect(True)
        if missing:
            standstill()
            _gh("release", "upload", tag, *(str((assets / name).resolve()) for name in missing),
                "--repo", "github.com/" + FORK)
        _check(not inspect(True), "Draft still missing assets")
        _check(_latest() == previous, "Latest release changed during draft preparation")
        if promote:
            _check(_master(sha, False) == base, "master moved during draft preparation")
        standstill()
        _api(path, "PATCH", {"draft": False, "make_latest": "true" if promote else "false"})
    _check(not inspect(False), "Published release missing assets")
    _check(_latest() == (tag if promote else previous), "Unexpected latest release after verification")
    if promote:
        _check(_master(sha, public) == base, "master moved during verification")
    standstill()
    # None means no promotion or a public replay found master already further ahead.
    if base not in (None, sha):
        updated = _api("git/refs/heads/master", "PATCH", {"sha": sha, "force": False})
        _check(updated["object"]["sha"] == sha and _master(sha, False) == sha, "master FF not confirmed")
    return url
