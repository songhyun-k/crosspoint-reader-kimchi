"""Host regressions for the Plus port's physical coordinates and failure paths."""
from hashlib import sha256
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))
from patch_freeink_display import adapt


def compile_and_run(directory, text, *options):
    src = directory / 'run.cpp'
    src.write_text(text)
    exe = directory / 'check'
    subprocess.run(['c++', '-std=c++20', '-Wall', '-Werror', '-O1', '-I' + str(directory),
                    *map(str, options), src, '-o', exe], check=True)
    subprocess.run([exe], check=True, timeout=15)


class PlusRecovery(unittest.TestCase):
    def test_display_pins_and_legacy_scale(self):
        sdk = ROOT / 'freeink-sdk/libs/display/FreeInkDisplay/src/driver'
        self.assertEqual(sha256(adapt((sdk / 'UcVcom.cpp').read_bytes(), False)).hexdigest(),
                         '96d75e921510a370e39360f04aefafa162b23e6b46112256707fe6ac87ad21f3')
        with tempfile.TemporaryDirectory() as temp:
            d = Path(temp)
            (d / 'BoardConfig.h').write_text('namespace BoardConfig { inline constexpr struct { float uiScale; } DEFAULT_DEVICE{SDK_SCALE}; }')
            for plus, sdk_scale, expected in [(0, 1.25, 1), (0, 1.2, 1), (1, 1.5, 1.5)]:
                compile_and_run(d, '#include "BoardUiScale.h"\nstatic_assert(KIMCHI_BOARD_UI_SCALE == EXPECTED);\nint main(){}',
                                '-I' + str(ROOT / 'lib/GfxRenderer'), f'-DFREEINK_DEVICE_METALIO_EINK4_PLUS={plus}',
                                f'-DSDK_SCALE={sdk_scale}f', f'-DEXPECTED={expected}')

    def test_plus_pass_owns_front_until_completion(self):
        sdk = ROOT / 'freeink-sdk/libs/display/FreeInkDisplay/src/driver/EpdiyDriver.cpp'
        epd = adapt(sdk.read_bytes(), True).decode()
        worker = epd[epd.index('constexpr int kPassStackSize'):epd.index('}  // namespace', epd.index('bool queuePass('))]
        resync = epd[epd.index('void EpdiyDriver::requestResync'):epd.index('void EpdiyDriver::deepSleep')]
        display = epd[epd.index('void EpdiyDriver::display('):epd.index('void EpdiyDriver::copyGrayscaleLsb')]
        gray = epd[epd.index('bool EpdiyDriver::displayGray16ImageStart'):epd.index('bool EpdiyDriver::supportsGray16ImageWindow')]
        with tempfile.TemporaryDirectory() as temp:
            d = Path(temp)
            (d / 'driver.inc').write_text(worker + resync + display + gray)
            pm = (ROOT / 'lib/hal/HalPowerManager.cpp').read_text()
            hold = pm[pm.index('static std::atomic_bool panelPassNeedsClock'):pm.index('#endif', pm.index('static std::atomic_bool panelPassNeedsClock'))]
            clock = pm[pm.index('void HalPowerManager::setPowerSaving('):pm.index('#if FREEINK_DEVICE_METALIO_EINK4_PLUS\nvoid HalPowerManager::sleepOnExpanderKey')]
            (d / 'clock.inc').write_text(hold + '\n' + clock)
            compile_and_run(d, (ROOT / 'test/metalio_plus/EpdiyPassTest.cpp.in').read_text(), '-DFREEINK_DEVICE_METALIO_EINK4_PLUS=1')

    def test_gray_keyboard_never_loans_bw_fallback(self):
        gfx = (ROOT / 'lib/GfxRenderer/GfxRenderer.cpp').read_text()
        gray = gfx[gfx.index('bool GfxRenderer::displayGrayFrame('):gfx.index('bool GfxRenderer::displayGray16Bitmap(')]
        submit = gfx[gfx.index('void GfxRenderer::displayBufferAsync('):gfx.index('void GfxRenderer::waitRefreshComplete(')]
        key = (ROOT / 'src/activities/util/KeyboardEntryActivity.cpp').read_text().split(
            'GUI.drawSideButtonHints(renderer, ">", "<");')[-1].split('void KeyboardEntryActivity::onComplete')[0]
        with tempfile.TemporaryDirectory() as temp:
            for plus in (0, 1):
                compile_and_run(Path(temp), '''#include <cassert>
#include <string>
std::string trace;
struct HalDisplay { enum RefreshMode {FAST_REFRESH}; bool ready=true, accept=true;
 bool supportsAsyncRefresh()const{return ready;} bool displayGray16ImageAsync(const void*,bool)const{trace+='A';return accept;}
 bool displayGray16Image(const void*,bool)const{trace+='G';return accept;} void displayBuffer(RefreshMode,bool)const{trace+='B';}
 void displayBufferAsync(RefreshMode)const{trace+='X';} };
struct GfxRenderer {HalDisplay display; int panelHeight=1; void* grayImage_=nullptr; bool grayFrameActive_=true,fadingFix=false;
 bool isGrayFrame()const{return grayFrameActive_;} void composeGrayImageRows(int,int)const{};
 HalDisplay::RefreshMode applyPromotedRefresh(HalDisplay::RefreshMode r)const{return r;}
 bool displayGrayFrame(HalDisplay::RefreshMode,bool)const; void displayBufferAsync(HalDisplay::RefreshMode=HalDisplay::FAST_REFRESH)const;
 void displayBuffer()const{trace+='B';} };\n''' + gray + submit + 'void key(GfxRenderer& renderer){\n' + key + '''
int main(){GfxRenderer r; key(r); assert(trace==(FREEINK_DEVICE_METALIO_EINK4_PLUS?"A":"B")); trace.clear();
r.display.accept=false; key(r); assert(trace==(FREEINK_DEVICE_METALIO_EINK4_PLUS?"AB":"B")); trace.clear();
r.display.accept=true; r.display.ready=false; key(r); assert(trace==(FREEINK_DEVICE_METALIO_EINK4_PLUS?"G":"B")); trace.clear();
r.display.ready=true; r.fadingFix=true; key(r); assert(trace==(FREEINK_DEVICE_METALIO_EINK4_PLUS?"G":"B")); trace.clear();
r.grayFrameActive_=false; key(r); assert(trace=="B");}
''', f'-DFREEINK_DEVICE_METALIO_EINK4_PLUS={plus}', f'-DCROSSPOINT_GRAY_UI={plus}')

    def test_image_cache_uses_physical_dimensions_and_keeps_an_existing_cover(self):
        image = (ROOT / 'lib/Epub/Epub/blocks/ImageBlock.cpp').read_text()
        header = image[image.index('bool readValidCacheHeader('):image.index('// Suppress repeated failures')]
        probe = image[image.index('bool ImageBlock::needsDecode('):image.index('void ImageBlock::clearRenderFailures')]
        cover = (ROOT / 'lib/Epub/Epub.cpp').read_text().split('bool Epub::generateCoverBmp(', 1)[1]
        before_decode = cover[cover.index('{') + 1:cover.index('  if (!bookMetadataCache')]
        with tempfile.TemporaryDirectory() as temp:
            compile_and_run(Path(temp), '''#include <cassert>
#include <cmath>
#include <HalStorage.h>
std::string getCachePath(const std::string& p){return p;} bool imageFailedThisRender(const std::string&){return false;}
struct GfxRenderer {void physicalRect(int& x,int& y,int& w,int& h) const {w=lround((x+w)*1.5)-lround(x*1.5); h=lround((y+h)*1.5)-lround(y*1.5);}};
struct ImageBlock {int width=200,height=100; std::string imagePath="img.pxc"; bool needsDecode(const GfxRenderer&,int,int) const;};
''' + header + probe + '''std::string getCoverBmpPath(bool,bool){return "cached.bmp";}
bool existing(bool cropped, bool originalThresholds){''' + before_decode + '''return false;}
int main(){storage_test::files["cached.bmp"]={0x42,0x4d}; assert(existing(false,false));
assert(storage_test::files.at("cached.bmp").size()==2); ImageBlock block; GfxRenderer gfx; assert(block.needsDecode(gfx,3,1));
auto& p=storage_test::files["img.pxc"]; p.resize(4+75*150); uint16_t dims[]={300,150}; memcpy(p.data(),dims,4);
assert(!block.needsDecode(gfx,3,1)); p.resize(4); assert(block.needsDecode(gfx,3,1));}
''', '-I' + str(ROOT / 'test/xtc_memory/stubs'))

    def test_zero_realloc_has_exactly_one_owner(self):
        with tempfile.TemporaryDirectory() as temp:
            d = Path(temp)
            (d / 'sdkconfig.h').write_text('#define CONFIG_IDF_TARGET_ESP32S31 1\n#define FREEINK_CAP_BLE_HID_HOST 1\n')
            (d / 'esp_heap_caps.h').write_text('''#include <cstddef>
#include <cstdint>
constexpr int MALLOC_CAP_SPIRAM=1, MALLOC_CAP_8BIT=2;
void* heap_caps_malloc(size_t,uint32_t); void* heap_caps_calloc(size_t,size_t,uint32_t); void* heap_caps_realloc(void*,size_t,uint32_t);
''')
            compile_and_run(d, '''#include <cassert>
#include <esp_heap_caps.h>
int psram=0, fallback=0;
void* heap_caps_malloc(size_t,uint32_t){return nullptr;} void* heap_caps_calloc(size_t,size_t,uint32_t){return nullptr;}
void* heap_caps_realloc(void*,size_t,uint32_t){++psram;return nullptr;}
extern "C" { void* __real_nimble_mem_malloc(size_t){return nullptr;} void* __real_nimble_mem_calloc(size_t,size_t){return nullptr;}
void* __real_nimble_mem_realloc(void*,size_t){++fallback;return nullptr;} void* __real_wr_btdm_osal_malloc(uint32_t,uint32_t){return nullptr;}
void* __wrap_nimble_mem_realloc(void*,size_t); }
int main(){ int p=0; __wrap_nimble_mem_realloc(&p,0); assert(psram==0 && fallback==1);
__wrap_nimble_mem_realloc(&p,8); assert(psram==1 && fallback==2); }
''', ROOT / 'src/platform/S31NimbleMemory.cpp')

    def test_failed_auto_sleep_gets_a_new_timeout(self):
        main = (ROOT / 'src/main.cpp').read_text()
        retry = main[main.index('  const auto trySleep ='):main.index('  const bool userInput =')]
        trigger = main[main.index('  if (sleepTimeoutMs > 0 &&'):main.index('  // With a double-click action')]
        failure = main[main.index('  if (!Storage.prepareForDeepSleep())'):main.index('  halTiltSensor.deepSleep();')]
        with tempfile.TemporaryDirectory() as temp:
            compile_and_run(Path(temp), '''#include <cassert>
#define LOG_ERR(...)
#define LOG_DBG(...)
unsigned long now, lastInputTime, lastActivityTime, sleepTimeoutMs=100;
unsigned long millis(){return now;} int errors, paints, powerOff; bool deepSleepInProgress=true;
struct { bool prepareForDeepSleep(){return false;} } Storage;
struct { void consumePowerGesture(){} } mappedInputManager;
struct { bool frontlightOn=true; } SETTINGS;
struct { void setOn(bool){} } Frontlight;
struct { void goToFullScreenMessage(int){++errors;} void loop(){++paints;} } activityManager;
int STR_SD_SLEEP_FAILED=1; int tr(int key){return key;}
void enterDeepSleep(bool){\n''' + failure + '++powerOff; }\nvoid tick(){\n' + retry + trigger + '''}
int main(){now=100; tick(); tick(); now=199; tick(); assert(!deepSleepInProgress && errors==1 && paints==1 && powerOff==0);
now=200; tick(); assert(errors==2 && paints==2 && powerOff==0);}
''')

    def test_screenshot_includes_each_physical_corner_in_four_orientations(self):
        code = (ROOT / 'src/util/ScreenshotUtil.cpp').read_text().split('bool ScreenshotUtil::saveFramebufferAsBmp', 1)[1]
        with tempfile.TemporaryDirectory() as temp:
            compile_and_run(Path(temp), '''#include <cassert>
#include <array>
#include <bit>
#include <Bitmap.h>
#define LOG_ERR(...)
struct GfxRenderer {
 enum Orientation {Portrait,LandscapeClockwise,PortraitInverted,LandscapeCounterClockwise}; Orientation o=Portrait;
 mutable bool physical=false; struct PhysicalScope { const GfxRenderer& r; PhysicalScope(const GfxRenderer& r):r(r){r.physical=true;} ~PhysicalScope(){r.physical=false;} };
 std::array<uint8_t,152*684> fb{}; const uint8_t* getFrameBuffer() const{return fb.data();}
 int getDisplayWidth() const{return 1216;} int getDisplayHeight() const{return 684;} int getDisplayWidthBytes() const{return 152;}
 Orientation getOrientation() const{return o;}
 int getScreenWidth() const{return o%2 ? (physical?1216:811) : (physical?684:456);}
 int getScreenHeight() const{return o%2 ? (physical?684:456) : (physical?1216:811);}
}; struct ScreenshotUtil{static bool saveFramebufferAsBmp(const char*, const GfxRenderer&);};
bool ScreenshotUtil::saveFramebufferAsBmp''' + code + '''
int main(){ GfxRenderer gfx; for(int o=0;o<4;++o){gfx.o=static_cast<GfxRenderer::Orientation>(o);
 const int w=o%2?1216:684,h=o%2?684:1216; // Each native corner, independently, clockwise from top left.
 const int cornerMap[4][4]={{1,2,3,0},{2,3,0,1},{3,0,1,2},{0,1,2,3}};
 for(int c=0;c<4;++c){gfx.fb.fill(0);int x=(c==1||c==2)?1215:0,y=c>=2?683:0;
 gfx.fb[y*152+x/8]=0x80>>(x%8); assert(ScreenshotUtil::saveFramebufferAsBmp("shot.bmp",gfx));
 const auto& b=storage_test::files.at("shot.bmp"); BmpHeader hdr; memcpy(&hdr,b.data(),sizeof(hdr));
 assert(!gfx.physical && hdr.infoHeader.biWidth==w && hdr.infoHeader.biHeight==h);
 int k=cornerMap[o][c],outX=(k==1||k==2)?w-1:0, outY=k>=2?h-1:0; uint32_t at=hdr.fileHeader.bfOffBits;
 assert(b.at(at+(h-1-outY)*((w+31)/32*4)+outX/8)&(0x80>>(outX%8)));
 int ones=0; for(size_t i=at;i<b.size();++i) ones+=std::popcount(b[i]); assert(ones==1); } }}
''', '-I' + str(ROOT / 'test/xtc_memory/stubs'), '-I' + str(ROOT / 'lib/GfxRenderer'),
                            ROOT / 'lib/GfxRenderer/BitmapHelpers.cpp')


if __name__ == '__main__':
    unittest.main()
