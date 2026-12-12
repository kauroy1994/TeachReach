# Voice + face-motion service

`voice_service.py` turns text into the teacher's cloned voice and matching face motion, streamed in ~1 s chunks:

- **Voice:** Qwen3-TTS 12Hz 0.6B Base, run by faster-qwen3-tts (CUDA graphs, real streaming). It clones the voice
  from one 20-30 s prompt (`voices/`, see [voices/README.md](../../voices/README.md)).
- **Face motion:** LAM Audio2Expression (streaming), 30 fps ARKit-52 blendshapes from the generated audio.

It runs in Linux or WSL2 on an NVIDIA GPU. Setup steps are in the setup guides
([Windows](../../docs/SETUP_WINDOWS.md), [Linux](../../docs/SETUP_LINUX.md)).

| File | Role |
|---|---|
| `setup_voice_system.sh` | System packages (run once as root) |
| `setup_voice.sh` | Python 3.12 environment, voice model and face-motion model into `TWIN_HOME` (default `~/teachreach-twin`), pinned |
| `requirements-voice.txt` | Pinned Python packages |
| `run_voice.sh` | Starts the service on `ws://127.0.0.1:8100/speak` (`run.bat` / `run.sh` call it) |
| `voice_service.py` | The service; `GET /health` shows whether it is ready |

Environment variables: `TWIN_HOME` (install folder), `TTS_MODEL`, `A2E_DIR`, `A2E_WEIGHT` (single paths),
`TEACHER_VOICE` (another default prompt, without the extension), `TTS_CHUNK` (codec steps per chunk, 12 = ~1 s).

## Protocol (`ws://127.0.0.1:8100/speak`)
- client: `{"type": "speak", "id", "text", "voice"?}` or `{"type": "cancel"}`
- server: binary chunks `"TTSC" + uint32 header length + header JSON {id, seq, sr, n_samples, n_frames, fps, gen_ms}
  + int16 PCM + float32 [n_frames, 52]`, then `{"type": "end", "id", "first_chunk_ms", "total_ms", "audio_s"}` or
  `{"type": "error", "id", "message"}`.

The twin server relays these unchanged to the browser, which plays the audio gap-free and picks the face frame for
the current audio time.

## Measured
- RTX 5070 (12 GB): first audio ~0.55 s after the reply text; 2.8x real time for one stream; TTS ~3.1 GiB + A2E
  ~0.4 GiB of GPU memory. Two simultaneous speakers fit in 12 GB, three do not. Details: `research/measure/`.
- RTX 5090 (32 GB): first audio 0.41 s, ready 8-15 s after start.
- Runaway guard: generation is capped at 1.7x the expected length + 2 s (`max_tokens()`); before it, 2 of 42 sampled
  answers never stopped.
