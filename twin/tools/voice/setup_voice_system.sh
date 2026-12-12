#!/usr/bin/env bash
# System packages for the voice service. Run once as root inside Ubuntu (WSL2 or native Linux):
#   Windows:  wsl -d Ubuntu-24.04 -u root -- bash "<twin folder in WSL>/tools/voice/setup_voice_system.sh"
#   Linux:    sudo bash tools/voice/setup_voice_system.sh
# The NVIDIA driver is NOT installed here. On WSL the Windows driver is shared into Linux (never install a Linux
# driver inside WSL); on native Linux install the distribution's NVIDIA driver (570 or newer) yourself.
set -euo pipefail
export DEBIAN_FRONTEND=noninteractive
apt-get update -q
apt-get install -y -q git curl ca-certificates ffmpeg build-essential python3-venv
if command -v nvidia-smi >/dev/null; then
  nvidia-smi --query-gpu=name,memory.total,driver_version --format=csv
else
  echo "WARNING: nvidia-smi not found. The voice service needs an NVIDIA GPU and driver (see the setup guide)."
fi
echo "System packages installed."
