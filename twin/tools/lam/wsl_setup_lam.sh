#!/usr/bin/env bash
# Stage 2 (run as your normal user inside WSL/Linux, after wsl_setup_system.sh): Python 3.10 venv, torch cu128, LAM + CUDA extensions,
# LAM weights downloaded at pinned revisions (non-commercial licences; see docs/ADD_A_TEACHER.md).
# Usage from Windows:  wsl -d Ubuntu-24.04 -- bash <twin>/tools/lam/wsl_setup_lam.sh [stage]
# stages: python | lam | ext | weights | faceboxes | export | all (default)
set -euo pipefail
source /etc/profile.d/cuda.sh
WIN="$(cd "$(dirname "$(readlink -f "$0")")/../.." && pwd)"  # the twin folder
HOME_LAM=$HOME/lam
VENV=$HOME_LAM/.venv
PY=$VENV/bin/python
LAM_COMMIT=3166feb82e47b1f4c9ad59d5c4f0f5b58d9b1194   # branch feat/windows (Windows fixes are platform-neutral)
TORCH_SPEC="torch==2.11.0 torchvision==0.26.0 torchaudio==2.11.0"
# CUDA architecture of this GPU (e.g. 8.6 RTX 30xx, 8.9 RTX 40xx, 12.0 RTX 50xx); MAX_JOBS 4 avoids running out of RAM in WSL
export TORCH_CUDA_ARCH_LIST="${TORCH_CUDA_ARCH_LIST:-$(nvidia-smi --query-gpu=compute_cap --format=csv,noheader | head -1)}"
export FORCE_CUDA=1 MAX_JOBS="${MAX_JOBS:-4}"
STAGE=${1:-all}
mkdir -p "$HOME_LAM"

stage_python() {
  if ! command -v uv >/dev/null && [ ! -x "$HOME/.local/bin/uv" ]; then
    curl -LsSf https://astral.sh/uv/install.sh | sh
  fi
  export PATH=$HOME/.local/bin:$PATH
  uv python install 3.10
  [ -x "$PY" ] || uv venv --python 3.10 "$VENV"
  uv pip install --python "$PY" pip "setuptools<81" wheel
  uv pip install --python "$PY" $TORCH_SPEC --index-url https://download.pytorch.org/whl/cu128
  "$PY" -c "import torch;print(torch.__version__, torch.cuda.is_available(), torch.cuda.get_device_name(0), torch.cuda.get_arch_list());x=torch.randn(4096,4096,device='cuda');print('matmul ok', float((x@x).sum()))"
}

stage_lam() {
  export PATH=$HOME/.local/bin:$PATH
  [ -d "$HOME_LAM/LAM/.git" ] || git clone https://github.com/aigc3d/LAM.git "$HOME_LAM/LAM"
  git -C "$HOME_LAM/LAM" fetch -q origin feat/windows
  git -C "$HOME_LAM/LAM" checkout -q "$LAM_COMMIT"
  sed 's/\r$//' "$WIN/tools/lam/requirements-lam-win.txt" > /tmp/req-lam.txt
  uv pip install --python "$PY" -r /tmp/req-lam.txt
  # keep the CUDA torch build (some deps may try to swap it)
  uv pip install --python "$PY" $TORCH_SPEC --index-url https://download.pytorch.org/whl/cu128
  patch_lam
}

patch_lam() {
  # LAM-20K's checkpoint already contains the DINOv2 ViT-L encoder; don't download Meta's pretrain .pth on every model
  # build. Set LAM_DINOV2_PRETRAINED=1 to restore the original behaviour (e.g. for training from scratch).
  local f=$HOME_LAM/LAM/lam/models/encoders/dinov2_fusion_wrapper.py
  grep -q LAM_DINOV2_PRETRAINED "$f" || sed -i \
    's/^        self.model = self._build_dinov2(model_name, modulation_dim=modulation_dim)$/        self.model = self._build_dinov2(model_name, modulation_dim=modulation_dim, pretrained=__import__("os").environ.get("LAM_DINOV2_PRETRAINED", "0") == "1")/' "$f"
  grep -n LAM_DINOV2_PRETRAINED "$f"
}

clone_at() {  # dir url commit [branch]
  local d=$HOME_LAM/ext/$1
  if [ ! -d "$d/.git" ]; then
    if [ -n "${4:-}" ]; then git clone -q -b "$4" "$2" "$d"; else git clone -q "$2" "$d"; fi
  fi
  git -C "$d" checkout -q "$3"
  git -C "$d" submodule update -q --init --recursive
}

