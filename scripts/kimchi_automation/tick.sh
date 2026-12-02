#!/bin/bash
# Installed only in the Kimchi Hermes profile; no interactive shell or LLM at each tick.
set -euo pipefail
umask 077
export KIMCHI_HOME="$HOME/.hermes/profiles/kimchi/maintainer"
export PATH="$KIMCHI_HOME/tools/venv/bin:$HOME/.local/bin:/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin:/usr/sbin:/sbin"
export PLATFORMIO_CORE_DIR="$KIMCHI_HOME/tools/pio" KIMCHI_SD_FONT_FIXTURES="$KIMCHI_HOME/fixtures"
export GIT_TERMINAL_PROMPT=0 GH_PROMPT_DISABLED=1 GH_HOST=github.com
app=$(cd "$KIMCHI_HOME/current" && pwd -P)
exec "$KIMCHI_HOME/tools/venv/bin/python" "$app/scripts/kimchi_automation/watch.py" "${1:-tick}"
