import asyncio, json, pathlib, uuid
from urllib.parse import urlsplit
import websockets
import yaml
from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from .retrieval import Index
from .brain import Brain

ROOT = pathlib.Path(__file__).resolve().parent.parent
cfg = yaml.safe_load((ROOT / "config.yaml").read_text(encoding="utf-8"))
(ROOT / "course").mkdir(exist_ok=True)
index = Index(ROOT / "course", cfg["retrieval"])
brain = Brain(cfg, ROOT)
app = FastAPI(title="Teacher twin demo")


@app.middleware("http")
async def no_stale_cache(request, call_next):  # always revalidate (ETag) so edited JS/assets are picked up
    resp = await call_next(request)
    resp.headers.setdefault("Cache-Control", "no-cache")
    return resp

EMBED = cfg.get("embed") or {}
ORIGINS = EMBED.get("allowed_origins") or []
app.add_middleware(CORSMiddleware, allow_origins=ORIGINS, allow_methods=["GET"], allow_headers=["*"])


def teachreach_index():
    """BM25 over TeachReach's published passages (title/url/module kept for references). None if not built."""
    tr = EMBED.get("teachreach") or {}
    f = ROOT / tr.get("sources", "")
    if not tr.get("sources") or not f.is_file():
        print(f"[embed] TeachReach passages not found ({f}): run setup.bat / setup.sh (builds them). Until then the head can speak but not answer new questions.")
        return None
    docs = [{"source": d["title"], "text": d["title"] + ". " + d["text"], "title": d["title"], "url": d["url"],
             "module": d["module"]} for d in json.loads(f.read_text(encoding="utf-8"))]
    return Index(None, cfg["retrieval"], docs=docs)


tr_index = teachreach_index()
MAX_TEXT = 2000    # characters per student question
MAX_SPEAK = 6000   # characters per text the head speaks (TeachReach's longest prepared answer is ~5,100)


def page_allowed(sock: WebSocket):
    """Browser pages may connect from this server's own pages or the allowed origins; tools without an Origin may too."""
    origin = sock.headers.get("origin")
    return not origin or origin in ORIGINS or urlsplit(origin).netloc == sock.headers.get("host")


@app.get("/api/status")
def status():
    pending = [p.stem for p in (ROOT / "bridge" / "requests").glob("*.json")]
    return {"teacher": cfg["teacher"]["name"], "provider": cfg["brain"]["provider"],
            "files": index.files, "chunks": index.N, "pending_bridge_requests": pending}

@app.post("/api/reindex")
def reindex():
    index.build()
    return {"files": index.files, "chunks": index.N}

VOICE = cfg.get("voice") or {}
AVATAR = cfg.get("avatar") or {}
VOICE_NAMES = set((VOICE.get("voices") or {}).keys()) | {"default"}


def voice_name(name):
    return name if name in VOICE_NAMES else "default"


async def voice_stream(sock: WebSocket, text: str, uid: str, voice: str = "default"):
    """Relay the WSL voice service (cloned voice audio + ARKit frames) to the browser. False = not available."""
    if not VOICE.get("enabled"):
        return False
    try:
        async with websockets.connect(VOICE["url"], max_size=None, open_timeout=3) as v:
            await v.send(json.dumps({"type": "speak", "id": uid, "text": text, "voice": voice}))
            async for m in v:
                if isinstance(m, bytes):
                    await sock.send_bytes(m)
                else:
                    await sock.send_text(m)
                    if json.loads(m).get("type") in ("end", "error"):
                        break
        return True
    except (OSError, asyncio.TimeoutError, websockets.exceptions.WebSocketException) as e:
        print("voice service unavailable:", repr(e))
        return False


