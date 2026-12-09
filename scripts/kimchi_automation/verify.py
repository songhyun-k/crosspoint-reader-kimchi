"""Local verification only. Use a dedicated checkout with its pinned recursive SDK.

Mac prerequisites: Xcode CLT (C++20, zlib, expat), CMake >= 3.21, Ninja, Node,
Python 3.11+ with the project requirements, clang-format-21 (21.1.8, same as CI),
esptool 5 (including C61), and the CI-pinned pioarduino cores and tool packages. Provision PATH,
KIMCHI_SD_FONT_FIXTURES (generated font family directories), and optionally
ARDUINOJSON_DIR (ArduinoJson/src). CMake fetches the project's pinned host deps.
PlatformIO's project hooks patch its packages: provision a private writable
PLATFORMIO_CORE_DIR inside this checkout (default .pio/home/.platformio), not
symlinks/hardlinks to a shared toolchain. This module does not repair host tools.
"""

import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import struct
import sys
import subprocess
import tempfile
import xml.etree.ElementTree as ET


FORK = 'songhyun-k/crosspoint-reader-kimchi'
BOARDS = 'x4 sticky x4pro x4c papermono metalio_eink4 eego_a4 picco onepage'.split()
BRANCH = ('x4', 'x4pro', 'onepage')
# These are gates, not patterns to discover from the candidate's own CMake files.
REQUIRED = set('''KimchiSettingsMigration KoreanTranslationsTest KoreanFontCatalogTest
TextSettingsLayout translation_spacing confirmation_translations BleLearning TrustedTimeTimezone
RemoteButtonInputIntegration selection_buttons list_viewport clipping_highlight_planes
clipping_selection_text recursive_dictionary I18nTest.InitialLanguageIsKorean
QwertyKeyboardTest.HasOneStableEnglishMaskAndNoLanguageSwitch
KoreanFontsTest.LocallyGeneratedCpfontsLoadWithTheUnchangedV4Reader
KoreanFontsTest.RetainsAllAgreedSyllablesAndHanja HyphenationDisabledTest.RegistryContainsNoLanguages
KoreanLineBreaking.HyphenationOnSplitsBetweenSyllablesWithoutHyphen
KoreanLayoutTest.ThousandsOfChunkedKoreanTokensDoNotDisappearOrDuplicate
SyntheticBoldTest.RegularOnlyBuiltInKoreanUsesSameDecompressedBitmapForBold
XtcStreamingTest.FullX4PageUsesOne960ByteAllocationAndFiftyBands
XtcGrayscaleAllocationTest.ReleasesTheRealFontCacheOnlyOnFailureAndRetriesOnce
SdCardFontLifetimeTest.ReleaseClearsBothPublishedViewsAndPreservesCoverage
ClippingAnchors.SourceCoverageSurvivesWrappingAndHyphenation
AdcBatteryPercentTest.PreservesTheLowerRangeAndCalibratesTheX4UpperRange'''.split()) | {
    f'{b}.KimchiOtaTest.{case}' for b in BOARDS for case in (
        'UsesKimchiLatestAndTheRealCompiledBoardTag', 'MissingBoardAssetDoesNotFallBackToAnotherBoard',
        'ExistingChipAndStreamingBoardChecksStillRejectWrongImages')}


def unavailable(message):
    if __package__:
        from .integrate import InfrastructureError
    else:
        from integrate import InfrastructureError
    raise InfrastructureError(message)


def require(condition, message):
    if not condition:
        raise ValueError(message)


def matrix(kind):
    require(kind in ('develop', 'sync', 'rc', 'stable'), f'unknown kind: {kind}')
    release = kind in ('rc', 'stable')
    for board in BOARDS if release else BRANCH:
        prefix = '' if board == 'x4' else board + '-'
        env = prefix + ('gh_release_rc' if kind == 'rc' else 'gh_release')
        yield board, env, ('firmware.bin' if board == 'x4' else f'firmware-{board}.bin')


