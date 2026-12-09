"""Compile the installed Plus policy against the SDK HAL stubs, with no device access."""
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))
from patch_metalio_plus import PATCHES, apply


class PlusPolicy(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.project = Path(temp.name).resolve()
        (self.project / 'freeink-sdk').symlink_to(ROOT / 'freeink-sdk', target_is_directory=True)
        self.sdk = self.project / 'freeink-sdk/libs/hardware'
        self.deps = self.project / '.pio/libdeps/metalio_eink4_plus'
        for name in PATCHES:
            dst = self.deps / name
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(self.sdk / name, dst)

    def test_private_copies_and_hardware_limits(self):
        apply(self.project, self.deps)
        stamps = [(self.deps / name).stat().st_mtime_ns for name in PATCHES]
        apply(self.project, self.deps)
        self.assertEqual(stamps, [(self.deps / name).stat().st_mtime_ns for name in PATCHES])
        driver = (self.deps / 'SDCardManager/src/SdmmcBlockDevice.cpp').read_text()
        self.assertEqual(driver, (self.sdk / 'SDCardManager/src/SdmmcBlockDevice.cpp').read_text())
        self.assertIn('host.max_freq_khz = SDMMC_FREQ_HIGHSPEED;', driver)
        self.assertIn('slot.width = pins.busWidth;', driver)
        light = self.sdk / 'FrontlightManager'
        binary = self.project / 'check'
        subprocess.run(['c++', '-std=c++17', '-DFREEINK_DEVICE_METALIO_EINK4_PLUS=1',
                        '-I' + str(light / 'test/host/stubs'), '-I' + str(light / 'include'),
                        '-I' + str(self.deps / 'BoardConfig/include'), '-I' + str(self.sdk / 'BoardConfig/include'),
                        str(self.deps / 'FrontlightManager/src/FrontlightManager.cpp'), '-x', 'c++', '-', '-o', str(binary)],
                       input='''#include <FrontlightManager.h>
#include <BoardConfig.h>
#include <MetalioEInk4PlusBoard.h>
#include <cassert>
int main() {
  constexpr auto sd = BoardConfig::DEFAULT_DEVICE.sdmmc;
  static_assert(sd.busWidth == 4 && sd.clk == 24 && sd.cmd == 25 && sd.d0 == 20);
  static_assert(sd.d1 == 21 && sd.d2 == 22 && sd.d3 == 23);
  assert(!freeink::metalioplus::prepareKeyWake());  // expander NACK, IRQ reads high
  FrontlightManager light;
  light.begin();
  light.setColorTemperature(50);
  light.setBrightness(100);
  assert(pwmDuty[0] == 102 && pwmDuty[1] == 102);
  light.setColorTemperature(25);
  assert(pwmDuty[0] == 102 && pwmDuty[1] == 51);
  light.setBrightnessLevel(1);
  assert(pwmDuty[0] > 0);
  light.off();
  assert(pwmDuty[0] == 0 && pwmDuty[1] == 0);
}
''', text=True, check=True)
        subprocess.run([binary], check=True)

    def test_upgrades_both_previous_one_bit_copies(self):
        apply(self.project, self.deps)
        board = self.deps / 'BoardConfig/include/BoardConfig.h'
        sd = self.deps / 'SDCardManager/src/SdmmcBlockDevice.cpp'
        good_board, good_sd = board.read_bytes(), sd.read_bytes()
        board.write_bytes(good_board.replace(b'{24, 25, 20, 21, 22, 23, 4}',
                                             b'{24, 25, 20, PIN_UNASSIGNED, PIN_UNASSIGNED, PIN_UNASSIGNED, 1}'))
        sd.write_bytes(good_sd.replace(b'SDMMC_FREQ_HIGHSPEED;  // 40 MHz (SDMMC_FREQ_DEFAULT is 20 MHz)',
                                       b'SDMMC_FREQ_DEFAULT;  // Plus: 1-bit / 20 MHz'))
        self.assertNotEqual(board.read_bytes(), good_board)
        self.assertNotEqual(sd.read_bytes(), good_sd)
        apply(self.project, self.deps)
        self.assertEqual(board.read_bytes(), good_board)
        self.assertEqual(sd.read_bytes(), good_sd)

    def test_no_partial_patching_or_writes_through_symlinks(self):
        name = 'FrontlightManager/src/FrontlightManager.cpp'
        dest = self.deps / name
        dest.unlink()
        dest.symlink_to(self.sdk / name)
        with self.assertRaises(ValueError):
            apply(self.project, self.deps)
        dest.unlink()
        dest.write_text('unreviewed copy')
        with self.assertRaises(ValueError):
            apply(self.project, self.deps)
        first = next(iter(PATCHES))
        self.assertEqual((self.deps / first).read_bytes(), (self.sdk / first).read_bytes())


if __name__ == '__main__':
    unittest.main()