stage_ext() {
  mkdir -p "$HOME_LAM/ext"
  clone_at chumpy https://github.com/mattloper/chumpy.git 580566e
  clone_at simple-knn https://github.com/camenduru/simple-knn.git 60f461f
  clone_at diff-gaussian-rasterization https://github.com/ashawkey/diff-gaussian-rasterization.git 8829d14
  clone_at nvdiffrast https://github.com/ShenhanQian/nvdiffrast.git 2271858 backface-culling
  clone_at pytorch3d https://github.com/facebookresearch/pytorch3d.git 590f163
  # torch>=2.6: cpp_extension.load() returns the module but no longer makes it importable by name; nvdiffrast 2024 imports by name
  sed -i 's/^    torch.utils.cpp_extension.load(name=plugin_name,/    _mod = torch.utils.cpp_extension.load(name=plugin_name,/; s/^    _cached_plugin\[gl\] = importlib.import_module(plugin_name)/    _cached_plugin[gl] = _mod/' "$HOME_LAM/ext/nvdiffrast/nvdiffrast/torch/ops.py"
  for e in chumpy simple-knn diff-gaussian-rasterization nvdiffrast pytorch3d; do
    echo "===== building $e"
    if "$PY" -m pip install --no-build-isolation --no-deps -v "$HOME_LAM/ext/$e" > "$HOME_LAM/ext/build_$e.log" 2>&1; then
      echo "OK $e"
    else
      echo "FAILED $e (see ~/lam/ext/build_$e.log)"; tail -20 "$HOME_LAM/ext/build_$e.log"
    fi
  done
}

stage_weights() {
  # LAM-20K weights (CC BY-NC 4.0) and LAM assets incl. FLAME 2023 (non-commercial): downloaded at pinned revisions,
  # as in LAM's README. Then every pickle is scanned statically (env.sh enables full unpickling for these files).
  local hf=$VENV/bin/hf
  [ -x "$hf" ] || uv pip install --python "$PY" "huggingface_hub[cli]"
  cd "$HOME_LAM/LAM"
  if [ ! -f model_zoo/lam_models/releases/lam/lam-20k/step_045500/model.safetensors ]; then
    "$hf" download 3DAIGC/LAM-20K --revision f489b1a8cc06ad48e9833c0324f3f4708c38dbd5       --local-dir model_zoo/lam_models/releases/lam/lam-20k/step_045500/
  fi
  if [ ! -d assets ] || [ -z "$(ls -A assets 2>/dev/null)" ]; then
    "$hf" download 3DAIGC/LAM-assets LAM_assets.tar thirdparty_models.tar       --revision 284d3198e8a89cefba386ef83cb5f19034ff3910 --local-dir ./tmp
    tar -xf ./tmp/LAM_assets.tar && tar -xf ./tmp/thirdparty_models.tar && rm -r ./tmp
  fi
  "$PY" "$WIN/tools/lam/scan_pickles.py" model_zoo assets || { echo "pickle scan reported problems: stop"; exit 1; }
  du -sh "$HOME_LAM/LAM/model_zoo" "$HOME_LAM/LAM/assets"
}

stage_export() {
  # tools for tools/lam/export_web_avatar.py: Blender 4.2 LTS (GPL, a tool only) and LAM's sample_oac template
  mkdir -p "$HOME/software" "$HOME/dl/sample_oac"
  if [ ! -x "$HOME/software/blender/blender" ]; then
    wget -q https://download.blender.org/release/Blender4.2/blender-4.2.16-linux-x64.tar.xz -O /tmp/blender.tar.xz
    tar -xf /tmp/blender.tar.xz -C "$HOME/software" && rm /tmp/blender.tar.xz
    ln -sfn "$HOME/software/blender-4.2.16-linux-x64" "$HOME/software/blender"
  fi
  if [ ! -f "$HOME/dl/sample_oac/sample_oac/template_file.fbx" ]; then
    wget -q https://virutalbuy-public.oss-cn-hangzhou.aliyuncs.com/share/aigc3d/data/LAM/sample_oac.tar -O /tmp/sample_oac.tar
    tar -xf /tmp/sample_oac.tar -C "$HOME/dl/sample_oac" && rm /tmp/sample_oac.tar
  fi
  "$HOME/software/blender/blender" --version | head -1
  ls "$HOME/dl/sample_oac/sample_oac/template_file.fbx"
}

stage_faceboxes() {
  cd "$HOME_LAM/LAM/external/landmark_detection/FaceBoxesV2/utils"
  "$PY" build.py build_ext --inplace > /tmp/faceboxes_build.log 2>&1 && echo "OK faceboxes" || { echo "FAILED faceboxes"; tail -20 /tmp/faceboxes_build.log; }
}

write_env() {
  cat > "$HOME_LAM/env.sh" <<EOF
# source ~/lam/env.sh before running LAM
source /etc/profile.d/cuda.sh
source $VENV/bin/activate
# torch>=2.6 defaults to weights_only=True; LAM's legacy checkpoints (scanned clean with tools/lam/scan_pickles.py) need full loading
export TORCH_FORCE_NO_WEIGHTS_ONLY_LOAD=1
cd $HOME_LAM/LAM
EOF
}

case $STAGE in
  python) stage_python ;;
  lam) stage_lam ;;
  ext) stage_ext ;;
  weights) stage_weights ;;
  faceboxes) stage_faceboxes ;;
  export) stage_export ;;
  all) stage_python; stage_lam; stage_ext; stage_weights; stage_faceboxes; stage_export ;;
esac
write_env
echo "stage $STAGE done"