def slot_limit(board, table):
    # Check the generated table, not the candidate CSV. Preserve vendor recovery and data too.
    if board == 'picco':
        layout = [('nvs',1,2,0x9000,0xc000), ('otadata',1,0,0x15000,0x2000),
                  ('safeboot',0,0,0x20000,0xc0000), ('app',0,16,0xe0000,0xe70000),
                  ('spiffs',1,130,0xf50000,0x80000), ('coredump',1,3,0xfd0000,0x10000)]
    else:
        layout = [('nvs',1,2,0x9000,0x5000), ('otadata',1,0,0xe000,0x2000),
                  ('app0',0,16,0x10000,0x640000), ('app1',0,17,0x650000,0x640000),
                  ('spiffs',1,130,0xc90000,0x360000), ('coredump',1,3,0xff0000,0x10000)]
    entries=b''.join(struct.pack('<HBBII16sI',0x50aa,t,s,o,z,n.encode(),0) for n,t,s,o,z in layout)
    require(table.startswith(entries), f'{board}: partition layout changed')
    tail=table[len(entries):]
    if tail.startswith(b'\xeb\xeb'):
        require(tail[:32] == b'\xeb\xeb'+b'\xff'*14+hashlib.md5(entries).digest(), 'invalid partition checksum')
        tail=tail[32:]
    require(bool(tail) and tail == b'\xff'*len(tail), 'unexpected partition entries')
    return 0xe70000 if board=='picco' else 0x640000


def check_image(image, board, version, limit, info):
    chip = {'x4': 5, 'onepage': 20}.get(board, 9)
    require(56 <= len(image) <= limit, f'{board}: {len(image)} bytes; slot holds {limit}')
    require(image[0] == 0xe9 and int.from_bytes(image[12:14], 'little') == chip, f'{board}: wrong chip')
    digest = hashlib.sha256(image[:-32]).digest()
    require(image[23] == 1 and digest == image[-32:], f'{board}: invalid SHA-256 trailer')
    for field, value in [('Checksum', r'0x[0-9a-f]+'), ('Validation hash', digest.hex())]:
        require(re.search(rf'^{field}:\s*{value}\s+\(valid\)\s*$', info, re.I | re.M),
                f'{board}: esptool did not validate {field}')
    tags = set(re.findall(rb'CROSSPOINT-BOARD-V1:([!-~]{1,32}?);', image))
    require(tags == {board.encode()}, f'{board}: unexpected firmware tag(s): {tags}')
    # The plain release number also exists in RC/develop for OTA comparisons.
    require(b'CrossPoint-ESP32-' + version.encode() + b'\0' in image, f'{board}: wrong display version')


def check_report(report):
    cases = ET.parse(report).findall('.//testcase')
    missing = REQUIRED - {case.get('name') for case in cases}
    require(not missing, f'CTest missing required tests: {sorted(missing)}')
    for case in cases:
        require(case.get('status') in ('run', 'passed') and not any(
            case.find(tag) is not None for tag in ('failure', 'error', 'skipped')),
            f"CTest did not pass: {case.get('name')}")
        require(not re.search(r'OK \(skipped=[1-9]|\[  SKIPPED \]', case.findtext('system-out', '')),
                f"nested test skipped: {case.get('name')}")


def check_config(options, version):
    require(options['custom_i18n_builtin_langs'] == 'en,ko', 'production languages must be en,ko')
    flags = options['build_flags']
    if isinstance(flags, str):
        flags = flags.splitlines()
    for macro, value in [('CP_HYPHENATION_LANGS', '0'), ('CROSSPOINT_RELEASE_VERSION', rf'\"{version}\"')]:
        require({f for f in flags if macro in f} == {f'-D{macro}={value}'}, f'wrong production {macro}')
    for hook in ('pre:scripts/gen_i18n.py', 'post:scripts/check_app_size.py'):
        require(hook in options['extra_scripts'], f'production build dropped {hook}')
    require(not any('CP_HYPHENATION_LANGS' in flag or 'CROSSPOINT_RELEASE_VERSION' in flag
                    for flag in options.get('build_unflags', [])), 'required production flag removed')


