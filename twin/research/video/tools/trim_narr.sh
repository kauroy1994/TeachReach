#!/bin/bash
# trim_narr.sh <dir> : <id>.wav -> <id>_t.wav with leading/trailing silence removed; prints duration + longest inner gap
cd "$1"
for f in $(ls *.wav | grep -v _t.wav); do
  id=${f%.wav}
  ffmpeg -y -v error -i $f -af "silenceremove=start_periods=1:start_threshold=-42dB:start_silence=0.05,areverse,silenceremove=start_periods=1:start_threshold=-42dB:start_silence=0.12,areverse" -ar 48000 ${id}_t.wav
  d=$(ffprobe -v error -show_entries format=duration -of csv=p=0 ${id}_t.wav)
  g=$(ffmpeg -v info -i ${id}_t.wav -af silencedetect=n=-38dB:d=0.3 -f null - 2>&1 | grep -o 'silence_duration: [0-9.]*' | awk '{print $2}' | sort -n | tail -1)
  echo "$id $d gap=${g:-0}"
done
