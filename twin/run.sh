#!/usr/bin/env bash
# Starts the teacher twin on Linux: the voice service (if installed), the twin server on http://127.0.0.1:8000 and
# the TeachReach site on http://localhost:8080. Ctrl+C stops everything. Ollama must be running unless config.yaml
# uses an API brain.
set -euo pipefail
cd "$(dirname "$(readlink -f "$0")")"
[ -x .venv/bin/python ] || { echo "Run ./setup.sh first."; exit 1; }
pids=()
trap 'kill "${pids[@]}" 2>/dev/null' EXIT
if [ -x "${TWIN_HOME:-$HOME/teachreach-twin}/.venv/bin/python" ]; then
  bash tools/voice/run_voice.sh & pids+=($!)
  echo "voice service starting (15-30 s; until then the pages use the browser voice)"
else
  echo "voice service not installed: pages use the browser voice (docs/SETUP_LINUX.md, step 4)"
fi
.venv/bin/python -m http.server 8080 --bind 127.0.0.1 --directory .. >/dev/null 2>&1 & pids+=($!)
echo "TeachReach:        http://localhost:8080/courses/ml-foundations/module-01/office.html"
echo "Stand-alone twin:  http://127.0.0.1:8000"
.venv/bin/python -m uvicorn server.app:app --host 127.0.0.1 --port 8000
