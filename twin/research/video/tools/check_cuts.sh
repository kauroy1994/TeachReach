#!/bin/bash
# check_cuts.sh <video> t1 t2 ... : loudness of the 100 ms before each cut (speech running into a cut shows > -45 dB)
v="$1"; shift
for t in "$@"; do
  s=$(echo "$t - 0.1" | bc)
  m=$(ffmpeg -v info -ss $s -t 0.1 -i "$v" -af volumedetect -f null - 2>&1 | grep -o 'mean_volume: [-0-9.]*' | awk '{print $2}')
  echo "cut at $t: $m dB"
done
