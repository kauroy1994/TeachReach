#!/usr/bin/env bash
# Live view of installs/builds running inside WSL. Ctrl+C to close (does not stop them).
# Usage from Windows: wsl -d Ubuntu-24.04 -- bash <twin>/tools/lam/wsl_watch.sh
while true; do
  clear
  date
  echo "--- running install/build processes"
  ps -eo etime,args --sort=start_time | grep -E 'apt-get|dpkg|uv |pip|nvcc|cicc|ninja|cc1plus' | grep -v grep | cut -c1-150 | tail -12
  echo "--- cuda packages installed: $(dpkg -l 'cuda-*' 2>/dev/null | grep -c '^ii')"
  [ -x /usr/local/cuda-12.8/bin/nvcc ] && echo "nvcc: present" || echo "nvcc: not yet"
  df -h / | tail -1
  sleep 3
done
