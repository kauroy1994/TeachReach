"""Phase 2 step 7: end-to-end latency of the live pipeline, without the LLM's own time.

Connects to the running server (ws://127.0.0.1:8000/ws) like the page does, asks questions, and answers each
bridge request at once with a recorded answer (a stand-in for an instant LLM). Measures per question:
  reply_s       question sent -> reply text at the client (retrieval + bridge file round trip; the bridge polls once a
                second, so this part is NOT what an API brain would cost)
  first_audio_s reply text -> first teacher-voice chunk at the client (TTS + A2E + relay through the server)
Retrieval alone is timed in-process (BM25 over course/).

Usage (Windows, server + voice service running, brain provider file_bridge):  .venv\\Scripts\\python tools\\measure\\latency_probe.py
Writes research/measure/results/latency.json
"""
import asyncio
import json
import statistics
import sys
import threading
import time
from pathlib import Path

import websockets
import yaml

ROOT = Path(__file__).resolve().parents[2]
QUESTIONS = ["What is ray tracing?", "What does the model matrix do?", "Why do we use homogeneous coordinates?",
             "What is a BVH?", "When is assignment 3 due?", "What will I learn in this class?"]


def auto_answer(stop, created):
    """Answer every bridge request immediately with a recorded answer of typical length."""
    done = sorted((ROOT / "bridge" / "done").glob("*.resp.json"))
    canned = [json.loads(f.read_text(encoding="utf-8")) for f in done] or [{"emotion": "neutral", "text": "Okay."}]
    req_dir, resp_dir, i = ROOT / "bridge" / "requests", ROOT / "bridge" / "responses", 0
    seen = set()
    while not stop.is_set():
        for f in req_dir.glob("*.json"):
            if f.name in seen:
                continue
            seen.add(f.name)
            created.append(f.stem)
            r = dict(canned[i % len(canned)]); i += 1
            r["handoff"] = False
            (resp_dir / f.name).write_text(json.dumps(r), encoding="utf-8")
        time.sleep(0.02)


async def probe():
    out = []
    async with websockets.connect("ws://127.0.0.1:8000/ws", max_size=None) as ws:
        hello = json.loads(await ws.recv())
        assert hello.get("voice"), "voice service not enabled"
        for q in QUESTIONS:
            t0 = time.perf_counter()
            await ws.send(json.dumps({"type": "user_text", "text": q}))
            t_reply = t_first = None
            n_chunks, audio_s = 0, 0.0
            while True:
                m = await asyncio.wait_for(ws.recv(), 120)
                now = time.perf_counter()
                if isinstance(m, bytes):
                    hl = int.from_bytes(m[4:8], "little")
                    h = json.loads(m[8:8 + hl])
                    if t_first is None:
                        t_first = now
                    n_chunks += 1
                    audio_s += h["n_samples"] / h["sr"]
                    continue
                d = json.loads(m)
                if d.get("type") == "reply":
                    t_reply = now
                elif d.get("type") == "end":
                    break
                elif d.get("type") == "voice_fallback":
                    raise SystemExit("voice service unreachable")
            out.append({"question": q, "reply_s": round(t_reply - t0, 3), "first_audio_s": round(t_first - t_reply, 3),
                        "audio_s": round(audio_s, 2), "chunks": n_chunks})
            print(out[-1], flush=True)
            await asyncio.sleep(0.5)
    return out


def main():
    sys.path.insert(0, str(ROOT))
    from server.retrieval import Index
    cfg = yaml.safe_load((ROOT / "config.yaml").read_text(encoding="utf-8"))
    idx = Index(ROOT / "course", cfg["retrieval"])
    t = time.perf_counter()
    for _ in range(50):
        for q in QUESTIONS:
            idx.search(q, cfg["retrieval"]["top_k"])
    retrieval_ms = (time.perf_counter() - t) * 1000 / (50 * len(QUESTIONS))

    stop, created = threading.Event(), []
    th = threading.Thread(target=auto_answer, args=(stop, created), daemon=True)
    th.start()
    try:
        res = asyncio.run(probe())
    finally:
        stop.set()
        time.sleep(1.5)   # let the server move the last pair, then drop the probe's records from bridge/done
        for stem in created:
            for f in (ROOT / "bridge" / "done").glob(stem + ".*"):
                f.unlink()
    fa = [r["first_audio_s"] for r in res]
    summary = {"date": time.strftime("%Y-%m-%d"), "retrieval_ms": round(retrieval_ms, 2),
               "first_audio_after_reply_s": {"median": statistics.median(fa), "max": max(fa), "min": min(fa)},
               "bridge_reply_s_median": statistics.median(r["reply_s"] for r in res),
               "note": "LLM time not included (instant stand-in); bridge polling adds ~1 s that an API brain would not.",
               "runs": res}
    out = Path(__file__).resolve().parent / "results"
    out.mkdir(parents=True, exist_ok=True)
    (out / "latency.json").write_text(json.dumps(summary, indent=1))
    print(json.dumps({k: v for k, v in summary.items() if k != "runs"}, indent=1))


if __name__ == "__main__":
    main()
