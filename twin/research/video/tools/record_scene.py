"""Record one screencast scene of a local page with headless Edge (real GPU) over the DevTools protocol.

Usage: .venv\\Scripts\\python.exe tools\\video\\record_scene.py <scene.json> <out_dir> [--port 9351]

The scene file: {"url": ..., "settle": 20, "steps": [[action, ...args], ...]}. Actions:
  wait s                       hold
  scroll sel [offset_px] [s]   smooth-scroll so sel's top sits offset_px below the viewport top
  scrollby px [s]              smooth-scroll by px
  move sel [s]                 glide the drawn pointer to sel's centre
  click sel                    move + real mouse click (with a click ripple)
  ring sel s [label]           draw a highlight ring (and optional caption) around sel for s seconds
  unring                       remove highlight rings
  drag sel to_value s          drag a range input to to_value over s seconds (real mouse drag)
  type sel text [s]            focus sel and type text over s seconds
  goto url [settle]            navigate (recording keeps running)
  eval js                      run JavaScript
  mark name                    note the time (written to marks.json)
Selectors: CSS, or "text:<css>:<substring>" for the first <css> element whose text contains substring.

Output: frames/*.jpg + frames.txt (ffmpeg concat list at the real frame times), audio.wav (everything the page
played through Web Audio, at the real times, cut where the page stopped it), marks.json.
"""
import pathlib
import argparse
import asyncio
import base64
import json
import os
import struct
import subprocess
import tempfile
import time
import urllib.request
import wave

import websockets

EDGE = r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"
W, H, DPR = 1440, 810, 4 / 3          # CSS viewport; frames come out 1920x1080

