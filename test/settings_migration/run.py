"""Use the existing PlatformIO ArduinoJson headers; ARDUINOJSON_DIR can override their location."""
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[2]
HERE = Path(__file__).resolve().parent
arduinojson = os.environ.get("ARDUINOJSON_DIR") or next((ROOT / ".pio/libdeps").glob("*/ArduinoJson/src"), None)
if not arduinojson or not (Path(arduinojson) / "ArduinoJson.h").is_file():
    print("SKIP: install the project PlatformIO libraries or set ARDUINOJSON_DIR")
    sys.exit(77)

with tempfile.TemporaryDirectory() as directory:
    work = Path(directory)

    def stub(path, contents):
        header = work / path
        header.parent.mkdir(parents=True, exist_ok=True)
        header.write_text("#pragma once\n" + contents + "\n")

    # Keep the real persistence visitor, menu builders and metadata without linking an activity or hardware.
    for name in ("CrossPointSettings.cpp", "SettingsList.cpp", "SettingsList.h"):
        shutil.copyfile(ROOT / "src" / name, work / name)
    metadata = (ROOT / "src/activities/settings/SettingsActivity.h").read_text().split("class SettingsActivity final")[0]
    stub("activities/settings/SettingsActivity.h", metadata)
    stub("activities/UiListActivity.h", "")
    stub("components/OptionPopup.h", "")
    stub("components/UITheme.h", "namespace UITheme { inline bool supportsCoverGrid() { return false; } }")
    stub("HalClock.h", "inline struct { bool isAvailable() const { return false; } } halClock;")
    stub("HalFrontlight.h", """inline struct {
        bool present() const { return false; }
        bool hasColorTemperature() const { return false; }
    } Frontlight;""")
    stub("HalTiltSensor.h", "inline struct { bool isAvailable() const { return false; } } halTiltSensor;")
    stub("HalGPIO.h", "inline struct { bool hasToggleSwitch() const { return false; } } gpio;")
    stub("BoardConfig.h", """namespace BoardConfig {
        enum class Board { XteinkX3, XteinkX3Uc8279, XteinkX4, XteinkX4Pro };
        enum class InputStyle { DigitalConfirmPowerHold, Touch };
        inline struct { Board board; InputStyle inputStyle; } ACTIVE{Board::XteinkX4Pro, InputStyle::Touch};
        inline constexpr struct { float uiScale; } DEFAULT_DEVICE{FREEINK_DEVICE_METALIO_EINK4_PLUS ? 1.5f : 1.0f};
        inline bool isEegoA4() { return false; }
        inline bool hasHomeKey() { return true; }
        inline bool hasTouch() { return true; }
        inline bool isX4Pro() { return true; }
    }""")
    stub("Arduino.h", "#include <string>\nusing String = std::string;")
    stub("base64.h", "namespace base64 { std::string encode(const char*); }")
    stub("MD5Builder.h", """struct MD5Builder {
        void begin(); void add(const char*); void calculate(); std::string toString();
    };""")
    subprocess.run([sys.executable, "scripts/gen_i18n.py", "lib/I18n/translations", str(work), "--src-dirs", str(HERE), "--builtin-langs", "en,ko"],
                   cwd=ROOT, stdout=subprocess.DEVNULL, check=True)
    includes = [work, arduinojson,
                "test/korean_fonts/stubs", "test/xtc_memory/stubs", "src", "src/activities/settings",
                "lib/I18n", "lib/EpdFont", "lib/Epub", "lib/GfxRenderer", "lib/Serialization", "lib/BlePageTurner/include",
                "freeink-sdk/libs/network/BleKeyboardHost/include", "lib/HttpHeader", "lib/KOReaderSync"]
    for plus in (0, 1):
        subprocess.run(["c++", "-std=c++20", "-DCP_HYPHENATION_LANGS=0", f"-DFREEINK_DEVICE_METALIO_EINK4_PLUS={plus}",
                    "-ffunction-sections", "-fdata-sections",
                    *(f"-I{p}" for p in includes), work / "CrossPointSettings.cpp", work / "SettingsList.cpp",
                    work / "I18nStrings.cpp", "src/ReaderFontSizes.cpp", "lib/I18n/I18n.cpp",
                    "lib/KOReaderSync/KOReaderCredentialStore.cpp", HERE / "SettingsMigrationTest.cpp",
                    "-Wl,-dead_strip" if sys.platform == "darwin" else "-Wl,--gc-sections",
                    "-o", work / "settings"], cwd=ROOT, check=True)
        subprocess.run([work / "settings"], check=True)