# Only dependency/tool failures, not normal compiler, linker or assertion errors.
INFRA = re.compile(r'Could NOT find (?:ZLIB|EXPAT|Python3)|No CMAKE_(?:C|CXX)_COMPILER|'
                   r'ModuleNotFoundError: No module named|Could not resolve (?:host|hostname)|'
                   r'Failed to connect to|Network is unreachable|Failed to clone repository|'
                   r'HTTPClientError|UnknownPackageError|Could not find a version that satisfies|'
                   r'Temporary failure in name resolution|SSL certificate problem|Connection timed out|'
                   r'No space left on device|Permission denied|Missing source package metadata:|'
                   r'No such file or directory: [^\n]*(?:/toolchain-|/packages/|/penv/|/libdeps/)', re.I)


class CommandFailure(RuntimeError):
    """Keep evidence for the repair prompt separate from the retry comparison key."""
    def __init__(self, message, signature):
        super().__init__(message)
        self.signature = signature


def command_failure(cmd, code, output, repo, tmp, logs):
    message = f'{" ".join(map(str, cmd))} failed ({code}); see {logs}/verify.log'
    if code < 0 or INFRA.search(output):
        unavailable(message + '\n' + output[-2000:])

    def normalize(text):
        text = str(text).replace(str(logs) + '/', '$logs/').replace(str(tmp) + '/', '$tmp/').replace(str(repo) + '/', '')
        # Python fixtures can create additional TemporaryDirectories inside this run's TMPDIR.
        return re.sub(r'(?<=\$tmp/)(?:tmp[a-z0-9_]{8}/)+', '', text)

    def diagnoses(text):
        reasons = {line.strip() for line in text.splitlines()
                   if re.search(r'\berror:|^AssertionError:|^E\s+assert ', line)}
        # GoogleTest reports the assertion site and its details as one block.
        reasons.update(re.findall(r'(?m)^.*:\d+: Failure[^\n]*(?:\n(?!\s*$|\[|.*:\d+: Failure).+)*', text))
        if reasons:
            reasons.update(re.findall(r'(?m)^(?:FAIL|ERROR): [^\n]+', text))
            reasons.update(re.findall(r'(?m)^not ok \d+ - ([^\n]+)', text))
        return tuple(sorted({normalize(reason) for reason in reasons}))

    causes = []
    evidence = []
    if cmd[0] == 'ctest' and '--output-junit' in cmd:
        try:
            cases = ET.parse(cmd[cmd.index('--output-junit') + 1]).iter('testcase')
        except (OSError, ET.ParseError):
            unavailable(message + ': no readable CTest failure report')
        for case in cases:
            if case.find('failure') is None and case.find('error') is None:
                continue
            detail = '\n'.join(case.findtext(tag, '') for tag in ('system-out','system-err','failure','error'))
            reasons = diagnoses(detail)
            if not case.get('name') or not reasons:
                unavailable(message + ': unidentified CTest failure: ' + str(case.get('name')) + '\n' + detail[-2000:])
            causes.append((case.get('name'), reasons))
            evidence.extend(line.strip() for line in detail.splitlines() if 'File "' in line and '/test/' in line)
    else:
        reasons = diagnoses(output)
        if reasons:
            causes.append(('', reasons))
    if not causes:
        unavailable(message + ': no identifiable diagnostic\n' + output[-2000:])
    causes.sort()
    signature = (tuple(normalize(s) for s in cmd), code, tuple(causes))
    summary = '\n'.join(f'{case}: {reason}' for case, errors in causes for reason in errors)
    return CommandFailure(message + '\n' + summary[:6000] + '\n' + '\n'.join(sorted(set(evidence)))[:1500]
                          + '\n' + output[-2000:], signature)