# Runs in every document before its own scripts: logs Web Audio buffers (with wall-clock start/stop) and
# provides the pointer, ring and lookup helpers.
INJECT = r"""
(() => {
  window.__audioLog = [];
  const P = AudioBufferSourceNode.prototype, start0 = P.start, stop0 = P.stop;
  P.start = function (when = 0, offset = 0, dur) {
    try {
      const ctx = this.context, b = this.buffer;
      if (b) {
        const ch = b.getChannelData(0), i16 = new Int16Array(ch.length);
        for (let i = 0; i < ch.length; i++) i16[i] = Math.max(-32768, Math.min(32767, Math.round(ch[i] * 32767)));
        let s = ""; const u8 = new Uint8Array(i16.buffer);
        for (let i = 0; i < u8.length; i += 0x8000) s += String.fromCharCode.apply(null, u8.subarray(i, i + 0x8000));
        this.__rec = { t: Date.now() / 1000 + Math.max(0, when - ctx.currentTime), sr: b.sampleRate, pcm: btoa(s), stop: null };
        window.__audioLog.push(this.__rec);
      }
    } catch (e) { console.warn("audio log", e); }
    return start0.apply(this, arguments);
  };
  P.stop = function (when = 0) {
    if (this.__rec && this.__rec.stop == null) {
      const ctx = this.context;
      this.__rec.stop = Date.now() / 1000 + Math.max(0, (when || 0) - ctx.currentTime);
    }
    return stop0.apply(this, arguments);
  };
  window.__q = sel => {
    if (sel.startsWith("text:")) {
      const rest = sel.slice(5), k = rest.indexOf(":"), css = rest.slice(0, k), sub = rest.slice(k + 1);
      return [...document.querySelectorAll(css)].find(e => e.offsetParent !== null && e.textContent.includes(sub)) ||
             [...document.querySelectorAll(css)].find(e => e.textContent.includes(sub));
    }
    return document.querySelector(sel);
  };
  const ensure = () => {
    if (document.getElementById("__ptr")) return;
    const p = document.createElement("div"); p.id = "__ptr";
    p.innerHTML = '<svg width="30" height="30" viewBox="0 0 24 24"><path d="M3 2 L3 19 L7.5 14.8 L10.6 21.5 L13.4 20.2 L10.4 13.7 L16.5 13.7 Z" fill="#111" stroke="#fff" stroke-width="1.6" stroke-linejoin="round"/></svg>';
    p.style.cssText = "position:fixed;left:0;top:0;z-index:2147483647;pointer-events:none;transform:translate(" + (window.__px||720) + "px," + (window.__py||560) + "px);filter:drop-shadow(0 2px 3px rgba(0,0,0,.35))";
    document.documentElement.append(p);
  };
  // The avatar's face is never covered: a pointer target on the head moves to just right of it.
  window.__faceRect = () => {
    const s = document.querySelector(".tr-twin-stage") || document.querySelector('img[src*="professor_portrait"]');
    if (!s || !s.offsetParent) return null;
    const b = s.getBoundingClientRect();
    return b.width > 0 && b.bottom > 0 && b.top < innerHeight ? b : null;
  };
  window.__avoidFace = (x, y) => {
    const b = window.__faceRect(), m = 14;
    if (b && x > b.left - m && x < b.right + m && y > b.top - m && y < b.bottom + m) return [b.right + 26, Math.min(Math.max(y, b.top + 30), b.bottom - 30)];
    return [x, y];
  };
  window.__ptr = (x, y, ms) => {
    [x, y] = window.__avoidFace(x, y);
    ensure(); const p = document.getElementById("__ptr");
    p.style.transition = ms ? "transform " + ms + "ms cubic-bezier(.45,.05,.25,1)" : "none";
    p.style.transform = "translate(" + (x - 4) + "px," + (y - 3) + "px)";
    window.__px = x; window.__py = y;
  };
  window.__ripple = (x, y) => {
    const r = document.createElement("div");
    r.style.cssText = "position:fixed;z-index:2147483646;pointer-events:none;left:" + (x - 22) + "px;top:" + (y - 22) +
      "px;width:44px;height:44px;border-radius:50%;border:3px solid rgba(214,40,57,.9);transform:scale(.3);opacity:1;transition:transform .45s ease-out,opacity .45s ease-out";
    document.documentElement.append(r);
    requestAnimationFrame(() => requestAnimationFrame(() => { r.style.transform = "scale(1.4)"; r.style.opacity = "0"; }));
    setTimeout(() => r.remove(), 700);
  };
  window.__ring = (sel, label) => {
    const e = window.__q(sel); if (!e) return "missing " + sel;
    const b = e.getBoundingClientRect(), pad = 8, r = document.createElement("div");
    r.className = "__ring";
    r.style.cssText = "position:fixed;z-index:2147483645;pointer-events:none;border:4px solid #f2b705;border-radius:14px;" +
      "box-shadow:0 0 18px rgba(242,183,5,.8);opacity:0;transition:opacity .35s;" +
      "left:" + (b.left - pad) + "px;top:" + (b.top - pad) + "px;width:" + (b.width + 2 * pad) + "px;height:" + (b.height + 2 * pad) + "px";
    if (label) {
      const t = document.createElement("div"); t.textContent = label;
      const below = b.bottom + 60 < innerHeight;
      t.style.cssText = "position:absolute;left:-4px;" + (below ? "top:calc(100% + 10px)" : "bottom:calc(100% + 10px)") +
        ";background:#f2b705;color:#111;font:700 17px/1.3 Arial,sans-serif;padding:6px 12px;border-radius:8px;white-space:nowrap";
      r.append(t);
    }
    document.documentElement.append(r);
    // shade the page around the ring, with holes for the ring and for the avatar (its face is never dimmed)
    const W = innerWidth, H = innerHeight, holes = [[b.left - pad, b.top - pad, b.width + 2 * pad, b.height + 2 * pad]];
    const f = window.__faceRect();
    if (f) holes.push([f.left, f.top, f.width, f.height]);
    const d = "M0 0H" + W + "V" + H + "H0Z" + holes.map(([x, y, w, h]) => "M" + x + " " + y + "h" + w + "v" + h + "h" + (-w) + "Z").join("");
    const sh = document.createElementNS("http://www.w3.org/2000/svg", "svg");
    sh.setAttribute("class", "__ring"); sh.setAttribute("width", W); sh.setAttribute("height", H);
    sh.style.cssText = "position:fixed;left:0;top:0;z-index:2147483644;pointer-events:none;opacity:0;transition:opacity .35s";
    sh.innerHTML = '<path fill-rule="evenodd" fill="rgba(10,15,30,.28)" d="' + d + '"/>';
    document.documentElement.append(sh);
    requestAnimationFrame(() => requestAnimationFrame(() => { r.style.opacity = "1"; sh.style.opacity = "1"; }));
    return "ok";
  };
  window.__unring = () => document.querySelectorAll(".__ring").forEach(r => { r.style.opacity = "0"; setTimeout(() => r.remove(), 400); });
  document.addEventListener("DOMContentLoaded", ensure);
})();
"""


