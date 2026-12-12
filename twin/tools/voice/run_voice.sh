#!/usr/bin/env bash
# Start the teacher voice + face-motion service on ws://127.0.0.1:8100/speak (Linux or WSL2, NVIDIA GPU).
# On Windows, run.bat starts it for you. Install it first with tools/voice/setup_voice.sh.
set -e
export TWIN_HOME="${TWIN_HOME:-$HOME/teachreach-twin}"
PY="$TWIN_HOME/.venv/bin/python"
if [ ! -x "$PY" ]; then
  echo "Voice service not installed ($PY missing). Run: bash tools/voice/setup_voice.sh"
  exit 1
fi
cd "$(dirname "$(readlink -f "$0")")"
exec "$PY" -m uvicorn voice_service:app --host 127.0.0.1 --port 8100 --log-level warning