@app.websocket("/ws")
async def ws(sock: WebSocket):
    if not page_allowed(sock):
        await sock.close(code=1008)
        return
    await sock.accept()
    history = []
    speaking = None
    voice = voice_name(sock.query_params.get("voice", "default"))   # ?voice=<name> on the page previews another voice
    await sock.send_json({"type": "hello", "teacher": cfg["teacher"]["name"], "provider": cfg["brain"]["provider"],
                          "voice": bool(VOICE.get("enabled")), "avatar_asset": AVATAR.get("asset", "")})
    try:
        while True:
            msg = json.loads(await sock.receive_text())
            if msg.get("type") == "stop_speaking" and speaking:
                speaking.cancel()
                continue
            if msg.get("type") != "user_text":
                continue
            q = (msg.get("text") or "").strip()[:MAX_TEXT]
            if not q:
                continue
            if speaking:
                speaking.cancel()
            await sock.send_json({"type": "thinking", "provider": cfg["brain"]["provider"]})
            chunks = index.search(q, cfg["retrieval"]["top_k"])
            try:
                r = await brain.answer(q, history, chunks)
            except Exception as e:
                r = {"text": f"Sorry, I had trouble answering that. ({e})", "emotion": "apologetic",
                     "handoff": False, "sources": []}
            history += [{"role": "user", "content": q}, {"role": "assistant", "content": r["text"]}]
            history[:] = history[-12:]
            uid = uuid.uuid4().hex[:8]
            await sock.send_json({"type": "reply", "id": uid, **r})

            async def speak(text=r["text"], uid=uid):
                if not await voice_stream(sock, text, uid, voice):
                    await sock.send_json({"type": "voice_fallback", "id": uid})
            speaking = asyncio.create_task(speak())
    except WebSocketDisconnect:
        if speaking:
            speaking.cancel()

@app.websocket("/embed/ws")
async def embed_ws(sock: WebSocket):
    """The 3D head inside another site's page (TeachReach office hours). ?course=<TeachReach course folder> picks the
    head, voice and persona from config.yaml embed.teachreach.courses.
    client -> {"type": "speak", "text", "emotion"?}            the head says this text (cloned voice + face motion)
           -> {"type": "ask", "text", "module", "history": []} answer from the TeachReach passages with our brain
           -> {"type": "stop"}
    server -> {"type": "speak_start", "id"} + binary chunks (as /ws) + {"type": "end"} | {"type": "voice_fallback", "id"}
           -> {"type": "answer", "text", "emotion", "handoff", "references": [{"title", "url", "quote"}]}"""
    if sock.headers.get("origin") not in ORIGINS:
        await sock.close(code=1008)
        return
    await sock.accept()
    tr = EMBED.get("teachreach") or {}
    course = (tr.get("courses") or {}).get(sock.query_params.get("course", "")) or {}   # per-course head/voice/persona
    voice = voice_name(course.get("voice", "default"))
    teacher = {**(tr.get("teacher") or {}), **(course.get("teacher") or {})}
    speaking = None
    await sock.send_json({"type": "hello", "voice": bool(VOICE.get("enabled")),
                          "avatar_asset": course.get("avatar") or AVATAR.get("asset", ""),
                          "ask": tr_index is not None, "provider": cfg["brain"]["provider"]})
    try:
        while True:
            msg = json.loads(await sock.receive_text())
            kind = msg.get("type")
            if kind in ("stop", "speak") and speaking:
                speaking.cancel()
                speaking = None
            if kind == "speak":
                text = (msg.get("text") or "").strip()[:MAX_SPEAK]
                if not text:
                    continue
                uid = uuid.uuid4().hex[:8]
                await sock.send_json({"type": "speak_start", "id": uid, "emotion": msg.get("emotion", "neutral")})

                async def speak(text=text, uid=uid):
                    if not await voice_stream(sock, text, uid, voice):
                        await sock.send_json({"type": "voice_fallback", "id": uid})
                speaking = asyncio.create_task(speak())
            elif kind == "ask":
                q = (msg.get("text") or "").strip()[:MAX_TEXT]
                if not q or tr_index is None:
                    await sock.send_json({"type": "answer_error", "message": "no TeachReach passages on the server"})
                    continue
                module = msg.get("module", "")
                boost = float(tr.get("module_boost", 1.5))
                chunks = tr_index.search(q, cfg["retrieval"]["top_k"],
                                         boost=lambda c: boost if c["extra"].get("module") == module else 1)
                history = [{"role": h["role"], "content": str(h["content"])[:2000]} for h in (msg.get("history") or [])
                           if h.get("role") in ("user", "assistant")][-12:]
                try:
                    r = await brain.answer(q, history, chunks, teacher=teacher)
                except Exception as e:
                    await sock.send_json({"type": "answer_error", "message": repr(e)})
                    continue
                refs = [{"title": c["title"], "url": c["url"], "quote": c["text"][:600]} for c in chunks]
                await sock.send_json({"type": "answer", **{k: r[k] for k in ("text", "emotion", "handoff")},
                                      "references": refs})
    except WebSocketDisconnect:
        if speaking:
            speaking.cancel()


app.mount("/", StaticFiles(directory=ROOT / "web", html=True), name="web")