class Cdp:
    def __init__(self, ws):
        self.ws, self.n, self.waiters, self.frames = ws, 0, {}, []
        self.frame_dir = None

    async def pump(self):
        async for raw in self.ws:
            m = json.loads(raw)
            if "id" in m and m["id"] in self.waiters:
                self.waiters.pop(m["id"]).set_result(m)
            elif m.get("method") == "Page.screencastFrame":
                p = m["params"]
                asyncio.ensure_future(self.send("Page.screencastFrameAck", sessionId=p["sessionId"], wait=False))
                if self.frame_dir:
                    i = len(self.frames)
                    path = os.path.join(self.frame_dir, f"{i:06d}.jpg")
                    with open(path, "wb") as f:
                        f.write(base64.b64decode(p["data"]))
                    self.frames.append((p["metadata"]["timestamp"], os.path.basename(path)))

    async def send(self, method, wait=True, **params):
        self.n += 1
        i = self.n
        fut = asyncio.get_event_loop().create_future()
        self.waiters[i] = fut
        await self.ws.send(json.dumps({"id": i, "method": method, "params": params}))
        if not wait:
            return None
        m = await fut
        if "error" in m:
            raise RuntimeError(f"{method}: {m['error']}")
        return m.get("result", {})

    async def js(self, expr):
        r = await self.send("Runtime.evaluate", expression=expr, returnByValue=True, awaitPromise=True)
        if "exceptionDetails" in r:
            raise RuntimeError(f"JS error in {expr[:80]}: {r['exceptionDetails']}")
        return r.get("result", {}).get("value")


async def center(c, sel):
    v = await c.js(f"(() => {{ const e = window.__q({json.dumps(sel)}); if (!e) return null; const b = e.getBoundingClientRect();"
                   f" return [b.left + b.width / 2, b.top + b.height / 2, b.left, b.width]; }})()")
    if v is None:
        raise RuntimeError("no element for " + sel)
    return v


async def glide(c, x, y, secs):
    await c.js(f"window.__ptr({x}, {y}, {int(secs * 1000)})")
    steps = max(1, int(secs * 30))
    await asyncio.sleep(secs)
    await c.send("Input.dispatchMouseEvent", type="mouseMoved", x=x, y=y)


