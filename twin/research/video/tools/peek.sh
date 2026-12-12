#!/bin/bash
# peek.sh <video> <out_prefix> t1 t2 ... : stills at the given seconds (960 px wide)
v="$1"; o="$2"; shift 2
for t in "$@"; do ffmpeg -y -v error -ss "$t" -i "$v" -frames:v 1 -vf scale=960:-1 "${o}_${t}.jpg"; done
