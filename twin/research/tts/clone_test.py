"""Phase 2 step 4: clone the teacher's voice with Qwen3-TTS 0.6B Base and measure latency.

Usage (WSL): ~/tts/.venv/bin/python <twin>/tools/tts/clone_test.py
Outputs: Demo/output/voice/<ref>/*.wav, Demo/output/voice/results.json

The qwen-tts 0.1.1 API has no streaming audio output, so "first audio" = time to synthesise the FIRST SENTENCE of an
answer (the app would split LLM output into sentences and play sentence 1 while sentence 2 is generated).
Speaker similarity: cosine between Qwen3-TTS speaker embeddings of the clone and of REAL teacher speech that was NOT
used as the reference (held-out), compared with real-vs-real similarity between two different real clips.
"""
import os
import json
import time
from pathlib import Path

import numpy as np
import soundfile as sf
import torch
from qwen_tts import Qwen3TTSModel

WIN = Path(__file__).resolve().parents[2]
VOICE = WIN / "teacher" / "prepared" / "voice"
OUT = WIN / "output" / "voice"
MODEL = os.environ.get("TTS_MODEL", str(Path.home() / "tts" / "models" / "Qwen3-TTS-12Hz-0.6B-Base"))

REFS = {  # name -> (wav, transcript txt)
    "clean_28s": ("voice_clean_30s.wav", "voice_clean_30s.txt"),
    "short_7s": ("voice_ref_short.wav", "voice_ref_short.txt"),
    "teaching_32s": ("voice_teaching_32s.wav", "voice_teaching_32s.txt"),
}
# typical twin answers, split into sentences the way the app would
ANSWER = [
    "Great question.",
    "A matrix is just a compact way to describe a transformation, like a rotation, a scale, or a translation.",
    "When we multiply the matrices together, we get one combined transformation that the GPU can apply to every vertex.",
    "If that still feels tricky, try it with a single point on paper first, and then we can look at it together.",
]
EXTRA = {
    "handoff": "Sorry, I don't have that in the course material, so I'll pass your question on to the teacher.",
    "encourage": "You're doing really well. Rasterization takes everyone a while, so keep going.",
}


def emb(model, wav, sr):
    import librosa
    target = model.model.speaker_encoder_sample_rate
    if sr != target:
        wav = librosa.resample(y=wav.astype(np.float32), orig_sr=sr, target_sr=target)
    e = model.model.extract_speaker_embedding(audio=wav, sr=target)
    e = e.float().flatten()
    return e / e.norm()


def cos(a, b):
    return round(float((a * b).sum()), 4)


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    t0 = time.perf_counter()
    model = Qwen3TTSModel.from_pretrained(MODEL, device_map="cuda:0", dtype=torch.bfloat16, attn_implementation="sdpa")
    res = {"model_load_s": round(time.perf_counter() - t0, 1), "attn": "sdpa (no flash-attn)", "dtype": "bf16"}

    real = {k: sf.read(VOICE / v[0], dtype="float32") for k, v in REFS.items()}
    real_emb = {k: emb(model, w, sr) for k, (w, sr) in real.items()}
    res["real_vs_real_similarity"] = {"clean_28s~teaching_32s": cos(real_emb["clean_28s"], real_emb["teaching_32s"]),
                                      "short_7s~teaching_32s": cos(real_emb["short_7s"], real_emb["teaching_32s"])}
    # held-out real reference for each prompt: teaching clip is held out for clean/short; clean clip for teaching
    held_out = {"clean_28s": "teaching_32s", "short_7s": "teaching_32s", "teaching_32s": "clean_28s"}

    gen_kw = dict(language="English", do_sample=True, top_k=50, top_p=1.0, temperature=0.9, repetition_penalty=1.05,
                  max_new_tokens=1024)

    # warm-up (CUDA kernels, allocator)
    p = model.create_voice_clone_prompt(ref_audio=str(VOICE / REFS["short_7s"][0]),
                                        ref_text=(VOICE / REFS["short_7s"][1]).read_text().strip())
    model.generate_voice_clone(text="Warm up.", voice_clone_prompt=p, **gen_kw)
    torch.cuda.synchronize()
    torch.cuda.reset_peak_memory_stats()

    res["refs"] = {}
    for name, (wav_f, txt_f) in REFS.items():
        torch.manual_seed(0)
        d = OUT / name
        d.mkdir(exist_ok=True)
        t0 = time.perf_counter()
        prompt = model.create_voice_clone_prompt(ref_audio=str(VOICE / wav_f), ref_text=(VOICE / txt_f).read_text().strip())
        torch.cuda.synchronize()
        r = {"prompt_build_s": round(time.perf_counter() - t0, 2), "sentences": []}
        pieces, sr_out = [], None
        for i, s in enumerate(ANSWER + list(EXTRA.values())):
            t0 = time.perf_counter()
            wavs, sr_out = model.generate_voice_clone(text=s, voice_clone_prompt=prompt, **gen_kw)
            torch.cuda.synchronize()
            dt = time.perf_counter() - t0
            w = wavs[0].astype(np.float32)
            dur = len(w) / sr_out
            tag = f"answer_{i+1}" if i < len(ANSWER) else list(EXTRA)[i - len(ANSWER)]
            sf.write(d / f"{tag}.wav", w, sr_out)
            if i < len(ANSWER):
                pieces.append(w)
            r["sentences"].append({"tag": tag, "words": len(s.split()), "gen_s": round(dt, 2),
                                   "audio_s": round(dur, 2), "rtf": round(dt / max(dur, 1e-3), 3)})
        gap = np.zeros(int(0.25 * sr_out), np.float32)
        full = np.concatenate([x for p_ in pieces for x in (p_, gap)])
        sf.write(d / "answer_full.wav", full, sr_out)
        s_ans = r["sentences"][:len(ANSWER)]
        # sentence pipeline: audio starts after sentence 1; stalls if sentence k+1 takes longer than sentence k plays
        play_t, ready_t, stall = 0.0, 0.0, 0.0
        for k, s in enumerate(s_ans):
            ready_t += s["gen_s"]
            if k == 0:
                play_t = ready_t
            elif ready_t > play_t:
                stall += ready_t - play_t
                play_t = ready_t
            play_t += s["audio_s"] + 0.25
        r["first_audio_s"] = s_ans[0]["gen_s"]
        r["first_audio_s_if_first_sentence_is_long"] = s_ans[1]["gen_s"]
        r["answer_total_gen_s"] = round(sum(s["gen_s"] for s in s_ans), 2)
        r["answer_audio_s"] = round(sum(s["audio_s"] for s in s_ans), 2)
        r["answer_stall_s"] = round(stall, 2)
        r["mean_rtf"] = round(float(np.mean([s["rtf"] for s in r["sentences"]])), 3)
        r["similarity_to_heldout_real"] = cos(emb(model, full, sr_out), real_emb[held_out[name]])
        r["similarity_to_own_ref"] = cos(emb(model, full, sr_out), real_emb[name])
        res["refs"][name] = r
        print(name, json.dumps({k: v for k, v in r.items() if k != "sentences"}))
    res["sample_rate"] = sr_out
    res["peak_vram_gib"] = round(torch.cuda.max_memory_allocated() / 2**30, 2)
    (OUT / "results.json").write_text(json.dumps(res, indent=1))
    print(json.dumps({k: v for k, v in res.items() if k != "refs"}, indent=1))


if __name__ == "__main__":
    main()