async def run_steps(c, steps, t0, marks):
    for st in steps:
        a, args = st[0], st[1:]
        print(f"{time.time() - t0:6.2f}s", a, *[str(x)[:50] for x in args], flush=True)
        if a == "wait":
            await asyncio.sleep(args[0])
        elif a == "scroll":
            sel, off = args[0], (args[1] if len(args) > 1 else 90)
            secs = args[2] if len(args) > 2 else 1.2
            await c.js(f"(() => {{ const e = window.__q({json.dumps(sel)}); const y = e.getBoundingClientRect().top + scrollY - {off};"
                       f" window.scrollTo({{top: y, behavior: 'smooth'}}); }})()")
            await asyncio.sleep(secs)
        elif a == "scrollby":
            await c.js(f"window.scrollBy({{top: {args[0]}, behavior: 'smooth'}})")
            await asyncio.sleep(args[1] if len(args) > 1 else 1.2)
        elif a == "move":
            x, y, *_ = await center(c, args[0])
            await glide(c, x, y, args[1] if len(args) > 1 else 0.8)
        elif a == "click":
            x, y, *_ = await center(c, args[0])
            await glide(c, x, y, args[1] if len(args) > 1 else 0.8)
            await c.js(f"window.__ripple({x}, {y})")
            await c.send("Input.dispatchMouseEvent", type="mousePressed", x=x, y=y, button="left", clickCount=1)
            await asyncio.sleep(0.08)
            await c.send("Input.dispatchMouseEvent", type="mouseReleased", x=x, y=y, button="left", clickCount=1)
            await asyncio.sleep(0.25)
        elif a == "ring":
            print("   ring:", await c.js(f"window.__ring({json.dumps(args[0])}, {json.dumps(args[2] if len(args) > 2 else '')})"))
            await asyncio.sleep(args[1])
        elif a == "unring":
            await c.js("window.__unring()")
            await asyncio.sleep(0.4)
        elif a == "drag":
            sel, to, secs = args
            info = await c.js(f"(() => {{ const e = window.__q({json.dumps(sel)}); const b = e.getBoundingClientRect();"
                              f" return [+e.min, +e.max, +e.value, b.left, b.width, b.top + b.height / 2]; }})()")
            lo, hi, v0, left, width, y = info
            thumb = 16
            xof = lambda v: left + thumb / 2 + (width - thumb) * (v - lo) / (hi - lo)
            x0 = xof(v0)
            await glide(c, x0, y, 0.8)
            await c.js(f"window.__ripple({x0}, {y})")
            await c.send("Input.dispatchMouseEvent", type="mousePressed", x=x0, y=y, button="left", clickCount=1)
            n = max(2, int(secs * 30))
            for i in range(1, n + 1):
                f = i / n
                f = f * f * (3 - 2 * f)
                x = x0 + (xof(to) - x0) * f
                await c.js(f"window.__ptr({x}, {y}, 0)")
                await c.send("Input.dispatchMouseEvent", type="mouseMoved", x=x, y=y, button="left", buttons=1)
                await asyncio.sleep(secs / n)
            await c.send("Input.dispatchMouseEvent", type="mouseReleased", x=xof(to), y=y, button="left", clickCount=1)
        elif a == "type":
            sel, text = args[0], args[1]
            secs = args[2] if len(args) > 2 else len(text) * 0.06
            await c.js(f"window.__q({json.dumps(sel)}).focus()")
            for ch in text:
                await c.send("Input.insertText", text=ch)
                await asyncio.sleep(secs / max(1, len(text)))
        elif a == "goto":
            await c.send("Page.navigate", url=args[0])
            await asyncio.sleep(args[1] if len(args) > 1 else 3)
        elif a == "eval":
            print("   eval:", str(await c.js(args[0]))[:300])
        elif a == "waitaudio":           # wait for the page to start playing sound, then hold args[0] seconds
            for _ in range(300):
                if await c.js("(window.__audioLog || []).length"):
                    break
                await asyncio.sleep(0.05)
            marks["audio_start"] = round(time.time() - t0, 3)
            await asyncio.sleep(args[0])
        elif a == "mark":
            marks[args[0]] = round(time.time() - t0, 3)
        else:
            raise ValueError("unknown action " + a)


def write_audio(log, t0, t1, path, sr=24000):
    n = int((t1 - t0) * sr) + 1
    mix = [0] * n
    for r in log:
        pcm = base64.b64decode(r["pcm"])
        samples = struct.unpack(f"<{len(pcm) // 2}h", pcm)
        if r["sr"] != sr:             # nearest-neighbour resample (voice service is 24 kHz already)
            k = r["sr"] / sr
            samples = [samples[int(i * k)] for i in range(int(len(samples) / k))]
        start = int((r["t"] - t0) * sr)
        end = len(samples) if r["stop"] is None else max(0, int((r["stop"] - r["t"]) * sr))
        for i, s in enumerate(samples[:end]):
            j = start + i
            if 0 <= j < n:
                mix[j] += s
    with wave.open(path, "wb") as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(sr)
        w.writeframes(struct.pack(f"<{n}h", *[max(-32768, min(32767, v)) for v in mix]))
    return sum(1 for _ in log)


