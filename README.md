# CrossPoint Reader Kimchi

`develop`은 공식 [개발 브랜치](https://github.com/crosspoint-reader/crosspoint-reader/tree/develop)의 변경을 Kimchi 기능과 함께 검증하는 브랜치입니다. 공식 릴리스 태그를 따라가는 `sync/upstream-*`와 별개입니다. Kimchi 2.1 정식 릴리스나 OTA 배포가 아닙니다. 기기 평가에는 `CROSSPOINT_RC_HASH`를 지정한 RC 빌드 프로필(예: `gh_release_rc`, `onepage-gh_release_rc`)을 사용하세요. `gh_release`는 같은 버전의 정식 OTA를 다시 제안하지 않으므로 이 브랜치에서는 크기·컴파일 검증에만 사용합니다.

- 한국어·영어 UI, 기본 한국어와 QWERTY 입력.
- 내장 Pretendard 기반 10pt UI(한글 2,350자)와 KoPub Batang 기반 14pt 본문(한글 11,172자·한자 4,620자). SD 폰트 설치 없이 한글을 읽을 수 있습니다.
- 합성 굵은꼴, 한국어 글자 단위 양끝정렬(기본 켬), 공식 2.0 방식의 문단 들여쓰기(끔 또는 공백 1~5칸, 새 설정은 2칸).
- XTC 1비트 스트리밍과 메모리 부족 시 폰트 캐시 해제·1회 재시도, X4 ADC 배터리 상단 보정.
- 원본 `.cpfont` 다운로드·관리와 내장 Noto Sans를 유지합니다. 2.0.0에서 Noto Serif는 SD 글꼴로 제공됩니다. KO의 `.epdfont`는 지원하지 않습니다.

## Kimchi 설치·업데이트

[펌웨어 릴리스](https://github.com/songhyun-k/crosspoint-reader-kimchi/releases/latest)에서 해당 버전이 기기용으로 배포됐는지 먼저 확인하세요. SD 업데이트를 지원하는 기기는 아래 이름의 앱 이미지를 사용합니다. 기존 파티션 테이블을 유지하며, 다른 보드의 이미지를 설치하면 안 됩니다. 업데이트 전 SD 카드의 책과 설정을 백업하세요. 내부 플래시는 SD 백업에 포함되지 않습니다. X3/X4에서 인도계 글꼴을 사용하면 공식 2.1과 마찬가지로 첫 SPIFFS 파티션을 글꼴 캐시로 씁니다. 이전 펌웨어가 그곳에 저장한 데이터는 덮어쓸 수 있습니다.

| 기기 | 앱 이미지 |
|---|---|
| Xteink X4 / X3 (ESP32-C3) | `firmware.bin` |
| reTerminal Sticky | `firmware-sticky.bin` |
| Xteink X4Pro | `firmware-x4pro.bin` |
| M5PaperMono | `firmware-papermono.bin` |
| Xteink X4 Classic | `firmware-x4c.bin` |
| Metalio E-Ink 4 | `firmware-metalio_eink4.bin` |
| EEGOREAD A4 | `firmware-eego_a4.bin` |
| BOOX Picco (SD/OTA 자가 업데이트 미지원) | `firmware-picco.bin` |
| OnePage (ESP32-C61, 2.1 개발 빌드) | `firmware-onepage.bin` |

**Metalio E-Ink 4 Plus(ESP32-S31)**: RickyOS Plus 1.3.1을 사용하던 실기 1대에서 Kimchi 설치·부팅과 기본 동작을 확인했습니다. [설치한 빌드와 남은 실기 점검](docs/kimchi-metalio-plus.ko.md#실기-확인-기록)을 참고하세요. Plus는 개발 전용이며, 정식·RC·OTA 배포 대상이 아닙니다. **위 표의 일반형 E-Ink 4(ESP32-S3) 이미지를 Plus에 설치하지 마세요.**

Kimchi 설치 후 OTA는 이 저장소의 최신 펌웨어를 조회합니다. 추가 SD 폰트는 기기의 폰트 관리 메뉴에서 내려받을 수 있으며, KoPubBatang 12·14·16·18pt를 제공합니다. 폰트 릴리스는 펌웨어의 `latest`와 별도로 관리합니다.

장기 브랜치 `master`에는 upstream 변경을 merge하며, 공개된 이력을 rebase하지 않습니다. 버전은 `<upstream>-kimchi.<번호>` 형식입니다. 이식 출처는 [crosspoint-reader-ko](https://github.com/crosspoint-reader-ko/crosspoint-reader-ko)이며, 아래 원본 설명과 달리 Kimchi의 UI 언어는 한국어·영어이고 언어별 하이픈 패턴은 포함하지 않습니다.

현재 배포는 자동 테스트·빌드 검증 기준이며, 실기기 화면·설치 검증을 완료했다는 의미는 아닙니다.

자체 기능·최적화는 Kimchi `master`에서 작업 브랜치를 만들고 검증 후 다시 통합합니다. 정식판에 넣을 upstream 업데이트는 별도 동기화 브랜치에서 merge합니다. 원격 역할·검증·승인·후속 작업의 기준은 [Kimchi 저장소·브랜치 운영](docs/kimchi-workflow.md)을 따릅니다. 아래 원본 문서의 `develop` 기여 규칙은 Kimchi 자체 개발 기준이 아닙니다.

## Upstream CrossPoint Reader

[![Fund contributors](https://img.shields.io/badge/%F0%9F%91%91_Fund_contributors-royalty.dev-BB953A?style=for-the-badge&labelColor=1a1a1a)](https://app.royalty.dev/crosspoint-reader/crosspoint-reader)

CrossPoint is open-source e-reader firmware - community-built, fully hackable, free forever. It's maintained by a growing community of developers and readers who believe your device should do what you want - not what a manufacturer decided for you.

### Now running on:

- **ESP32C3-based** Xteink X4 and X3.
- **ESP32S3-based** Xteink X4Pro and X4Classic, Seeed reTerminal Sticky, M5PaperMono, Metalio E-Ink 4, EEGOREAD A4 and Boox Picco.
- **ESP32C61-based** OnePage Reader

Check [our Devices page](https://crosspointreader.com/devices) for the full list.

![CrossPoint Reader running on Xteink device](./docs/images/cover.jpg)

> If you're planning to buy an Xteink device, consider purchasing an **X3/X4 Developer Edition** through https://crosspointreader.com. CrossPoint receives a small share of each sale, helping fund development costs.

## What can CrossPoint do?

- **Reader engine**: EPUB 2/3 rendering with embedded-style option, image handling, hyphenation, kerning, adaptive table layouts, native CJK ruby annotations, chapter navigation, footnotes, bookmarks, dictionary lookups ([StarDict](docs/dictionary.md)), go-to-percent, auto page turn, orientation control, focus reading, KOReader progress sync and more.

- **Various formats**: native handling for `.epub`, `.xtc/.xtch`, `.txt`, and `.bmp`.

- **Touch reading**: follow EPUB links and look up words in the dictionary on touch-enabled devices.

- **Highlights and clippings**: highlight text in EPUBs and save excerpts as clippings. Use the reader menu on button devices, or hold a word and drag the selection handles on touch devices. Look up selected words or phrases in the dictionary. Enable Sync Clippings to sync saved excerpts through a compatible CrossPoint Sync server. See [Clippings and Highlights](USER_GUIDE.md#53-clippings-and-highlights).

- **Screenshots.**

- **Custom fonts**: install your favorite fonts on the SD card.

- **Tilt page turn (X3 and Sticky)**.

- **Bluetooth page turners**: pair a remote under Settings → Connectivity → Bluetooth Page Turner. Map short and long presses to page turns, chapter navigation, the reader menu, or clipping selection.

- **USB Drive mode**: on supported boards, including X4 Pro and the Metalio Plus development build, choose **File Transfer → USB Drive** to access the SD card. Eject it on the computer before leaving USB Drive.

- **Library workflow**: indexed title/author search, recently-added and alphabetical views, multilingual grouping, folder browser, recent books, and SD-cache management.

- **Wireless workflows**:
  
  - File transfer web UI
  - EPUB Optimizer
  - Web settings UI/API (edit many device settings from browser)
  - WebSocket fast uploads
  - WebDAV handler
  - AP mode (hotspot) and STA mode (join existing Wi-Fi), both with QR helpers
  - Calibre wireless connect flow
  - OPDS browser with saved servers (up to 8), search, pagination, and direct download; hold Back for one second and release in a catalog to return to the main menu
  - OTA update checks and installs from GitHub releases

- **Customization**: night mode, multiple themes (Classic, Lyra, Lyra Extended, RoundedRaff), sleep screen modes including transparent overlays, front/side button remapping, status bar controls, power-button behavior, refresh cadence, and more.

- **Localization**: 34 UI languages and counting, including CJK font fallback and RTL support.

- **SD card plugins**: install plugins for book catalogs, downloads, and tools in the device's web interface. Enable Plugins under Settings → Connectivity to show them on Home. On-device plugins use existing firmware screens and operations. JavaScript runs in a browser on your phone or computer, and its page must stay open while it works. Plugins follow [CrossPoint's reading-focused scope](SCOPE.md#out-of-scope). See the [plugin guide](docs/sd-plugins.md).

### Coming soon:

- More themes.

- Much more! stay tuned.

---

## USB-locked devices (Xteink Unlocker)

Some Xteink units purchased from third-party stores (e.g. AliExpress) ship with USB flashing locked from the factory.
If your device is locked, you will need to use the **Xteink Unlocker** tool available at
https://crosspointreader.com/#unlock-tool before you can flash CrossPoint.

**You do not need this tool if you bought your device directly from xteink.com.** Those units are not locked.

**Not sure if your device is locked?** Power it on, connect the USB-C cable, and try flashing via the web flasher first (see
[Install firmware](#install-firmware) below). If the browser's serial device picker does not show your device, try a different
USB port or browser before assuming the device is locked. Only reach for the unlocker if the device still doesn't appear.

> ### ⚠️ WARNING: READ THIS BEFORE USING THE UNLOCKER ⚠️
> 
> **The only officially supported firmwares in the unlock tool are CrossPoint and CrossInk.**
> 
> Flashing any other firmware on a USB-locked device may **permanently brick the device** or leave it **permanently
> stuck on that firmware with no recovery path**. Once USB flashing is re-locked, your only way back is via OTA, and if
> the firmware you flashed doesn't support OTA, **there is no way out**.

## Install firmware

### Web installer (recommended)

1. Connect your device to your computer via USB-C and wake/unlock the device
2. Go to https://crosspointreader.com/#flash-tools, select your device (X3, X4, Xteink X4Pro, Seeed reTerminal Sticky, or M5PaperMono), and choose an official CrossPoint release.

### Web installer (specific version)

1. Connect your device to your computer via USB-C and wake/unlock the device
2. Download the firmware file for your device from [Releases](https://github.com/crosspoint-reader/crosspoint-reader/releases), or compile yourself.
3. Go to https://crosspointreader.com/#flash-tools, select your device, click "Custom .bin" and upload the firmware file.

### Revert to Official Firmware

To revert to the official firmware, you can also flash the latest official firmware using https://crosspointreader.com/#flash-tools.

### Command line

1. Install [`esptool`](https://github.com/espressif/esptool):

```bash
pip install esptool
```

2. Download the firmware file for your device from the [releases page](https://github.com/crosspoint-reader/crosspoint-reader/releases).
3. Connect your device via USB-C.
4. Find the device port. On Linux, run `dmesg` after connecting. On macOS:

```bash
log stream --predicate 'subsystem == "com.apple.iokit"' --info
```

5. Flash an X3 or X4:

```bash
esptool.py --chip esp32c3 --port /dev/ttyACM0 --baud 921600 write_flash 0x10000 /path/to/firmware.bin
```

   Flash an Xteink X4Pro, Seeed reTerminal Sticky, or M5PaperMono:

```bash
esptool.py --chip esp32s3 --port /dev/ttyACM0 --baud 921600 write_flash 0x10000 /path/to/firmware.bin
```

### Manual

See [Development quick start](#development-quick-start) below.

---

## Custom SD-card fonts

On devices with external RAM enabled in CrossPoint, copy `.ttf`, `.otf`, or `.ttc` files to the SD card and select them as reader fonts. Put one file in `/fonts/` or `/.fonts/`, or put one family's files in a subfolder. See the [SD card font guide](./docs/sd-card-fonts.md) for the folder layout and styles.

On other devices, convert the font to `.cpfont` first. `.cpfont` files also work on devices with external RAM enabled and have better performance. No firmware reflash is needed to add fonts.

To make `.cpfont` files:

1. Go to https://crosspointreader.com/fonts and open the "SD-card font builder" form.
2. Upload up to four styles (regular, bold, italic, bold-italic), set the family name, point sizes, and Unicode range.
3. Download the generated `.cpfont` files.
4. Copy them to your SD card under `/fonts/YourFont/` (or `/.fonts/YourFont/` to hide the folder).
5. Select the font on the device from the font settings.

Conversion runs the firmware repo's `lib/EpdFont/scripts/fontconvert_sdcard.py` script unmodified, so output matches a local host build.

---

## Documentation

- [User Guide](./USER_GUIDE.md)
- [Web server usage](./docs/webserver.md)
- [Web server endpoints](./docs/webserver-endpoints.md)
- [Project scope](./SCOPE.md)
- [Contributing docs](./docs/contributing/README.md)
- [Touch and UI development](./docs/contributing/touch-and-ui.md) - how to build new screens on the FreeInkUI activity bases (UiListActivity and friends), plus build envs for the non-Xteink touch devices

---

## Development quick start

### Prerequisites

- [pioarduino PlatformIO Core](https://github.com/pioarduino/platformio-core) or [VS Code + pioarduino IDE](https://github.com/pioarduino/pioarduino-vscode-ide)
- Python 3.8+
- `clang-format` 21
- USB-C cable supporting data transfer

### Setup

```bash
git clone --recursive https://github.com/crosspoint-reader/crosspoint-reader
cd crosspoint-reader

# if cloned without --recursive:
git submodule update --init --recursive
```

### Nix/NixOS

Nix/NixOS users can enter the development shell with either `nix develop` (flakes) or `nix-shell`:

```bash
nix develop -f nix
# or
nix-shell nix
```

To flash a connected ESP32-C3 device, enable PlatformIO's udev rules in your NixOS configuration:

```nix
services.udev.packages = with pkgs; [ platformio-core.udev ];
```

After rebuilding the system configuration, reconnect the device or reload udev rules.

### Build / flash / monitor

```bash
pio run --target upload
```

### Contributor pre-PR checks

```bash
./bin/clang-format-fix
pio check -e default
pio run -e default
```

### Debugging

After flashing the new features, it’s recommended to capture detailed logs from the serial port.

First, make sure all required Python packages are installed:

```python
python3 -m pip install pyserial colorama matplotlib
```

After that run the script:

```sh
# For Linux
# This was tested on Debian and should work on most Linux systems.
python3 scripts/debugging_monitor.py

# For macOS
python3 scripts/debugging_monitor.py /dev/cu.usbmodem2101
```

Minor adjustments may be required for Windows.

---

## Internals

CrossPoint Reader is pretty aggressive about caching data down to the SD card to minimise RAM usage. The ESP32-C3 only has ~380KB of usable RAM, so we have to be careful. A lot of the decisions made in the design of the firmware were based on this constraint.

### Data caching

The first time chapters of a book are loaded, they are cached to the SD card. Subsequent loads are served from the
cache. This cache directory exists at `.crosspoint` on the SD card. The structure is as follows:

```text
.crosspoint/
├── epub_<hash>/         # one directory per book, named by content hash
│   ├── progress.bin     # reading position (chapter, page, etc.)
│   ├── cover.bmp        # generated cover image
│   ├── book.bin         # metadata: title, author, spine, TOC
│   ├── css_rules.cache  # parsed CSS rule cache
│   ├── img_*            # rendered image cache files
│   └── sections/        # per-chapter layout cache
│       ├── 0.bin
│       ├── 1.bin
│       └── ...
├── settings.json        # device settings
├── state.json           # resume/runtime state
└── recent.json          # recent books list
```

Removing `/.crosspoint` clears all cached metadata and forces a full regeneration on next open. Book deletes, overwrites, and moves done through the firmware or web UI clear or re-key matching caches; manual SD-card edits may leave stale cache directories behind.

For more details on the internal file structures, see the [file formats document](./docs/file-formats.md).

---

## Contributing

Contributions are welcome. If you're new to the codebase, start with the [contributing docs](./docs/contributing/README.md). For things to work on, check the [ideas discussion board](https://github.com/crosspoint-reader/crosspoint-reader/discussions/categories/ideas) — leave a comment before starting so we don't duplicate effort.

Everyone here is a volunteer, so please be respectful and patient. For governance and community expectations, see [GOVERNANCE.md](./GOVERNANCE.md).

---

## Community forks

One of the best things about open source is that anyone can take the code in a different direction. If you need something outside CrossPoint's [scope](./SCOPE.md), check out the community forks:

- [CrossInk](https://github.com/uxjulia/CrossInk) — UX focused with minimal reading stats and broader customizations for the reading experience.

- [papyrix-reader](https://github.com/bigbag/papyrix-reader) — Adds FB2 and MD format support. Actively maintained with Arabic script support. Custom themes.

- [inx](https://github.com/obijuankenobiii/inx) — Completely reimagines the user interface with tabbed navigation.

- [Witch(hunt) Reader](https://github.com/jpirnay/witchhunt-reader) — More faithful CSS styling and background work for slightly snappier interaction. Weather information panel. Markdown support.

**Note:** Many of these features will make their way into CrossPoint over time. Each project chooses its own priorities and tradeoffs.

Want to build your own device? Be sure to check out the [Silkscreen](https://silkscreenreader.com) project or [OnePage Reader](https://github.com/MoveCall/onepage-reader).

---

CrossPoint Reader is **not affiliated with Xteink or any device manufacturer**.
