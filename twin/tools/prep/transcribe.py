"""Extract the audio of a video (or audio file) and transcribe it with word timestamps, to find a clean 20-30 s voice
clip and its exact words (voices/README.md).

Setup (separate environment):  python -m venv .venv-prep, then  pip install faster-whisper imageio-ffmpeg  in it
Usage:  <.venv-prep python> tools/prep/transcribe.py <video_or_audio> [whisper model, default medium.en]
Writes <input folder>/prepared/voice/<stem>_16k.wav and <stem>_transcript.json (segments + words).
"""
import json
import subprocess
import sys
from pathlib import Path

import imageio_ffmpeg
from faster_whisper import WhisperModel

ROOT = Path(__file__).resolve().parents[2]
if len(sys.argv) < 2:
    raise SystemExit("usage: transcribe.py <video_or_audio> [model]")
video = Path(sys.argv[1])
model_name = sys.argv[2] if len(sys.argv) > 2 else "medium.en"
out = video.resolve().parent / "prepared" / "voice"
out.mkdir(parents=True, exist_ok=True)
wav = out / f"{video.stem}_16k.wav"
ff = imageio_ffmpeg.get_ffmpeg_exe()
subprocess.run([ff, "-y", "-hide_banner", "-loglevel", "error", "-i", str(video), "-vn", "-ac", "1", "-ar", "16000",
                str(wav)], check=True)

model = WhisperModel(model_name, device="cpu", compute_type="int8")
segs, info = model.transcribe(str(wav), language="en", word_timestamps=True, vad_filter=False, beam_size=5)
data = []
for s in segs:
    data.append({"start": round(s.start, 2), "end": round(s.end, 2), "text": s.text.strip(),
                 "avg_logprob": round(s.avg_logprob, 3), "no_speech_prob": round(s.no_speech_prob, 3),
                 "words": [{"w": w.word, "s": round(w.start, 2), "e": round(w.end, 2), "p": round(w.probability, 3)}
                           for w in s.words]})
    print(f"[{s.start:7.2f} -> {s.end:7.2f}] {s.text.strip()}")
(out / f"{video.stem}_transcript.json").write_text(json.dumps(data, indent=1), encoding="utf-8")
