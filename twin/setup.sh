#!/usr/bin/env bash
# Installs the teacher twin server on Linux (Python environment in twin/.venv) and builds the TeachReach passages.
# The GPU voice service is installed separately: tools/voice/setup_voice_system.sh + tools/voice/setup_voice.sh.
set -euo pipefail
cd "$(dirname "$(readlink -f "$0")")"
PY3="${PYTHON:-python3}"
"$PY3" -c 'import sys; assert sys.version_info >= (3, 10), "Python 3.10+ needed"'
[ -x .venv/bin/python ] || "$PY3" -m venv .venv
.venv/bin/python -m pip install -q --upgrade pip
.venv/bin/python -m pip install -q -r requirements.txt
echo "Building the TeachReach passages (tutor-worker/generated/sources.json)..."
(cd .. && twin/.venv/bin/python scripts/build_tutor_index.py)
echo
echo "Setup finished. Next: the voice service and the brain (docs/SETUP_LINUX.md), then ./run.sh"
echo "Check what is ready at any time with:  .venv/bin/python tools/check_setup.py"
