#!/usr/bin/env bash
# Install the teacher twin's voice + face-motion service (Linux or WSL2, NVIDIA GPU with 12 GB or more), about 9 GB.
# Run as your normal user (not root), after tools/voice/setup_voice_system.sh:
#   Windows:  wsl -d Ubuntu-24.04 -- bash "<twin folder in WSL>/tools/voice/setup_voice.sh"
#   Linux:    bash tools/voice/setup_voice.sh
# Everything goes into TWIN_HOME (default ~/teachreach-twin). Running it again skips the finished parts.
set -euo pipefail
TWIN="$(cd "$(dirname "$(readlink -f "$0")")/../.." && pwd)"
TWIN_HOME="${TWIN_HOME:-$HOME/teachreach-twin}"
VENV="$TWIN_HOME/.venv"
PY="$VENV/bin/python"
TORCH_INDEX=https://download.pytorch.org/whl/cu128
TTS_REPO=Qwen/Qwen3-TTS-12Hz-0.6B-Base
TTS_REV=5d83992436eae1d760afd27aff78a71d676296fc        # Hugging Face revision (pinned)
A2E_REPO=3DAIGC/LAM_audio2exp
A2E_REV=0fe5f4dbb283ec7d9c01688681e6e4b6ac314858        # Hugging Face revision (pinned)
A2E_CODE_REV=02a703c                                      # github.com/aigc3d/LAM_Audio2Expression commit (pinned)
mkdir -p "$TWIN_HOME"
export PATH="$HOME/.local/bin:$PATH"

echo "== 1/5 uv (Python installer)"
command -v uv >/dev/null || curl -LsSf https://astral.sh/uv/install.sh | sh

echo "== 2/5 Python 3.12 environment in $VENV (5-15 minutes)"
[ -x "$PY" ] || uv venv -q --python 3.12 "$VENV"
uv pip install -q --python "$PY" torch==2.11.0 torchaudio==2.11.0 --index-url "$TORCH_INDEX"
uv pip install -q --python "$PY" -r "$TWIN/tools/voice/requirements-voice.txt"
# keep the CUDA build of torch if a package above pulled another one
uv pip install -q --python "$PY" torch==2.11.0 torchaudio==2.11.0 --index-url "$TORCH_INDEX"

echo "== 3/5 voice model $TTS_REPO (2.4 GB)"
"$VENV/bin/hf" download "$TTS_REPO" --revision "$TTS_REV" --local-dir "$TWIN_HOME/models/Qwen3-TTS-12Hz-0.6B-Base"

echo "== 4/5 face-motion model LAM Audio2Expression (code + 400 MB)"
A2E_CODE="$TWIN_HOME/LAM_Audio2Expression"
[ -d "$A2E_CODE/.git" ] || git clone -q https://github.com/aigc3d/LAM_Audio2Expression.git "$A2E_CODE"
git -C "$A2E_CODE" checkout -q "$A2E_CODE_REV"
WEIGHT="$TWIN_HOME/a2e/pretrained_models/lam_audio2exp_streaming.tar"
if [ ! -f "$WEIGHT" ]; then
  "$VENV/bin/hf" download "$A2E_REPO" LAM_audio2exp_streaming.tar --revision "$A2E_REV" --local-dir "$TWIN_HOME/a2e"
  tar -xzf "$TWIN_HOME/a2e/LAM_audio2exp_streaming.tar" -C "$TWIN_HOME/a2e"
  rm -f "$TWIN_HOME/a2e/LAM_audio2exp_streaming.tar"
fi
ls -l "$WEIGHT"

echo "== 5/5 check"
"$PY" -c "import torch, faster_qwen3_tts, transformers, librosa, addict, omegaconf; \
print('torch', torch.__version__, '| transformers', transformers.__version__, '| GPU:', \
torch.cuda.get_device_name(0) if torch.cuda.is_available() else 'NOT AVAILABLE')"
echo
echo "Voice service installed in $TWIN_HOME."
echo "Next: add your voice prompt (see voices/README.md), then start it with: bash tools/voice/run_voice.sh"
