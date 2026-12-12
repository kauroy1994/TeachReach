"""Phase 2 step 7 side finding: how often does the sampled TTS fail to stop ("runaway"), and does per-sentence synthesis fix it?

For each recorded tutor answer (bridge/done/*.resp.json) x reps, synthesise it (a) as one text, (b) sentence by sentence
(each sentence with its own length cap). Reports length ratio vs len/17 s, runaway rate (ratio > 1.6), speed and
what the extra audio is (RMS of the part past the expected length: babble or silence).

Usage (WSL, .venv-fast):  ~/teachreach-twin/.venv/bin/python research/measure/runaway_test.py --reps 3
Writes research/measure/results/runaway.json
"""
import os
import argparse
import glob
import json
import re
import time
from pathlib import Path

import numpy as np
import torch

DEMO = Path(__file__).resolve().parents[2]
MODEL = os.environ.get("TTS_MODEL", str(Path.home() / "tts" / "models" / "Qwen3-TTS-12Hz-0.6B-Base"))
REF = DEMO / "voices" / "default"
GEN = dict(language="English", temperature=0.9, top_k=50, top_p=1.0, repetition_penalty=1.05, do_sample=True)
CPS = 17.0


def sentences(text):
    parts = [p.strip() for p in re.split(r"(?<=[.!?])\s+", text.strip()) if p.strip()]
    return parts or [text]


def synth(tts, text, cap_factor, cap_pad, ref_wav, ref_text):
    out = []
    for audio, sr, _ in tts.generate_voice_clone_streaming(
            text=text, ref_audio=ref_wav, ref_text=ref_text, chunk_size=12,
            max_new_tokens=min(2048, int(12 * (len(text) / CPS * cap_factor + cap_pad))), **GEN):
        out.append(np.asarray(audio, np.float32))
    return (np.concatenate(out) if out else np.zeros(0, np.float32)), sr


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--reps", type=int, default=3)
    args = ap.parse_args()
    from faster_qwen3_tts import FasterQwen3TTS
    tts = FasterQwen3TTS.from_pretrained(MODEL, device="cuda", dtype=torch.bfloat16, attn_implementation="sdpa")
    ref_wav, ref_text = str(REF) + ".wav", Path(str(REF) + ".txt").read_text().strip()
    synth(tts, "Hello, warming up.", 3, 2, ref_wav, ref_text)
    texts = [json.load(open(f, encoding="utf-8"))["text"] for f in sorted(glob.glob(str(DEMO / "bridge/done/*.resp.json")))]
    res = {"whole": [], "sentences": []}
    for rep in range(args.reps):
        for text in texts:
            exp = len(text) / CPS
            for mode in ("whole", "sentences"):
                t0 = time.perf_counter()
                if mode == "whole":   # uncapped (2048) to see the raw behaviour
                    a, sr = synth(tts, text, 100, 0, ref_wav, ref_text)
                    sent_flags = []
                else:
                    pieces, sent_flags = [], []
                    for s in sentences(text):
                        p, sr = synth(tts, s, 1.7, 1.0, ref_wav, ref_text)
                        sent_flags.append(round(len(p) / sr / (len(s) / CPS), 2))
                        pieces.append(p)
                    a = np.concatenate(pieces)
                gen = time.perf_counter() - t0
                dur = len(a) / sr
                tail = a[int(exp * 1.25 * sr):]
                res[mode].append({"chars": len(text), "audio_s": round(dur, 2), "ratio": round(dur / exp, 2),
                                  "x_realtime": round(dur / gen, 2),
                                  "tail_rms_db": round(float(20 * np.log10(np.sqrt(np.mean(tail ** 2)) + 1e-9)), 1) if tail.size else None,
                                  "body_rms_db": round(float(20 * np.log10(np.sqrt(np.mean(a[:int(exp * sr)] ** 2)) + 1e-9)), 1),
                                  "sentence_ratios": sent_flags})
                print(mode, res[mode][-1], flush=True)
    summ = {}
    for mode, rows in res.items():
        r = np.array([x["ratio"] for x in rows])
        summ[mode] = {"n": len(rows), "runaway_rate": round(float((r > 1.6).mean()), 3), "ratio_max": float(r.max()),
                      "ratio_median": float(np.median(r)), "x_realtime_median": float(np.median([x["x_realtime"] for x in rows]))}
    out = Path(__file__).resolve().parent / "results" / "runaway.json"
    out.write_text(json.dumps({"summary": summ, "runs": res}, indent=1))
    print(json.dumps(summ, indent=1))


if __name__ == "__main__":
    main()
