#!/usr/bin/env bash
# Phase 2 step 4b: faster-qwen3-tts (CUDA-graph decode + real streaming) in its own venv.
# It needs transformers 5.x + qwen-tts-hf, which conflicts with ~/tts/.venv (qwen-tts 0.1.1 / transformers 4.57.3).
# Usage: wsl -d Ubuntu-24.04 -- bash $DEMO/tools/tts/wsl_setup_tts_fast.sh
set -euo pipefail
DEMO="$(cd "$(dirname "$(readlink -f "$0")")/../.." && pwd)"  # the Demo folder, wherever it is
source /etc/profile.d/cuda.sh
export PATH=$HOME/.local/bin:$PATH
cd ~/tts
PY=.venv-fast/bin/python
[ -x "$PY" ] || uv venv -q --python 3.12 .venv-fast
uv pip install -q --python "$PY" torch==2.11.0 torchaudio==2.11.0 --index-url https://download.pytorch.org/whl/cu128
uv pip install -q --python "$PY" faster-qwen3-tts==0.5.4 "transformers==5.15.*"  # 5.24 made Mimi.upsample a read-only property -> qwen-tts-hf crashes
# the live voice service (tools/voice/voice_service.py) and LAM Audio2Expression (face motion) also need these
uv pip install -q --python "$PY" fastapi==0.115.14 "uvicorn[standard]==0.55.0" websockets==17.4 pyyaml==6.0.4 \
  addict==2.4.0 omegaconf==2.4.0 termcolor==3.3.0 yapf==0.40.1 librosa==1.0.1 einops==0.8.2 scipy==1.18.1 soundfile==0.14.0
uv pip install -q --python "$PY" torch==2.11.0 torchaudio==2.11.0 --index-url https://download.pytorch.org/whl/cu128
"$PY" -c "import torch, transformers, fastapi, uvicorn, addict, omegaconf, librosa, faster_qwen3_tts as f; print(torch.__version__, torch.cuda.is_available(), transformers.__version__, f.__file__)"
uv pip freeze --python "$PY" > $DEMO/tools/tts/requirements-tts-fast-frozen.txt
