#!/usr/bin/env bash
# Phase 2 step 4: Qwen3-TTS env in WSL (separate from LAM: qwen-tts pins transformers 4.57.3, LAM needs 4.41.2).
# Usage from Windows: wsl -d Ubuntu-24.04 -- bash $DEMO/tools/tts/wsl_setup_tts.sh
set -euo pipefail
DEMO="$(cd "$(dirname "$(readlink -f "$0")")/../.." && pwd)"  # the Demo folder, wherever it is
source /etc/profile.d/cuda.sh
export PATH=$HOME/.local/bin:$PATH
T=$HOME/tts
VENV=$T/.venv
PY=$VENV/bin/python
mkdir -p "$T/models"
uv python install 3.12
[ -x "$PY" ] || uv venv --python 3.12 "$VENV"
uv pip install --python "$PY" torch==2.11.0 torchaudio==2.11.0 --index-url https://download.pytorch.org/whl/cu128
uv pip install --python "$PY" "qwen-tts==0.1.1" soundfile
# keep the CUDA torch build if qwen-tts pulled a different one
uv pip install --python "$PY" torch==2.11.0 torchaudio==2.11.0 --index-url https://download.pytorch.org/whl/cu128
"$PY" - <<'EOF'
import os
from huggingface_hub import snapshot_download
p = snapshot_download("Qwen/Qwen3-TTS-12Hz-0.6B-Base", local_dir=os.path.expanduser("~/tts/models/Qwen3-TTS-12Hz-0.6B-Base"))
print("model at", p)
EOF
"$PY" -c "import torch, transformers, qwen_tts; print('torch', torch.__version__, torch.cuda.is_available(), 'transformers', transformers.__version__)"
"$PY" -m pip freeze 2>/dev/null > $DEMO/tools/tts/requirements-tts-frozen.txt || "$HOME/.local/bin/uv" pip freeze --python "$PY" > $DEMO/tools/tts/requirements-tts-frozen.txt
du -sh "$T/models"/*