async def record(scene, out, port):
    os.makedirs(os.path.join(out, "frames"), exist_ok=True)
    for f in os.listdir(os.path.join(out, "frames")):
        os.remove(os.path.join(out, "frames", f))
    prof = tempfile.mkdtemp(prefix="edgerec_")
    p = subprocess.Popen([EDGE, "--headless=new", f"--remote-debugging-port={port}", f"--user-data-dir={prof}",
                          "--no-first-run", "--no-default-browser-check", "--disable-sync", "--ignore-gpu-blocklist",
                          "--hide-scrollbars", "--mute-audio", f"--window-size={W},{H}",
                          "--autoplay-policy=no-user-gesture-required", "about:blank"],
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        for _ in range(50):
            try:
                tabs = json.load(urllib.request.urlopen(f"http://127.0.0.1:{port}/json"))
                page = next(t for t in tabs if t.get("type") == "page")
                break
            except Exception:
                time.sleep(0.3)
        async with websockets.connect(page["webSocketDebuggerUrl"], max_size=200_000_000) as ws:
            c = Cdp(ws)
            pump = asyncio.ensure_future(c.pump())
            await c.send("Page.enable")
            await c.send("Runtime.enable")
            await c.send("Emulation.setDeviceMetricsOverride", width=W, height=H, deviceScaleFactor=DPR, mobile=False)
            await c.send("Page.addScriptToEvaluateOnNewDocument", source=INJECT)
            if scene.get("twin_course"):      # show another course's head/voice (rewrites the twin socket URL)
                await c.send("Page.addScriptToEvaluateOnNewDocument", source=(
                    "(() => { const WS = window.WebSocket; window.WebSocket = function (u, p) {"
                    f" u = String(u).replace(/course=[^&]*/, 'course={scene['twin_course']}'); return new WS(u, p); }};"
                    " window.WebSocket.prototype = WS.prototype; Object.assign(window.WebSocket, WS); })();"))
            if scene.get("relabel"):          # [[from, to], ...] text swaps kept applied while the page changes
                pairs = json.dumps(scene["relabel"])
                await c.send("Page.addScriptToEvaluateOnNewDocument", source=(
                    f"(() => {{ const P = {pairs}; const fix = () => {{ const w = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);"
                    " let n; while ((n = w.nextNode())) { let t = n.nodeValue, t0 = t; for (const [a, b] of P) t = t.split(a).join(b);"
                    " if (t !== t0) n.nodeValue = t; } };"
                    " document.addEventListener('DOMContentLoaded', () => { fix(); new MutationObserver(fix).observe(document.body,"
                    " {childList: true, subtree: true, characterData: true}); }); })();"))
            for js in scene.get("inject", []):
                await c.send("Page.addScriptToEvaluateOnNewDocument", source=js)
            await c.send("Page.navigate", url=scene["url"])
            await asyncio.sleep(scene.get("settle", 15))
            marks = {}
            await run_steps(c, scene.get("pre", []), time.time(), marks)   # before recording starts
            await c.js("window.__ptr(window.__px || 900, window.__py || 620, 0)")
            c.frame_dir = os.path.join(out, "frames")
            await c.send("Page.startScreencast", format="jpeg", quality=92, maxWidth=1920, maxHeight=1080, everyNthFrame=1)
            await asyncio.sleep(0.5)
            t0 = time.time()
            marks = {}
            await run_steps(c, scene["steps"], t0, marks)
            t1 = time.time()
            await c.send("Page.stopScreencast")
            log = await c.js("(window.__audioLog || []).map(r => ({t: r.t, sr: r.sr, pcm: r.pcm, stop: r.stop}))") or []
            # audio logged on earlier documents of a goto is lost with them; scenes with sound stay on one page
            pump.cancel()
        before = [(ts, name) for ts, name in c.frames if ts < t0 - 0.05]
        frames = [(ts, name) for ts, name in c.frames if ts >= t0 - 0.05]
        if before and (not frames or frames[0][0] > t0 + 0.02):   # unchanged page: its last frame starts the clip
            frames.insert(0, (t0, before[-1][1]))
        if not frames:
            raise RuntimeError("no frames recorded")
        with open(os.path.join(out, "frames.txt"), "w") as f:
            for (ts, name), nxt in zip(frames, frames[1:] + [(t1, None)]):
                f.write(f"file 'frames/{name}'\nduration {max(0.001, nxt[0] - ts):.4f}\n")
            f.write(f"file 'frames/{frames[-1][1]}'\n")
        first = frames[0][0]
        n_audio = write_audio(log, first, t1, os.path.join(out, "audio.wav"))
        marks = {k: round(v - (first - t0), 3) for k, v in marks.items()}
        json.dump({"duration": round(t1 - first, 3), "frames": len(frames), "audio_buffers": n_audio, "marks": marks},
                  open(os.path.join(out, "marks.json"), "w"), indent=1)
        print(f"recorded {len(frames)} frames over {t1 - first:.1f}s ({len(frames) / (t1 - first):.1f} fps), "
              f"{n_audio} audio buffers -> {out}")
    finally:
        p.terminate()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("scene")
    ap.add_argument("out")
    ap.add_argument("--port", type=int, default=9351)
    a = ap.parse_args()
    scene = json.load(open(a.scene, encoding="utf-8"))
    if "://" not in scene["url"]:   # a relative url is a local file, relative to the scene file's folder
        scene["url"] = pathlib.Path(os.path.dirname(os.path.abspath(a.scene)), scene["url"]).resolve().as_uri()
    asyncio.run(record(scene, a.out, a.port))


if __name__ == "__main__":
    main()