def check_format(run, logs):
    formatter='clang-format-21'
    if not re.search(r'\bversion 21\.1\.8(?:\s|$)',run(formatter,'--version')):
        unavailable('provision clang-format-21 version 21.1.8 to match CI')
    # Keep the tracked-file scope identical to bin/clang-format-fix, without rewriting sources.
    files=run('git','ls-files','-z','--exclude-standard','--','*.c','*.cpp','*.h','*.hpp',
              ':(exclude,top)lib/EpdFont/builtinFonts/',':(exclude,top)lib/Epub/Epub/hyphenation/generated/',
              ':(exclude,top)lib/uzlib/',':(exclude,top)lib/miniz/third_party/').removesuffix('\0').split('\0')
    if not all(name and name.isprintable() for name in files):
        unavailable('format check has no valid tracked C/C++ file list')
    listing=logs/'clang-format-files.txt'
    listing.write_text(''.join('./'+name+'\n' for name in files),encoding='utf-8')
    run(formatter,'--style=file','--dry-run','--Werror',f'--files={listing}')


def build_sandbox(repo, core, fixtures):
    if sys.platform != 'darwin':
        unavailable('unattended candidate execution requires the Mac build sandbox')
    home=Path.home().resolve(); q=lambda p: json.dumps(str(Path(p).resolve()))
    read=[repo,core,Path(sys.prefix),home/'.local/share/uv/python',fixtures]
    uv=shutil.which('uv')
    if uv: read.append(Path(uv))
    rules=['(version 1)(allow default)', '(deny file-read-data (subpath '+q(home)+'))', '(deny file-write*)']
    rules.extend('(allow file-read-data (subpath '+q(x)+'))' for x in read)
    rules.extend('(allow file-write* (subpath '+q(x)+'))' for x in (repo, core))
    rules.extend(['(allow file-write* (literal "/dev/null"))',
                  '(deny file-write* (subpath '+q(repo/'.git')+'))',
                  '(deny mach-lookup (global-name "com.apple.securityd") (global-name "com.apple.security.agent"))'])
    for exe in ('gh','security','ssh','osascript','launchctl'):
        path=shutil.which(exe)
        if path: rules.append('(deny process-exec (literal '+q(path)+'))')
    return ['/usr/bin/sandbox-exec','-p',''.join(rules)]


