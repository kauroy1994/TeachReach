#!/usr/bin/env bash
# Stage 1 for building 3D heads (run as root in Ubuntu 24.04, WSL2 or native): build tools, CUDA 12.8 toolkit, libs for LAM.
# Only needed to build NEW heads (docs/ADD_A_TEACHER.md); the voice service does not need it.
# Usage from Windows:  wsl -d Ubuntu-24.04 -u root -- bash <twin>/tools/lam/wsl_setup_system.sh
set -euo pipefail
export DEBIAN_FRONTEND=noninteractive
apt-get update -q
apt-get install -y -q build-essential git git-lfs wget curl ca-certificates ninja-build pkg-config \
  ffmpeg libgl1 libegl1 libglib2.0-0 libsm6 libxext6 libxrender1 libgles2 libglvnd-dev
# NVIDIA CUDA repo: toolkit only. In WSL never a Linux driver (WSL uses the Windows driver), hence the wsl-ubuntu repo.
if grep -qi microsoft /proc/version; then REPO=wsl-ubuntu; else REPO=ubuntu2404; fi
if ! dpkg -s cuda-keyring >/dev/null 2>&1; then
  wget -q https://developer.download.nvidia.com/compute/cuda/repos/$REPO/x86_64/cuda-keyring_1.1-1_all.deb -O /tmp/cuda-keyring.deb
  dpkg -i /tmp/cuda-keyring.deb
  apt-get update -q
fi
apt-get install -y -q cuda-toolkit-12-8
cat > /etc/profile.d/cuda.sh <<'EOF'
export CUDA_HOME=/usr/local/cuda-12.8
export PATH=$CUDA_HOME/bin:$PATH
export LD_LIBRARY_PATH=/usr/lib/wsl/lib:$CUDA_HOME/lib64:${LD_LIBRARY_PATH:-}
EOF
/usr/local/cuda-12.8/bin/nvcc --version | tail -2
gcc --version | head -1
