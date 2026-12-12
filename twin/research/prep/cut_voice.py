"""Phase 2 step 1c: cut voice-clone reference clips from demo.mp4 using the Whisper transcript.

Usage: .venv-prep\Scripts\python.exe tools\prep\cut_voice.py
Writes teacher\prepared\voice\<name>.wav (24 kHz mono 16-bit, 30 ms fades, no other processing) and <name>.txt,
plus clips.json with levels (peak, RMS, noise floor in pauses, clipped samples).
"""
import json
import subprocess
from pathlib import Path

import imageio_ffmpeg
import numpy as np
import soundfile as sf

ROOT = Path(__file__).resolve().parents[2]
VOICE = ROOT / "teacher" / "prepared" / "voice"
VIDEO = ROOT / "teacher" / "demo.mp4"
SR = 24000
PAD = 0.35  # seconds of room tone before/after speech

# (name, first segment start, last segment end) - boundaries taken from demo_transcript.json
CLIPS = [
    ("voice_clean_30s", 147.40, 174.70, "Part 5 clean voice sample (read slowly, matches script exactly). Primary."),
    ("voice_teaching_32s", 16.44, 48.26, "Part 2 natural teaching speech (closer to office-hours cadence)."),
    ("voice_ref_short", 153.50, 159.66, "Short single-sentence reference for low-latency cloning prompts."),
]


def db(x):
    return 20 * np.log10(max(float(x), 1e-9))


def main():
    segs = json.loads((VOICE / "demo_transcript.json").read_text(encoding="utf-8"))
    ff = imageio_ffmpeg.get_ffmpeg_exe()
    full = VOICE / "demo_24k.wav"
    subprocess.run([ff, "-y", "-hide_banner", "-loglevel", "error", "-i", str(VIDEO), "-vn", "-ac", "1", "-ar", str(SR),
                    "-c:a", "pcm_f32le", str(full)], check=True)
    audio, sr = sf.read(full, dtype="float32")
    assert sr == SR
    report = []
    for name, t0, t1, note in CLIPS:
        inside = [s for s in segs if s["start"] >= t0 - 0.01 and s["end"] <= t1 + 0.01]
        text = " ".join(s["text"] for s in inside)
        a, b = int((t0 - PAD) * SR), int((t1 + PAD) * SR)
        clip = audio[a:b].copy()
        f = int(0.03 * SR)
        clip[:f] *= np.linspace(0, 1, f)
        clip[-f:] *= np.linspace(1, 0, f)
        # noise floor: 50 ms RMS windows inside word gaps > 150 ms
        words = [w for s in inside for w in s["words"]]
        gaps = [(words[i]["e"], words[i + 1]["s"]) for i in range(len(words) - 1) if words[i + 1]["s"] - words[i]["e"] > 0.15]
        gap_rms = []
        for g0, g1 in gaps:
            seg = audio[int((g0 + 0.03) * SR):int((g1 - 0.03) * SR)]
            if len(seg) > 0.05 * SR:
                gap_rms.append(np.sqrt(np.mean(seg ** 2)))
        sf.write(VOICE / f"{name}.wav", clip, SR, subtype="PCM_16")
        (VOICE / f"{name}.txt").write_text(text + "\n", encoding="utf-8")
        low_p = [w for w in words if w["p"] < 0.6]
        report.append({
            "file": f"{name}.wav", "note": note, "source": "teacher/demo.mp4", "start_s": round(t0 - PAD, 2),
            "end_s": round(t1 + PAD, 2), "duration_s": round(len(clip) / SR, 2), "sample_rate": SR,
            "peak_dbfs": round(db(np.abs(clip).max()), 1), "rms_dbfs": round(db(np.sqrt(np.mean(clip ** 2))), 1),
            "noise_floor_dbfs": round(db(np.median(gap_rms)), 1) if gap_rms else None,
            "clipped_samples": int(np.sum(np.abs(clip) >= 0.999)),
            "low_confidence_words": [f"{w['w'].strip()}@{w['s']}({w['p']})" for w in low_p], "transcript": text})
    (VOICE / "clips.json").write_text(json.dumps(report, indent=1), encoding="utf-8")
    full.unlink()
    print(json.dumps(report, indent=1))


if __name__ == "__main__":
    main()
