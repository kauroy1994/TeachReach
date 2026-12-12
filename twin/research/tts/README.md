# Qwen3-TTS voice clone in WSL2 (phase 2 step 4, done 4 Dec 2026)

Model: **Qwen3-TTS-12Hz-0.6B-Base** (Apache-2.0), at `/home/lam/tts/models/Qwen3-TTS-12Hz-0.6B-Base` (2.4 GB).
Two venvs in WSL, both torch 2.11.0+cu128, separate from LAM (each pins a different transformers):

| venv | runtime | use |
|---|---|---|
| `~/tts/.venv-fast` | **faster-qwen3-tts 0.5.4** (CUDA graphs, real streaming), transformers 5.15.1, qwen-tts-hf 0.1.1.post1 | **use this** for the live app |
| `~/tts/.venv` | official qwen-tts 0.1.1, transformers 4.57.3 | reference/baseline; speaker-embedding scoring |

## Setup
```
wsl -d Ubuntu-24.04 -- bash <twin>/tools/tts/wsl_setup_tts.sh       # model + official runtime
wsl -d Ubuntu-24.04 -- bash <twin>/tools/tts/wsl_setup_tts_fast.sh  # fast runtime
```
(Strip CRLF first if needed: `sed 's/\r$//'`.) SoX is installed via apt (qwen-tts warns without it).
Frozen versions: `requirements-tts-frozen.txt`, `requirements-tts-fast-frozen.txt`.
**Pin transformers 5.15.x** in the fast venv: 5.24 made `MimiModel.upsample` a read-only property and qwen-tts-hf
crashes at load (`property 'upsample' ... has no setter`).

## Tests
- `clone_test.py` (official runtime): 3 reference clips x 6 sentences, sentence-by-sentence timing, speaker similarity.
- `fast_stream_test.py` (fast runtime): whole answers streamed as one text; time to first chunk, x real time, chunk sizes.
Outputs and listening notes: `Demo/output/voice/` (README there).

## Results (RTX 5070, WSL2, bf16, sdpa attention, no flash-attn)
| | official qwen-tts 0.1.1 | faster-qwen3-tts 0.5.4 |
|---|---|---|
| first audio | 2.0-3.0 s for a 2-word first sentence; **14-18 s** if the first sentence is long | **0.35-0.65 s** (chunk 12); 0.22-0.35 s (chunk 4) |
| speed | 0.46x real time (generation slower than playback; GPU ~15% busy, launch-bound) | **2.4-3.2x real time** |
| 24 s answer | 50 s to generate, ~30 s of stalls if played sentence by sentence | 6.4-7.9 s, no stalls |
| VRAM peak | 2.75 GiB | 3.08 GiB |
| load | 1.4 s | 4.5 s + 7 s warm-up (graph capture, once per process) |

- The official package has **no streaming output** (`non_streaming_mode=False` only simulates streaming text input), and
  its eager per-token decode (1 talker step + 15 code-predictor steps per 80 ms frame) is CPU/launch-bound. The fast
  runtime captures both decoders as CUDA graphs with a static cache.
- chunk_size 12 (~1 s of audio per chunk) is the best default: first audio about 0.5 s, highest throughput. chunk 4 halves
  first-audio time but costs ~15% throughput.
- **Chosen voice prompt: `voice_clean_30s.wav` + `.txt`** (user's listening test, 4 Dec 2026).
- Reference clip choice barely changes speed; short_7s was fastest (shorter prompt).
- Speaker-embedding cosine (Qwen's own encoder) is **saturated**: clones 0.992-0.993 vs held-out real speech, real vs
  real 0.995-0.997. It confirms "same speaker family" but cannot rank clips. Judge by ear.
- Sessions per GPU: one stream uses about 15-35% of the 5070's time at 3x real time, so roughly 2-3 concurrent speaking
  streams per card before batching. Not measured yet (step 7).
