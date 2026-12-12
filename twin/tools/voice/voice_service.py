"""Teacher voice + face-motion service (Linux or WSL, NVIDIA GPU).

Text in -> streamed chunks out. Each chunk = ~1 s of cloned-voice audio (Qwen3-TTS 0.6B via faster-qwen3-tts) plus the
matching 30 fps ARKit-52 blendshape frames (LAM Audio2Expression, streaming mode, context carried across chunks).

Install: bash tools/voice/setup_voice.sh      Run: bash tools/voice/run_voice.sh      -> ws://127.0.0.1:8100/speak
Paths: TWIN_HOME (default ~/teachreach-twin) holds the models; TTS_MODEL, A2E_DIR, A2E_WEIGHT override single paths.
Voice prompts: config.yaml voice.voices (a .wav of ~20-30 s of clear speech + a .txt with its exact words).
Protocol (WebSocket /speak):
  client -> {"type": "speak", "id": "<utterance id>", "text": "...", "voice": "<name>"?}  |  {"type": "cancel"}
            voice = a name from config.yaml voice.voices (default "default")
  server -> binary chunk: b"TTSC" + uint32LE header_len + header JSON + int16 PCM (mono) + float32 [n_frames, 52]
            header = {id, seq, sr, n_samples, n_frames, fps, gen_ms}
         -> {"type": "end", "id", "first_chunk_ms", "total_ms", "audio_s"}   |  {"type": "error", "id", "message"}
GET /health -> {"ok": true, "names": [52 ARKit names], ...}
"""
import asyncio
import json
import os
import struct
import sys
import threading
import time
from pathlib import Path

import numpy as np
import torch
from fastapi import FastAPI, WebSocket, WebSocketDisconnect

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "a2e"))
from a2e_test import load_a2e  # noqa: E402

TWIN = Path(__file__).resolve().parents[2]  # the twin/ folder, wherever it is
TWIN_HOME = Path(os.environ.get("TWIN_HOME", Path.home() / "teachreach-twin")).expanduser()
MODEL = os.environ.get("TTS_MODEL", str(TWIN_HOME / "models" / "Qwen3-TTS-12Hz-0.6B-Base"))


def load_voices():
    """name -> (wav path, transcript) from config.yaml voice.voices; TEACHER_VOICE overrides "default"."""
    import yaml
    cfg = yaml.safe_load((TWIN / "config.yaml").read_text(encoding="utf-8"))
    names = dict((cfg.get("voice") or {}).get("voices") or {})
    names.setdefault("default", "voices/default")
    if os.environ.get("TEACHER_VOICE"):
        names["default"] = os.environ["TEACHER_VOICE"]
    out = {}
    for name, base in names.items():
        base = TWIN / base if not os.path.isabs(base) else Path(base)
        wav, txt = Path(str(base) + ".wav"), Path(str(base) + ".txt")
        if not (wav.is_file() and txt.is_file()):
            print(f"voice '{name}' skipped: {wav} or its .txt is missing (requests for it use the default voice)", flush=True)
            continue
        out[name] = (str(wav), txt.read_text(encoding="utf-8").strip())
    if "default" not in out:
        raise SystemExit(f"Default voice prompt missing: {names['default']}.wav and .txt (relative to {TWIN}). "
                         "No voice recordings ship with the repo. Record your own: see voices/README.md.")
    return out


VOICES = load_voices()
CHUNK = int(os.environ.get("TTS_CHUNK", "12"))  # codec steps per chunk, 12 = ~1 s
GEN = dict(language="English", temperature=0.9, top_k=50, top_p=1.0, repetition_penalty=1.05, do_sample=True)
# Runaway guard (step 7, 4 Dec 2026): in 2 of 42 measured answers the sampled TTS did not stop (498 chars -> 134 s of
# audio). Normal answers came out at 1.03-1.53x of len/17 s; cap at 1.7x + 2 s (codec = 12 steps per second).
CHARS_PER_S, MAX_LEN_FACTOR, CODEC_HZ = 17.0, 1.7, 12


def max_tokens(text):
    return min(2048, int(CODEC_HZ * (len(text) / CHARS_PER_S * MAX_LEN_FACTOR + 2)))

app = FastAPI(title="teacher voice service")
gpu_lock = threading.Lock()
state = {}


