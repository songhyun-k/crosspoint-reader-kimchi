"""Preserve the UC calibration and fence deferred Plus passes on the pinned FreeInk SDK."""
from hashlib import sha256
from pathlib import Path


VCOM = '8b48d4f6a4f2764e5247b3d572875b6d74ceb83e6061009c8127f9d5b7388147'
EPDIY = 'caf4de63663be12cbbc8126c37bcd947cc74bd26e7651bad031991f8dcdc01ad'


def adapt(source, plus):
    if sha256(source).hexdigest() != (EPDIY if plus else VCOM):
        raise ValueError('Review FreeInk display changes before updating the SDK')
    if plus:
        # The serialized display caller owns the pending bit. Only the worker gives the completion token.
        data = source.replace(b'namespace freeink {', b'#include <esp32-hal-cpu.h>\nextern "C" void kimchiPlusHoldPanelClock(bool hold);\n\nnamespace freeink {', 1)
        data = data.replace(b'volatile bool g_passInFlight', b'bool g_passInFlight')
        start = data.index(b'    drawFront(g_queuedDraw')
        end = data.index(b'    xSemaphoreGive(g_passDone);', start)
        data = data[:start] + b'''    if (getCpuFrequencyMhz() != 320) {
      LOG_ERR(TAG, "cannot drive deferred panel pass below 320 MHz");
      g_glassMatchesFront = false;
      g_resyncPending = true;
    } else if (!drawFront(g_queuedDraw, g_queuedGrayApprox, g_queuedWindowed ? &g_queuedWindow : nullptr)) {
      // The caller may already have moved on; retry the still-owned snapshot once.
      g_resyncPending = !drawFront(Draw::Gc16All);
    }
    kimchiPlusHoldPanelClock(false);
''' + data[end:]
        data = data.replace(b'  g_passInFlight = true;', b'  kimchiPlusHoldPanelClock(true);\n  g_passInFlight = true;')
        begin = data.index(b'// Block until an in-flight pass finishes.')
        end = data.index(b'// Hand a planned pass', begin)
        wait = b'''// Every submitted pass owns one completion token, even if it finishes before we wait.
void waitPass() {
  if (!g_passInFlight) return;
  bool late = false;
  while (xSemaphoreTake(g_passDone, pdMS_TO_TICKS(kPassTimeoutMs)) != pdTRUE) {
    if (!late) LOG_ERR(TAG, "deferred pass late; waiting for frame release");
    late = true;
  }
  g_passInFlight = false;
  if (late) {
    g_resyncPending = true;
    g_glassMatchesFront = false;
  }
}

'''
        # The facade may request resync before draining the previous pass.
        return (data[:begin] + wait + data[end:]).replace(
            b'(void)settlePasses;\n  g_resyncPending', b'(void)settlePasses;\n  waitPass();\n  g_resyncPending').replace(
            b'void EpdiyDriver::skipInitialResync() { g_resyncPending = false; }',
            b'void EpdiyDriver::skipInitialResync() { waitPass(); g_resyncPending = false; }')
    # Preserve FreeInk 6313ce65 verbatim (the previous Kimchi SDK pin).
    return source.replace(b'VCOM_MIN = 0x14;', b'VCOM_MIN = 0x05;').replace(b'    bus.waitBusy(', b'''    // waitBusy() returns at once if BUSY has not asserted yet; reading back
    // then gives 0x00 while the measurement is still running.
    const unsigned long start = millis();
    while (!bus.isBusy() && millis() - start < 50) delay(1);
    bus.waitBusy(''')


def patch_driver(env, node):
    driver = Path(node.srcnode().get_abspath()).resolve()
    if driver.parent != Path(env.subst('$PROJECT_DIR')).resolve() / 'freeink-sdk/libs/display/FreeInkDisplay/src/driver':
        raise ValueError('Unexpected FreeInk driver path: ' + str(driver))
    data = adapt(driver.read_bytes(), driver.stem == 'EpdiyDriver')
    # The generated translation unit no longer lives beside its private header.
    header = driver.with_suffix('.h')
    data = data.replace(f'"{header.name}"'.encode(), f'"{header.as_posix()}"'.encode(), 1)
    target = Path(env.subst('$BUILD_DIR')) / 'patched' / driver.name
    if not target.exists() or target.read_bytes() != data:
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data)
    return env.File(str(target))


if 'Import' in globals():
    Import('env')  # noqa: F821 -- supplied by SCons
    plus = env.BoardConfig().get('build.mcu') == 'esp32s31'
    env.AddBuildMiddleware(patch_driver, '*EpdiyDriver.cpp' if plus else '*UcVcom.cpp')
