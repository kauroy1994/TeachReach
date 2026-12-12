#!/bin/bash
# clip.sh <rec_dir> : frames.txt (+ audio.wav) -> <rec_dir>/clip.mp4 at 30 fps CFR (run inside WSL)
set -e
d="$1"; cd "$d"
ffmpeg -y -v error -f concat -safe 0 -i frames.txt -i audio.wav -map 0:v -map 1:a \
  -vf "fps=30,scale=1920:1080:flags=lanczos,format=yuv420p" -c:v libx264 -preset medium -crf 18 \
  -c:a aac -b:a 160k -ar 48000 -shortest clip.mp4
ffprobe -v error -show_entries format=duration -of csv=p=0 clip.mp4
