"""Phase 2 step 4b: faster-qwen3-tts (CUDA graphs, real streaming) latency on the RTX 5070.

Usage (WSL): ~/tts/.venv-fast/bin/python <twin>/tools/tts/fast_stream_test.py
Outputs: Demo/output/voice/fast_<ref>/*.wav, Demo/output/voice/results_fast.json

first_chunk_s = time from the generate call to the first playable audio chunk (true time-to-first-audio).
Whole answers are streamed as ONE text (no sentence splitting needed any more).
"""
import os
import json
import time
from pathlib import Path

import numpy as np
import soundfile as sf
import torch
from faster_qwen3_tts import FasterQwen3TTS

WIN = Path(__file__).resolve().parents[2]
VOICE = WIN / "teacher" / "prepared" / "voice"
OUT = WIN / "output" / "voice"
MODEL = os.environ.get("TTS_MODEL", str(Path.home() / "tts" / "models" / "Qwen3-TTS-12Hz-0.6B-Base"))
REFS = {"clean_28s": "voice_clean_30s", "short_7s": "voice_ref_short", "teaching_32s": "voice_teaching_32s"}
TEXTS = {
    "answer": "Great question. A matrix is just a compact way to describe a transformation, like a rotation, a scale, or a "
              "translation. When we multiply the matrices together, we get one combined transformation that the GPU can "
              "apply to every vertex. If that still feels tricky, try it with a single point on paper first, and then we "
              "can look at it together.",
    "handoff": "Sorry, I don't have that in the course material, so I'll pass your question on to the teacher.",
    "encourage": "You're doing really well. Rasterization takes everyone a while, so keep going.",
}
GEN = dict(language="English", temperature=0.9, top_k=50, top_p=1.0, repetition_penalty=1.05, do_sample=True)


def stream(model, text, ref, chunk_size):
    t0 = time.perf_counter()
    first, chunks, sr = None, [], 24000
    for audio, sr, _ in model.generate_voice_clone_streaming(text=text, ref_audio=str(VOICE / f"{ref}.wav"),
                                                             ref_text=(VOICE / f"{ref}.txt").read_text().strip(),
                                                             chunk_size=chunk_size, **GEN):
        if first is None:
            torch.cuda.synchronize()
            first = time.perf_counter() - t0
        chunks.append(np.asarray(audio, np.float32))
    torch.cuda.synchronize()
    total = time.perf_counter() - t0
    wav = np.concatenate(chunks)
    dur = len(wav) / sr
    return wav, sr, {"first_chunk_s": round(first, 3), "gen_s": round(total, 2), "audio_s": round(dur, 2),
                     "x_realtime": round(dur / total, 2), "chunks": len(chunks)}


def main():
    t0 = time.perf_counter()
    model = FasterQwen3TTS.from_pretrained(MODEL, device="cuda", dtype=torch.bfloat16, attn_implementation="sdpa")
    load_s = time.perf_counter() - t0
    t0 = time.perf_counter()
    for _ in range(2):  # warm-up: graph capture + allocator
        stream(model, "Warm up, please.", REFS["short_7s"], 12)
    res = {"model_load_s": round(load_s, 1), "warmup_s": round(time.perf_counter() - t0, 1),
           "runtime": "faster-qwen3-tts 0.5.4, CUDA graphs, bf16, sdpa", "refs": {}}
    torch.cuda.reset_peak_memory_stats()
    for name, ref in REFS.items():
        d = OUT / f"fast_{name}"
        d.mkdir(parents=True, exist_ok=True)
        r = {}
        for tag, text in TEXTS.items():
            torch.manual_seed(0)
            wav, sr, m = stream(model, text, ref, 12)
            sf.write(d / f"{tag}.wav", wav, sr)
            r[tag] = m
        # latency vs chunk size on the full answer (smaller chunk = earlier first audio, more decode overhead)
        for cs in (4, 8):
            torch.manual_seed(0)
            _, _, m = stream(model, TEXTS["answer"], ref, cs)
            r[f"answer_chunk{cs}"] = m
        res["refs"][name] = r
        print(name, json.dumps(r))
    res["peak_vram_gib"] = round(torch.cuda.max_memory_allocated() / 2**30, 2)
    (OUT / "results_fast.json").write_text(json.dumps(res, indent=1))
    print(json.dumps({k: v for k, v in res.items() if k != "refs"}))


if __name__ == "__main__":
    main()
