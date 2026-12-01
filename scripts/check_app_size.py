"""PlatformIO's ELF size check excludes padding in the installable image."""
from pathlib import Path

Import("env")


def check_app_size(target, source, env):
    size = Path(str(target[0])).stat().st_size
    limit = int(env.BoardConfig().get("upload.maximum_size"))
    if size > limit:
        raise RuntimeError(f"Firmware image is {size} bytes; app slot holds {limit}")


env.AddPostAction("$BUILD_DIR/${PROGNAME}.bin", check_app_size)