@app.on_event("startup")
def startup():
    from faster_qwen3_tts import FasterQwen3TTS
    if not Path(MODEL).is_dir():
        raise SystemExit(f"Voice model not found at {MODEL}. Run tools/voice/setup_voice.sh (or set TTS_MODEL).")
    t0 = time.perf_counter()
    tts = FasterQwen3TTS.from_pretrained(MODEL, device="cuda", dtype=torch.bfloat16, attn_implementation="sdpa")
    a2e, names = load_a2e()
    state.update(tts=tts, a2e=a2e, names=names)
    for i in range(2):  # CUDA graph capture + A2E warm-up, then one pass per voice (its prompt cache)
        for name, (wav, text) in (VOICES.items() if i else [("default", VOICES["default"])]):
            for audio, sr, _ in tts.generate_voice_clone_streaming(text="Hello, warming up.", ref_audio=wav,
                                                                   ref_text=text, chunk_size=CHUNK, **GEN):
                a2e.infer_streaming_audio(np.asarray(audio, np.float32), sr, None)
    state["ready_s"] = round(time.perf_counter() - t0, 1)
    print(f"voice service ready in {state['ready_s']} s, voices: " +
          ", ".join(f"{n}={w}" for n, (w, _) in VOICES.items()), flush=True)


@app.get("/health")
def health():
    return {"ok": "tts" in state, "names": state.get("names"), "voices": {n: w for n, (w, _) in VOICES.items()},
            "chunk": CHUNK,
            "ready_s": state.get("ready_s")}


def synth(text, uid, emit, cancel, voice="default"):
    """Runs in a worker thread: TTS stream -> A2E per chunk -> emit(packet)."""
    tts, a2e = state["tts"], state["a2e"]
    ref_wav, ref_text = VOICES.get(voice) or VOICES["default"]
    with gpu_lock:
        t0 = time.perf_counter()
        ctx, seq, first, n_audio, sr = None, 0, None, 0, 24000
        for audio, sr, _ in tts.generate_voice_clone_streaming(text=text, ref_audio=ref_wav, ref_text=ref_text,
                                                               chunk_size=CHUNK, max_new_tokens=max_tokens(text),
                                                               **GEN):
            if cancel.is_set():
                break
            a = np.asarray(audio, np.float32)
            if a.size == 0:
                continue
            res, ctx = a2e.infer_streaming_audio(a, sr, ctx)
            exp = np.asarray(res["expression"], np.float32) if res and res.get("expression") is not None \
                else np.zeros((int(np.ceil(len(a) / sr * 30)), 52), np.float32)
            gen_ms = round((time.perf_counter() - t0) * 1000)
            first = first if first is not None else gen_ms
            pcm = (np.clip(a, -1, 1) * 32767).astype("<i2").tobytes()
            hdr = json.dumps({"id": uid, "seq": seq, "sr": sr, "n_samples": len(a), "n_frames": len(exp), "fps": 30,
                              "gen_ms": gen_ms}).encode()
            emit(b"TTSC" + struct.pack("<I", len(hdr)) + hdr + pcm + exp.astype("<f4").tobytes())
            seq += 1
            n_audio += len(a)
        emit({"type": "end", "id": uid, "first_chunk_ms": first, "total_ms": round((time.perf_counter() - t0) * 1000),
              "audio_s": round(n_audio / sr, 2), "cancelled": cancel.is_set()})


@app.websocket("/speak")
async def speak(ws: WebSocket):
    await ws.accept()
    loop = asyncio.get_running_loop()
    out_q: asyncio.Queue = asyncio.Queue()
    cancel = threading.Event()
    worker = None

    async def sender():
        while True:
            item = await out_q.get()
            if isinstance(item, bytes):
                await ws.send_bytes(item)
            else:
                await ws.send_json(item)

    send_task = asyncio.create_task(sender())
    try:
        while True:
            msg = json.loads(await ws.receive_text())
            if msg.get("type") == "cancel":
                cancel.set()
            elif msg.get("type") == "speak":
                if worker is not None and not worker.done():
                    cancel.set()
                    await worker
                cancel = threading.Event()
                uid, text, voice = msg.get("id", ""), (msg.get("text") or "").strip(), msg.get("voice") or "default"
                if not text:
                    continue
                emit = lambda item: loop.call_soon_threadsafe(out_q.put_nowait, item)  # noqa: E731

                def job(text=text, uid=uid, emit=emit, cancel=cancel, voice=voice):
                    try:
                        synth(text, uid, emit, cancel, voice)
                    except Exception as e:  # report instead of killing the socket
                        emit({"type": "error", "id": uid, "message": repr(e)})
                worker = loop.run_in_executor(None, job)
    except WebSocketDisconnect:
        cancel.set()
    finally:
        send_task.cancel()
