# Metalio E-Ink 4 Plus — Kimchi development port

[한국어](kimchi-metalio-plus.ko.md)

The Plus has an ESP32-S31, 16 MiB flash/PSRAM and a 1216×684 parallel display (684×1216 in portrait). It is **not** the ESP32-S3 Metalio E-Ink 4. The bootloaders and images are not interchangeable. This is a development target. There is no Plus RC, OTA release or supported installer.

## What was ported

| Source | Used in Kimchi |
|---|---|
| [CrossPoint #4277, `e3eacce0`](https://github.com/crosspoint-reader/crosspoint-reader/tree/e3eacce0f7f233b98527571186377d110f65e010), [FreeInk `1e05908c`](https://github.com/Free-Ink/freeink-sdk/tree/1e05908c6ca37d4d2e00d7c656dcd8dccdcdf56d), EPDiy `8570fdd2` | S31 build target, **4-bit SDMMC with a 40 MHz host maximum**, EPDiy panel and deferred refresh, FT6336U touch, power and shortcut keys, light, haptics, BLE, USB mass storage and high-resolution UI. Other targets keep their existing build platform and release channels. |
| [CrossMux Plus nightly `27d54817`](https://github.com/0x1abin/crossmux/blob/27d54817cd7c0ba4f6b87d034477727e82235f40/docs/engineering/metalio-eink4-plus.md) and [SDK `c77ef90d`](https://github.com/0x1abin/freeink-sdk/tree/c77ef90da4ffaa5e5ce35a238e572cc023260d5e) | Warm and cool LED duty limited to **102/1023 per channel** with low-level control. An unreadable expander cannot arm the sleep IRQ. The C dialect flag applies to C, not C++. |
| Kimchi | Korean/English UI, built-in Pretendard-derived UI (2,350 Hangul syllables) and 14pt KoPub Batang (11,172), Korean justification, progress, bookmarks, clippings and Kimchi OTA identity. No settings migration. RickyOS appearance, PDF, stores and apps are separate projects. |

`scripts/patch_metalio_plus.py` adapts private copies of BoardConfig, SDCardManager and FrontlightManager under this target's `.pio/libdeps`. It upgrades both byte-exact private copies from the old 1-bit/20 MHz build automatically. Unknown SDK hashes, symlinks or other modified copies stop the build. `scripts/patch_freeink_display.py` compiles a driver in the build directory: the Plus enables the upstream EPDiy worker (4 KiB stack) for B/W reader overlays and the non-inverted gray keyboard, not ordinary EPUB page turns. A queued pass holds the S31 at its normal 320 MHz; if the clock cannot be restored, the worker skips the scan and requests a clean next frame. If the panel draw fails after submission, the worker retries the same snapshot once with a full-panel refresh; a second failure requests a clean next frame. A new submission, resync or panel sleep waits for the previous pass's completion token before reusing its frame. After 10 s it logs once and keeps waiting; if the worker never finishes, screen updates and panel sleep can stall. No worker means blocking refresh. A rejected keyboard gray frame falls back to blocking B/W. Other targets keep the UC panel VCOM calibration from Kimchi's previous SDK pin (`6313ce65`). Neither script writes the SDK checkout. Kimchi does not mix two SDK grayscale buffer formats.

Only the Plus scales the UI. Its shared Kimchi UI font ID uses a 15pt face scaled from the 10pt original, including after an SD UI font is unloaded. The metrics use 55,616 B of PSRAM and the on-demand raster store 523,436 B; if either reservation fails, the original face is used without consuming internal RAM. The body font stays at 14pt. XTC and screenshot capture use physical pixels. Ordinary Metalio and EEGO keep their previous UI/text/cover scale of 1.0. Existing two-bit EPUB covers are not replaced to add optional sleep artwork.

## Build only

Use PlatformIO Core 6.2 or later for the S31, separate from the old targets' toolchain and build directories:

```sh
git submodule update --init --recursive
PLATFORMIO_CORE_DIR="$HOME/.cache/kimchi-pio-s31" PLATFORMIO_BUILD_DIR="$PWD/.pio/build-s31" pio run -e metalio_eink4_plus
python3 test/test_metalio_plus_policy.py
```

Check both 0x640000-byte app slots, ESP chip ID 32 and the single board tag `metalio_eink4_plus`. The **development CI** asset name is `firmware-metalio_eink4_plus.bin`; test fixtures are not published OTA assets.

## On-device verification

On 2026-12-09, one Metalio E-Ink 4 Plus (ESP32-S31 rev 0.0, 16 MiB flash) booted Kimchi after installation from RickyOS Plus 1.3.1. Flash verification matched the bootloader, existing partition table, OTA selection data and app. The partition table was checked, not rewritten. After restart the serial log identified `metalio_eink4_plus`, reported the SD card mounted and display and fonts initialized, and recorded the first full panel refresh with `result=0x0`. The owner confirmed basic operation.

- Tested app: `2.1.0-kimchi.0-dev-feat/plus-bringup-a08129e3` (6,333,360 bytes).
- App SHA-256: `012da04dde15e333d6b0e43a5b52a32c95c59cc396f37c948f8fcc7c2647d05c`. The version string names the base commit; the digest identifies the tested binary, not a future rebuild.

## Remaining hardware checks

This boot did not verify USB file integrity, sleep/wake, the negotiated SD clock or sustained transfer speed.

- Identify the board and panel revision. Keep the **device's own full flash backup** and a separate SD backup including hidden directories. The RickyOS distribution's `full.bin` is not a device backup. Even with a matching partition table, do not mix different firmware bootloaders.
- Use a duplicate SD card. Check Korean filenames, body text, touch and menus in all four orientations. Save a bookmark and a clipping; verify their text and location after repagination and restart. Load and unload an SD UI font. Confirm all four corner marks in 684×1216 portrait and 1216×684 landscape screenshots.
- The configured 40 MHz is a ceiling, not measured throughput. CrossMux reported 4-bit write failures on this model. Use a duplicate card: repeatedly copy a known file over **File Transfer → USB Drive**, eject, restart, reopen and compare SHA-256. Check ordinary page turns separately. With night mode off, type rapidly on the gray keyboard and request sleep during a refresh. Check a B/W EPUB options popup separately; operating it resets the three-second idle timer. For the clock test, on an instrumented unit with Wi-Fi off, issue the normal idle-power request during a confirmed in-flight scan. Record the request, scan completion and CPU frequency: it must not fall to 80 MHz before completion. If the overlap was not observed, the clock check is untested. Stop on a checksum mismatch, stale pixels or a stalled display. A failed SD sync must show an error and leave the device awake, not retry continuously.
- Check minimum and maximum warm/cool light, BLE/Wi-Fi transitions and power-key restart. Measure heap under repeated book and radio transitions, ghosting, actual light level and sleep current. Stop on card errors, missed touches, corrupted frames or failure to wake. Do not promote this target based on a successful compile alone.
