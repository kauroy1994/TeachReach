"""Quick clone check for a new voice prompt: a few course sentences in the cloned voice.

Usage (WSL, fast venv):  ~/tts/.venv-fast/bin/python tools/tts/clone_check.py <prompt base without .wav> [<prompt base> ...]
Writes <prompt base>_clone_<n>.wav next to each prompt. Stop the voice service first if GPU memory is short.
"""
import os, sys
from pathlib import Path
import numpy as np, soundfile as sf, torch
from faster_qwen3_tts import FasterQwen3TTS

MODEL = os.environ.get("TTS_MODEL", str(Path.home() / "tts" / "models" / "Qwen3-TTS-12Hz-0.6B-Base"))
GEN = dict(language="English", temperature=0.9, top_k=50, top_p=1.0, repetition_penalty=1.05, do_sample=True)
TEXTS = ["Great question. The learning rate controls how big each step of gradient descent is.",
         "If the training loss keeps going down but the test loss goes up, the model is starting to overfit.",
         "Let's work through it together: first compute the gradient, then take a small step in the opposite direction.",
         "Sorry, I don't have that in the course material, but you can ask me during office hours.",
         "A decision tree splits the data again and again, choosing the feature that separates the classes best.",
         "Regularization adds a penalty for large weights, which keeps the model simpler and helps it generalize."]

model = FasterQwen3TTS.from_pretrained(MODEL, device="cuda", dtype=torch.bfloat16, attn_implementation="sdpa")
for base in sys.argv[1:]:
    ref_wav, ref_text = base + ".wav", Path(base + ".txt").read_text().strip()
    for i, text in enumerate(TEXTS, 1):
        torch.manual_seed(i)
        chunks = [np.asarray(a, np.float32) for a, sr, _ in
                  model.generate_voice_clone_streaming(text=text, ref_audio=ref_wav, ref_text=ref_text, chunk_size=12,
                                                                  max_new_tokens=int(12 * (len(text) / 17 * 3 + 2)), **GEN)]
        wav = np.concatenate(chunks)
        sf.write(f"{base}_clone_{i}.wav", wav, 24000)
        x = len(wav) / 24000 / (len(text) / 17.0)   # 1.0 = normal speaking rate; the live service caps at ~1.7
        print(f"{Path(base).name} #{i}: {len(wav)/24000:.1f} s, length ratio {x:.2f}{'  RUNAWAY' if x > 1.7 else ''}")
