import hashlib
from pathlib import Path
import struct
import tempfile
import unittest
from unittest.mock import Mock
import xml.etree.ElementTree as ET

if __package__:
    from .verify import REQUIRED, check_config, check_format, check_image, check_report, command_failure, matrix, slot_limit
    from .integrate import InfrastructureError
else:
    from verify import REQUIRED, check_config, check_format, check_image, check_report, command_failure, matrix, slot_limit
    from integrate import InfrastructureError


class VerificationTests(unittest.TestCase):
    def test_matrix_is_independent_of_candidate(self):
        branch = [('x4', 'gh_release', 'firmware.bin'), ('x4pro', 'x4pro-gh_release', 'firmware-x4pro.bin'),
                  ('onepage', 'onepage-gh_release', 'firmware-onepage.bin')]
        self.assertEqual(list(matrix('develop')), branch)
        self.assertEqual(list(matrix('sync')), branch)
        for kind, suffix in [('rc', 'gh_release_rc'), ('stable', 'gh_release')]:
            targets = list(matrix(kind))
            self.assertEqual({b for b, _, _ in targets},
                             set('x4 x4c x4pro sticky picco papermono metalio_eink4 eego_a4 onepage'.split()))
            self.assertEqual(len({n for _, _, n in targets}), 9)
            for board, env, name in targets:
                self.assertEqual(env, suffix if board == 'x4' else board + '-' + suffix)
                self.assertEqual(name, 'firmware.bin' if board == 'x4' else f'firmware-{board}.bin')
        with self.assertRaises(ValueError):
            list(matrix('master'))

    def test_format_gate_pins_ci_version_and_never_rewrites_sources(self):
        with tempfile.TemporaryDirectory() as tmp:
            logs=Path(tmp)
            listing=logs/'clang-format-files.txt'
            run=Mock(side_effect=['clang-format version 21.1.8\n','src/a.cpp\0test/a b.h\0',''])
            check_format(run,logs)
            self.assertEqual(listing.read_text(),'./src/a.cpp\n./test/a b.h\n')
            self.assertEqual(run.call_args.args,('clang-format-21','--style=file','--dry-run','--Werror',f'--files={listing}'))
            for results in (['clang-format version 23.1.0'],['clang-format version 21.1.8','']):
                with self.assertRaises(InfrastructureError): check_format(Mock(side_effect=results),logs)

    def test_capacity_and_vendor_recovery_layout(self):
        import csv
        root=Path(__file__).resolve().parents[2]
        kinds={'app':0,'data':1}; sub={'nvs':2,'ota':0,'factory':0,'ota_0':16,'ota_1':17,'spiffs':130,'coredump':3}
        for board,filename,limit in [('x4','partitions.csv',0x640000),('picco','partitions_picco.csv',0xe70000)]:
            rows=[line for line in (root/filename).read_text().splitlines() if line and not line.startswith('#')]
            entries=b''.join(struct.pack('<HBBII16sI',0x50aa,kinds[t.strip()],sub[s.strip()],int(o,16),int(z,16),n.strip().encode(),0)
                             for n,t,s,o,z,_ in csv.reader(rows))
            tail=b'\xff'*32
            self.assertEqual(slot_limit(board,entries+tail),limit)
            for bad in (entries[32:],entries[:64]+entries[96:],entries+entries[:32],
                        entries.replace(struct.pack('<I',limit),struct.pack('<I',limit-4096))):
                with self.assertRaises(ValueError): slot_limit(board,bad+tail)

    def test_binary_requires_board_display_version_and_both_valid_digests(self):
        version = '2.1.0-kimchi.1-rc+0123456'
        def fixture(chip=9, extra=b''):
            header = bytearray(24)
            header[0], header[1], header[12], header[23] = 0xe9, 1, chip, 1
            segment = b'CROSSPOINT-BOARD-V1:x4pro;\0CrossPoint-ESP32-' + version.encode() + b'\0' + extra
            checksum = 0xef
            for byte in segment:
                checksum ^= byte
            body = header + struct.pack('<II', 0, len(segment)) + segment
            body += bytes((15 - len(body) % 16)) + bytes([checksum])
            digest = hashlib.sha256(body).digest()
            return bytes(body) + digest, f'Checksum: {checksum:#x} (valid)\nValidation hash: {digest.hex()} (valid)\n'
        image, info = fixture()
        cap = len(image)
        check_image(image, 'x4pro', version, cap, info)
        other_chip, chip_info = fixture(20)
        other_tag, tag_info = fixture(extra=b'CROSSPOINT-BOARD-V1:sticky;')
        for raw, ver, limit, result in [
            (image, version, cap - 1, info), (image, version.split('-rc')[0], cap, info),
            (other_chip, version, cap, chip_info), (other_tag, version, len(other_tag), tag_info),
            (image[:-1] + bytes([image[-1] ^ 1]), version, cap, info),
            (image, version, cap, info.replace('(valid)', '(invalid)', 1)),
            (image, version, cap, info.splitlines()[0]),
        ]:
            with self.subTest(ver=ver, result=result), self.assertRaises(ValueError):
                check_image(raw, 'x4pro', ver, limit, result)

    def test_failed_command_compares_diagnostics_not_execution_metadata(self):
        with tempfile.TemporaryDirectory() as d:
            repo=Path(d)
            def failure(run, *, name='KimchiSettingsMigration', member='hasColorTemperature', header='SettingsList.h', extra=''):
                tmp=repo/'.pio'/('tmp'+str(run)*8); logs=repo/'.pio'/f'kimchi-verify-{run}'; logs.mkdir(parents=True,exist_ok=True)
                root=ET.Element('testsuite'); case=ET.SubElement(root,'testcase',name=name,time=str(run))
                ET.SubElement(case,'failure',message='Failed')
                src=tmp/('tmp'+str(9-run)*8)
                diag=f"{src}/{header}:318:51: error: no member named '{member}' in '(unnamed struct at {src}/HalFrontlight.h:2:8)'"
                output=f'{run}/1362 Test #{run+4}: {name} .....***Failed {run}.99 sec\n{diag}\n{extra}'
                ET.SubElement(case,'system-out').text=diag+'\n'+extra
                report=logs/'ctest.xml'; ET.ElementTree(root).write(report)
                return command_failure(('ctest','--output-junit',str(report)),8,output,repo,tmp,logs)
            first=failure(1); second=failure(2)
            self.assertNotEqual(str(first),str(second)); self.assertEqual(first.signature,second.signature)
            for change in (dict(name='OtherTest'),dict(member='present'),dict(header='Other.h')):
                self.assertNotEqual(first.signature,failure(2,**change).signature)
            many='\n'.join(f'src/meta.cpp:1: error: symbol {n}' for n in range(6))
            self.assertNotEqual(failure(1,extra=many+'0').signature,failure(2,extra=many+'1').signature)

    def test_different_assertions_in_the_same_suite_do_not_match(self):
        root=Path('/repo')
        def failure(text):
            return command_failure(('cmake','--build','test'),1,text,root,root/'tmp',root/'logs').signature
        self.assertNotEqual(failure('FAIL: test_a\nAssertionError: expected 0xff'),
                            failure('FAIL: test_b\nAssertionError: expected 0xff'))
        self.assertNotEqual(failure('test.cpp:42: Failure\nExpected: 0xff\n  Actual: 1'),
                            failure('test.cpp:42: Failure\nExpected: 0xff\n  Actual: 2'))

    def test_ctest_summary_without_a_root_cause_never_authorizes_repair(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d); report=root/'ctest.xml'
            cmd=('ctest','--output-junit',str(report))
            for xml in ('broken XML','<testsuite><testcase name="Case"><failure message="Failed"/></testcase></testsuite>'):
                report.write_text(xml)
                with self.assertRaises(InfrastructureError):
                    command_failure(cmd,8,'1 - Case (Failed)',root,root/'tmp',root)

    def test_enabled_flags_not_comments_or_conflicting_overrides(self):
        version = '2.1.0-kimchi.0'
        flags = ['-DCP_HYPHENATION_LANGS=0', rf'-DCROSSPOINT_RELEASE_VERSION=\"{version}\"']
        opts = dict(custom_i18n_builtin_langs='en,ko', build_flags=flags,
                    extra_scripts=['pre:scripts/gen_i18n.py', 'post:scripts/check_app_size.py'])
        check_config(opts, version)
        for override in [dict(custom_i18n_builtin_langs='en'), dict(extra_scripts=[]),
                         dict(build_flags=['; ' + flags[0], flags[1]]),
                         dict(build_flags=flags + ['-DCP_HYPHENATION_LANGS=1'])]:
            with self.subTest(override=override), self.assertRaises(ValueError):
                check_config(opts | override, version)

    def test_ctest_green_summary_does_not_hide_missing_or_skipped_coverage(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 'report.xml'
            root = ET.Element('testsuite')
            for name in REQUIRED:
                ET.SubElement(root, 'testcase', name=name, status='run')
            def check():
                ET.ElementTree(root).write(path)
                check_report(path)
            check()
            ET.SubElement(root[0], 'system-out').text = 'Ran 6 tests in 0.01s\nOK (skipped=1)'
            with self.assertRaisesRegex(ValueError, 'nested test skipped'):
                check()
            root[0].set('status', 'notrun')
            with self.assertRaisesRegex(ValueError, 'did not pass'):
                check()
            del root[0]
            with self.assertRaisesRegex(ValueError, 'missing required tests'):
                check()


if __name__ == '__main__':
    unittest.main()
