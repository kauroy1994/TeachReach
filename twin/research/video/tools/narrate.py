"""Synthesize narration lines with the teacher voice service (ws://127.0.0.1:8100/speak) into WAV files.

Usage: .venv\\Scripts\\python.exe tools\\video\\narrate.py <lines.json> <out_dir> [--voice default] [--only id,id]
lines.json: {"<id>": "text", ...}  ->  <out_dir>/<id>.wav (24 kHz mono) + durations.json
The TTS model sometimes stops before the last word is finished (the clip ends at full level): such takes are
regenerated, up to --tries times, keeping the one whose last 80 ms is quietest.
"""
import argparse
import asyncio
import json
import math
import os
import struct
import wave

import websockets


async def say(ws, uid, text, voice):
    await ws.send(json.dumps({"type": "speak", "id": uid, "text": text, "voice": voice}))
    pcm, sr = bytearray(), 24000
    while True:
        m = await ws.recv()
        if isinstance(m, bytes):
            hl = struct.unpack("<I", m[4:8])[0]
            h = json.loads(m[8:8 + hl])
            sr = h["sr"]
            pcm += m[8 + hl:8 + hl + h["n_samples"] * 2]
        else:
            j = json.loads(m)
            if j.get("type") == "end" and j.get("id") == uid:
                return bytes(pcm), sr
            if j.get("type") == "error":
                raise RuntimeError(j)


def tail_db(pcm, sr, secs=0.08):
    n = int(sr * secs)
    tail = struct.unpack(f"<{n}h", pcm[-2 * n:]) if len(pcm) >= 2 * n else (0,)
    rms = math.sqrt(sum(v * v for v in tail) / len(tail)) / 32768
    return 20 * math.log10(max(rms, 1e-6))


async def main_async(a):
    lines = json.load(open(a.lines, encoding="utf-8"))
    os.makedirs(a.out, exist_ok=True)
    dpath = os.path.join(a.out, "durations.json")
    durs = json.load(open(dpath)) if os.path.exists(dpath) else {}
    only = set(a.only.split(",")) if a.only else None
    async with websockets.connect("ws://127.0.0.1:8100/speak", max_size=100_000_000) as ws:
        for uid, text in lines.items():
            if only and uid not in only:
                continue
            best = None
            for k in range(a.tries):
                pcm, sr = await say(ws, f"{uid}-{k}", text, a.voice)
                db = tail_db(pcm, sr)
                print(f"  {uid} take {k + 1}: {len(pcm) / 2 / sr:.2f} s, last 80 ms at {db:.1f} dB", flush=True)
                if best is None or db < best[2]:
                    best = (pcm, sr, db)
                if db < a.max_tail_db:
                    break
            pcm, sr, db = best
            if db >= a.max_tail_db:
                print(f"  WARNING {uid}: every take ends mid-sound", flush=True)
            with wave.open(os.path.join(a.out, uid + ".wav"), "wb") as w:
                w.setnchannels(1); w.setsampwidth(2); w.setframerate(sr); w.writeframes(pcm)
            durs[uid] = round(len(pcm) / 2 / sr, 2)
            print(f"{uid}: {durs[uid]} s", flush=True)
    json.dump(durs, open(dpath, "w"), indent=1)


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("lines")
    ap.add_argument("out")
    ap.add_argument("--voice", default="default")
    ap.add_argument("--only", default=None)
    ap.add_argument("--tries", type=int, default=6)
    ap.add_argument("--max-tail-db", type=float, default=-55.0, help="a take must end quieter than this")
    asyncio.run(main_async(ap.parse_args()))
