"""Apply CrossMux's Plus board limits to this environment's *copies* of FreeInk 1e05908."""
from hashlib import sha256
from pathlib import Path

# Keep the newer upstream touch, display and storage drivers; only the board policy differs.
PATCHES = {
    'BoardConfig/include/BoardConfig.h': ('8891351d608908222dfb7bf44c1cfcebe08e1916b77124acf19038fb0ed2327e', (
        ('{6, 20000, 10, true, 7}', '{6, 20000, 10, true, 7, false, 0, 10}'),
    )),
    'BoardConfig/include/MetalioEInk4PlusBoard.h': ('b559b3a1f88bfffa3bfdc64fa4916decd1b14d461b434cc0889f1540ebb9912d', (
        ('  readInputs(inputs);', '  if (!readInputs(inputs)) return false;'),
    )),
    # Keep the SDK driver verbatim, including when restoring an old environment's private copy.
    'SDCardManager/src/SdmmcBlockDevice.cpp': ('a9ef2558b94d0ff5690b0ab00b2e5ef8eb95a6723952d7d52d2bcafae17bcb20', ()),
    'FrontlightManager/src/FrontlightManager.cpp': ('7cb6a66f41627fdf7d9f7e1104a8391f6aa3acbbe2e7ff3734847329aff11b38', (
        ('const uint32_t full = maxDuty(fl.pwmResolutionBits);',
         'const uint32_t pwmFull = maxDuty(fl.pwmResolutionBits);\n  const uint32_t full = (pwmFull + 5u) / 10u;'),
        (', full, fl.activeHigh)', ', pwmFull, fl.activeHigh)'),
    )),
}

# Only these byte-exact products from the former 1-bit/20 MHz policy may be upgraded in place.
PREVIOUS_1BIT = {
    'BoardConfig/include/BoardConfig.h': 'f8d1063e910f45484d96b6359877b621bca8f54eca2a16ccef0db5250bcbcc3e',
    'SDCardManager/src/SdmmcBlockDevice.cpp': '08921c39a90a864ac939f1d6e763d3197b979ee2f6d93c85ca26fa3faa97ee2e',
}


def apply(project, deps):
    if deps.resolve() != project.resolve() / '.pio/libdeps' / deps.name:
        raise ValueError('Plus SDK copies must be inside the project .pio/libdeps directory')
    pending = []
    for relative, (digest, changes) in PATCHES.items():
        canonical = (project / 'freeink-sdk/libs/hardware' / relative).read_bytes()
        if sha256(canonical).hexdigest() != digest:
            raise ValueError('Review Plus SDK change before building: ' + relative)
        dest = deps / relative
        if dest.resolve() != deps.resolve() / relative or not dest.is_file():
            raise ValueError('Expected a private SDK file, not a symlink: ' + relative)
        adapted = canonical
        for old, new in changes:
            if old.encode() not in adapted:
                raise ValueError('Missing Plus patch context: ' + relative)
            adapted = adapted.replace(old.encode(), new.encode())
        current = dest.read_bytes()
        if current == adapted:
            continue
        if current != canonical and sha256(current).hexdigest() != PREVIOUS_1BIT.get(relative):
            raise ValueError('Unexpected local SDK copy; refusing to overwrite: ' + relative)
        pending.append((dest, adapted))
    for dest, data in pending:
        # Replace the private file rather than writing through any shared inode.
        temp = dest.with_suffix(dest.suffix + '.kimchi-tmp')
        with temp.open('xb') as handle:
            handle.write(data)
        temp.replace(dest)


if 'Import' in globals():
    Import('env')  # noqa: F821 -- supplied by SCons
    if env.BoardConfig().get('build.mcu') != 'esp32s31':
        raise RuntimeError('Plus hardware policy requires ESP32-S31')
    if env.get('ARDUINO_LIB_COMPILE_FLAG') != 'Build':
        apply(Path(env['PROJECT_DIR']), Path(env.subst('$PROJECT_LIBDEPS_DIR')) / env['PIOENV'])
