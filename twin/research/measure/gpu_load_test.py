"""Phase 2 step 7: how many students can one GPU serve? Voice (faster-qwen3-tts) + face motion (LAM A2E) under load.

Runs K worker processes at once (each its own model copy, like K service workers on one GPU). Each worker speaks the
real tutor answers from bridge/done/*.resp.json back to back, streaming, exactly like voice_service.synth: TTS chunk ->
A2E -> next chunk. Per utterance it records time to first audio and, for every chunk, whether it was ready before the
student's player needs it (playback starts with the first chunk; chunk i is due when chunks 0..i-1 have played).

Usage (WSL, .venv-fast; stop the voice service first so its VRAM is free):
  ~/teachreach-twin/.venv/bin/python research/measure/gpu_load_test.py --workers 1 2 3 --utterances 6
Writes research/measure/results/gpu_load_<gpu>.json
"""
import argparse
import glob
import json
import multiprocessing as mp
import os
import sys
import time
from pathlib import Path

DEMO = Path(__file__).resolve().parents[2]
MODEL = os.environ.get("TTS_MODEL", str(Path.home() / "tts" / "models" / "Qwen3-TTS-12Hz-0.6B-Base"))
REF = DEMO / "voices" / "default"
GEN = dict(language="English", temperature=0.9, top_k=50, top_p=1.0, repetition_penalty=1.05, do_sample=True)
CHUNK = 12


def answers():
    texts = [json.load(open(f, encoding="utf-8"))["text"] for f in sorted(glob.glob(str(DEMO / "bridge/done/*.resp.json")))]
    return [t for t in texts if t.strip()]


def worker(wid, n_utt, barrier, q):
    import numpy as np
    import torch
    sys.path.insert(0, str(DEMO / "tools" / "a2e"))
    from a2e_test import load_a2e
    from faster_qwen3_tts import FasterQwen3TTS
    tts = FasterQwen3TTS.from_pretrained(MODEL, device="cuda", dtype=torch.bfloat16, attn_implementation="sdpa")
    a2e, _ = load_a2e()
    ref_wav, ref_text = str(REF) + ".wav", Path(str(REF) + ".txt").read_text().strip()
    for _ in range(2):   # CUDA graphs + prompt cache + A2E warm-up, like the service
        for audio, sr, _ in tts.generate_voice_clone_streaming(text="Hello, warming up.", ref_audio=ref_wav,
                                                               ref_text=ref_text, chunk_size=CHUNK, **GEN):
            a2e.infer_streaming_audio(np.asarray(audio, np.float32), sr, None)
    texts = answers()
    barrier.wait()
    res = []
    t_start = time.perf_counter()
    for k in range(n_utt):
        text = texts[(k + wid) % len(texts)]
        t0 = time.perf_counter()
        ctx, first, played, audio_s, late, worst_late = None, None, 0.0, 0.0, 0, 0.0
        for audio, sr, _ in tts.generate_voice_clone_streaming(text=text, ref_audio=ref_wav, ref_text=ref_text,
                                                               chunk_size=CHUNK, **GEN):
            a = np.asarray(audio, np.float32)
            if a.size == 0:
                continue
            _, ctx = a2e.infer_streaming_audio(a, sr, ctx)
            now = time.perf_counter() - t0
            if first is None:
                first = now
            else:
                due = first + audio_s          # player needs this chunk when everything before it has played
                if now > due:
                    late += 1
                    worst_late = max(worst_late, now - due)
            audio_s += len(a) / sr
        gen_s = time.perf_counter() - t0
        res.append({"chars": len(text), "first_audio_s": round(first, 3), "gen_s": round(gen_s, 2),
                    "audio_s": round(audio_s, 2), "x_realtime": round(audio_s / gen_s, 2), "late_chunks": late,
                    "worst_gap_s": round(worst_late, 3)})
    q.put({"worker": wid, "wall_s": round(time.perf_counter() - t_start, 2), "utterances": res,
           "peak_vram_gib": round(torch.cuda.max_memory_allocated() / 2 ** 30, 2)})


def run(k, n_utt):
    ctx = mp.get_context("spawn")
    barrier, q = ctx.Barrier(k), ctx.Queue()
    ps = [ctx.Process(target=worker, args=(i, n_utt, barrier, q)) for i in range(k)]
    for p in ps:
        p.start()
    out = [q.get() for _ in ps]
    for p in ps:
        p.join()
    utt = [u for w in out for u in w["utterances"]]
    audio = sum(u["audio_s"] for u in utt)
    wall = max(w["wall_s"] for w in out)
    fa = sorted(u["first_audio_s"] for u in utt)
    return {"workers": k, "utterances": len(utt), "audio_s_total": round(audio, 1), "wall_s": wall,
            "aggregate_x_realtime": round(audio / wall, 2),
            "per_stream_x_realtime_min": min(u["x_realtime"] for u in utt),
            "per_stream_x_realtime_median": sorted(u["x_realtime"] for u in utt)[len(utt) // 2],
            "first_audio_s_median": fa[len(fa) // 2], "first_audio_s_max": fa[-1],
            "utterances_with_gaps": sum(1 for u in utt if u["late_chunks"]),
            "worst_gap_s": max(u["worst_gap_s"] for u in utt),
            "peak_vram_gib_per_worker": max(w["peak_vram_gib"] for w in out), "detail": out}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--workers", type=int, nargs="+", default=[1, 2, 3])
    ap.add_argument("--utterances", type=int, default=6)
    args = ap.parse_args()
    import torch
    gpu = torch.cuda.get_device_name(0)
    texts = answers()
    summary = {"gpu": gpu, "date": time.strftime("%Y-%m-%d"), "answers": len(texts),
               "answer_chars_mean": round(sum(map(len, texts)) / len(texts)), "runs": []}
    for k in args.workers:
        r = run(k, args.utterances)
        summary["runs"].append(r)
        print(f"K={k}: aggregate {r['aggregate_x_realtime']}x real time, per stream min {r['per_stream_x_realtime_min']}x, "
              f"first audio median {r['first_audio_s_median']} s / max {r['first_audio_s_max']} s, "
              f"utterances with gaps {r['utterances_with_gaps']}/{r['utterances']} (worst {r['worst_gap_s']} s), "
              f"VRAM/worker {r['peak_vram_gib_per_worker']} GiB", flush=True)
    out = Path(__file__).resolve().parent / "results"
    out.mkdir(parents=True, exist_ok=True)
    f = out / f"gpu_load_{gpu.replace(' ', '_')}.json"
    f.write_text(json.dumps(summary, indent=1))
    print("wrote", f)


if __name__ == "__main__":
    main()