def verify(repo: Path, sha: str, kind: str, version: str, out: Path) -> None:
    targets = list(matrix(kind))
    repo, out = repo.resolve(), out.absolute()
    require(re.fullmatch(r'[0-9a-f]{40}', sha), 'full candidate SHA required')
    require(re.fullmatch(r'[0-9]+\.[0-9]+\.[0-9]+-kimchi\.[0-9]+', version), 'invalid Kimchi version')
    require(not out.is_symlink() and (not out.exists() or out.is_dir() and not any(out.iterdir())),
            f'publication directory must be empty: {out}')
    pio = repo / '.pio'
    core = Path(os.environ.get('PLATFORMIO_CORE_DIR', pio / 'home/.platformio')).resolve()
    private = (core, core / 'packages', core / 'platforms', pio / 'home', pio / 'libdeps', repo / '.cache')
    private_core = Path(os.environ.get('KIMCHI_HOME', repo)).resolve() / 'tools/pio'
    if (not (core.is_relative_to(repo) or core == private_core)
            or not all(path.resolve().is_relative_to(core) or path.resolve().is_relative_to(repo) for path in private)
            or not (core / 'packages').is_dir()):
        unavailable(f'provision a checkout-private PLATFORMIO_CORE_DIR with CI packages: {core}')
    env = {k: os.environ[k] for k in ('PATH', 'LANG', 'LC_ALL', 'SDKROOT', 'DEVELOPER_DIR',
                                       'CMAKE_PREFIX_PATH') if k in os.environ}
    env.update(HOME=str(pio / 'home'), PLATFORMIO_CORE_DIR=str(core), CROSSPOINT_RC_HASH=sha[:7],
               PYTHONDONTWRITEBYTECODE='1', GIT_TERMINAL_PROMPT='0', GIT_ALLOW_PROTOCOL='https',
               GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM='1', GIT_OPTIONAL_LOCKS='0', NO_COLOR='1')
    for key in ('ARDUINOJSON_DIR', 'KIMCHI_SD_FONT_FIXTURES'):
        if os.environ.get(key):
            env[key] = str(Path(os.environ[key]).resolve())
    for exe in ('git', 'c++', 'ninja', 'cmake', 'ctest', 'pio', 'esptool', 'node', 'python3', 'clang-format-21'):
        if not shutil.which(exe):
            unavailable(f'missing executable: {exe}')
    (pio / 'home').mkdir(parents=True, exist_ok=True)
    python = shutil.which('python3')
    sandbox = build_sandbox(repo, core, Path(env.get('KIMCHI_SD_FONT_FIXTURES','/nonexistent')))
    (pio / 'tmp').mkdir(exist_ok=True)
    env.update(TMPDIR=str(pio/'tmp'), CLANG_MODULE_CACHE_PATH=str(pio/'clang-modules'))
    logs = Path(tempfile.mkdtemp(prefix='kimchi-verify-', dir=pio))
    print(f'Kimchi verification logs: {logs}', flush=True)

    def run(*cmd, allow_nomatch=False, combined=False):
        try:
            proc = subprocess.run([*sandbox,*cmd], cwd=repo, env=env, capture_output=True, text=True, errors='replace', timeout=7200)
        except (OSError, subprocess.TimeoutExpired) as exc:
            unavailable(f'cannot run {cmd[0]}: {exc}')
        output = proc.stdout + proc.stderr
        with (logs / 'verify.log').open('a') as f:
            print('$', *cmd, '\n', output, file=f)
        if proc.returncode and not (allow_nomatch and proc.returncode == 1):
            raise command_failure(cmd, proc.returncode, output, repo, Path(env['TMPDIR']), logs)
        return output if combined else proc.stdout

    def clean(*options):
        require(run('git', 'rev-parse', 'HEAD').strip() == sha, 'HEAD differs from candidate SHA')
        subs = run('git', 'submodule', 'status', '--recursive').splitlines()
        if any(line.startswith('-') for line in subs):
            unavailable('initialize the pinned recursive submodules before verification')
        require(any(' freeink-sdk' in line for line in subs) and all(line.startswith(' ') for line in subs),
                'submodule differs from pin')
        require(not run('git', 'status', '--porcelain', *options), 'dirty candidate')

    clean('-unormal', '--ignore-submodules=none')
    require(not (repo / 'platformio.local.ini').exists(), 'local PlatformIO override in release checkout')
    require(not run('git', 'grep', '--recurse-submodules', '-IlE', '^(<{7}|>{7}|[|]{7}|={7})( |$)',
                    '--', '.', allow_nomatch=True), 'unresolved conflict marker')
    check_format(run,logs)
    config = dict(json.loads(run('pio', 'project', 'config', '--json-output')))
    require(dict(config['crosspoint'])['version'] == version, 'configured version differs from request')
    for _, target, _ in targets:
        check_config(dict(config[f'env:{target}']), version)
    run(python, '-c', 'import yaml')  # KoreanFontCatalogTest otherwise skips part of the suite.
    manifest = json.loads((repo / 'test/korean_fonts/fixtures/fonts.json').read_text())
    require(re.fullmatch(re.escape(f'https://github.com/{FORK}/releases/download/sd-fonts-') + r'm\d+-b\d+/',
                         manifest['baseUrl']),
            'font manifest points outside Kimchi font releases')
    fixtures = Path(env.get('KIMCHI_SD_FONT_FIXTURES', '/nonexistent'))
    for family in ('KoPubBatang', 'NotoSansExtended'):
        for size in (12, 14, 16, 18):
            if not (fixtures / family / f'{family}_{size}.cpfont').is_file():
                unavailable(f'missing {family} {size}pt fixture; provision KIMCHI_SD_FONT_FIXTURES')
    display = version + ('-rc+' + sha[:7] if kind == 'rc' else '')

    out.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=pio) as tmp, tempfile.TemporaryDirectory(dir=out.parent) as stage:
        work, assets = Path(tmp), Path(stage) / 'assets'
        assets.mkdir()
        env.update(PLATFORMIO_BUILD_DIR=str(pio / 'build'), PLATFORMIO_BUILD_CACHE_DIR=str(repo / '.cache'),
                   TMPDIR=str(work))
        try:
            for i, (board, target, name) in enumerate(targets):
                run('pio', 'run', '-e', target, '-j5')
                built = pio / 'build' / target
                limit = slot_limit(board, (built / 'partitions.bin').read_bytes())
                image = built / 'firmware.bin'
                require(image.stat().st_size <= limit, f'{board}: oversized BIN')
                chip = {'x4': 'esp32c3', 'onepage': 'esp32c61'}.get(board, 'esp32s3')
                info = run('esptool', '--chip', chip, 'image-info', str(image))
                data = image.read_bytes()
                check_image(data, board, display, limit, info)
                require((manifest['baseUrl'] + 'fonts.json\0').encode() in data, f'{board}: wrong font catalog URL')
                if board != 'picco':  # Picco's recovery layout disables OTA in Settings.
                    require(f'https://api.github.com/repos/{FORK}/releases/latest\0'.encode() in data,
                            f'{board}: wrong OTA release URL')
                (assets / name).write_bytes(data)
                if i == 0:
                    env.setdefault('ARDUINOJSON_DIR', str(pio / 'libdeps' / target / 'ArduinoJson/src'))
                    if not (Path(env['ARDUINOJSON_DIR']) / 'ArduinoJson.h').is_file():
                        unavailable('set ARDUINOJSON_DIR to the project ArduinoJson/src')
                    host = str(pio / 'host')
                    run('cmake', '-S', 'test', '-B', host, '-G', 'Ninja', '-DCMAKE_BUILD_TYPE=Release',
                        f'-DPython3_EXECUTABLE={python}')
                    run('cmake', '--build', host, '--parallel', '5')
                    report = logs / 'ctest.xml'
                    run('ctest', '--test-dir', host, '-j4', '--output-on-failure', '--no-tests=error', '--output-junit', str(report))
                    check_report(report)
                    for script in ('test_builtin_header_layout', 'test_builtin_font_tables', 'test_firmware_stats',
                                   'test_release_license'):
                        if script == 'test_builtin_font_tables' and not (repo / 'lib/EpdFont/scripts/share_builtin_tables.py').exists():
                            continue  # Pre-packing release branches have no packed-table suite.
                        output = run(python, f'test/{script}.py', combined=True)
                        passed = ('Built-in theme header normalization: PASS' in output if script == 'test_builtin_header_layout'
                                  else re.search(r'Ran [1-9]\d* tests? in ', output) and output.rstrip().endswith('OK'))
                        require(passed, f'{script}: empty, skipped or incomplete suite')
                    tap = run('node', '--test', '--test-reporter=tap', 'test/firmware_comment.test.js',
                              'test/test_webui_plugin_navigation.cjs')
                    require(re.search(r'^# pass [1-9]\d*$', tap, re.M) and '# skipped 0\n' in tap and
                            '# todo 0\n' in tap, 'node suite empty, skipped or incomplete')
                    for suite in ('clipping_sync', 'sync_extensions'):
                        run('sh', f'test/{suite}/run.sh')
            run(python, 'scripts/build_release_license.py', '--repository', FORK,
                '--env', targets[0][1], '--output', str(work / 'LICENSE'))
            shutil.copyfile(work / 'LICENSE', assets / 'LICENSE')
            license_text = (assets / 'LICENSE').read_text()
            for section in (f'Firmware source revision: {sha}', f'/tree/{sha}', 'FreeInk SDK/NOTICE',
                            'Arduino-wolfSSL/COPYING', 'licenses/GPL-3.0.txt', 'CrossPoint MIT license'):
                require(section in license_text, f'incomplete LICENSE: missing {section}')
            for path in ('LICENSE', 'licenses/GPL-3.0.txt'):
                require((repo / path).read_text().strip() in license_text, f'incomplete LICENSE: missing {path} text')
            require({p.name for p in assets.iterdir()} == {'LICENSE', *(name for _, _, name in targets)},
                    'unexpected publication files')
        finally:
            clean('-uno', '--ignore-submodules=untracked')
        assets.replace(out)
