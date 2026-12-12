#!/bin/bash
# audit_audio.sh <naacl dir>: segment stream durations + loudness of the last 80 ms of each narration file (raw and trimmed)
cd "$1/seg"
for f in 0*.mp4; do echo "$f $(ffprobe -v error -show_entries stream=codec_type,duration -of csv=p=0 $f | tr '\n' ' ')"; done
cd "$1/sent"
for f in n*_t.wav; do
  id=${f%_t.wav}
  d=$(ffprobe -v error -show_entries format=duration -of csv=p=0 $id.wav)
  dt=$(ffprobe -v error -show_entries format=duration -of csv=p=0 $f)
  endraw=$(ffmpeg -v info -sseof -0.08 -i $id.wav -af volumedetect -f null - 2>&1 | grep -o 'mean_volume: [-0-9.]*' | awk '{print $2}')
  endt=$(ffmpeg -v info -sseof -0.08 -i $f -af volumedetect -f null - 2>&1 | grep -o 'mean_volume: [-0-9.]*' | awk '{print $2}')
  echo "$id raw=$d end_raw=${endraw}dB trimmed=$dt end_trim=${endt}dB"
done
