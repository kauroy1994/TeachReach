// The teacher twin's 3D head inside TeachReach office hours (loaded by TeachReach's assets/tutor/twin.js).
// Replaces the professor portrait with the LAM head and exposes window.TeachReachTwin:
//   speak(text, {emotion, onend})  the head says the text (cloned voice + face motion from the GPU voice service)
//   stop()                         stop talking
//   ask(module, question)          answer from the TeachReach passages with this server's brain -> {text, emotion,
//                                  handoff, references}
//   canAsk / active                feature flags for the TeachReach scripts
// The server side is /embed/ws in server/app.py; allowed page origins are in config.yaml (embed.allowed_origins).
const SERVER = new URL("../", import.meta.url).href.replace(/\/$/, "");

function loadScript(src) {
  return new Promise((resolve, reject) => {
    const s = document.createElement("script");
    s.src = src; s.onload = resolve; s.onerror = () => reject(new Error("could not load " + src));
    document.head.append(s);
  });
}

// Where the portrait was: a big stage (ML modules 01-03) or a small header picture (other modules).
function makeStage(img) {
  const host = img.closest(".avatar-stage");
  const box = document.createElement("div");
  box.className = "tr-twin-stage";
  if (host) {
    box.style.cssText = "position:absolute;inset:0;z-index:1;background:#22314f";
    host.append(box);
  } else {
    box.style.cssText = "width:260px;height:300px;flex:0 0 260px;border-radius:12px;overflow:hidden;background:#22314f";
    img.after(box);
  }
  img.style.setProperty("display", "none", "important");
  return box;
}

function disclose(box) {
  const note = document.createElement("div");
  note.textContent = "AI likeness and voice";
  note.style.cssText = "position:absolute;left:8px;bottom:8px;z-index:2;font:600 10px/1.4 Arial,sans-serif;" +
    "color:#fff;background:rgba(0,0,0,.45);padding:2px 7px;border-radius:9px;pointer-events:none";
  box.style.position = box.style.position || "relative";
  box.append(note);
}

export async function mount() {
  const img = document.querySelector('img[src*="professor_portrait"]');
  if (!img || !document.createElement("canvas").getContext("webgl2")) return null;

  // the course folder (courses/<course>/...) picks this course's head, voice and persona on the server
  const course = (location.pathname.match(/\/courses\/([^/]+)\//) || [])[1] || "";
  const ws = new WebSocket(SERVER.replace(/^http/, "ws") + "/embed/ws?course=" + encodeURIComponent(course));
  ws.binaryType = "arraybuffer";
  const hello = await new Promise((resolve, reject) => {
    ws.onmessage = e => resolve(JSON.parse(e.data));
    ws.onerror = () => reject(new Error("teacher twin server unreachable"));
    setTimeout(() => reject(new Error("teacher twin server timeout")), 4000);
  });
  if (!hello.avatar_asset) return null;

  await loadScript(SERVER + "/avatar.js");                  // window.Avatar (controller base class)
  const { LamAvatar } = await import(SERVER + "/avatar_lam.js");
  const box = makeStage(img);
  const av = new LamAvatar(box, SERVER + "/" + hello.avatar_asset.replace(/^\//, ""), () => {});
  await av.ready;
  disclose(box);
  av.setMode("listening");

  // Browsers start audio only after a user gesture: resume the audio output on the first click or key.
  const unlock = () => av.audio();
  document.addEventListener("pointerdown", unlock, { capture: true });
  document.addEventListener("keydown", unlock, { capture: true });

  let current = null;             // {id, onend} of the utterance being spoken
  let pendingAsk = null;          // resolve/reject of the open ask()
  const finish = () => {
    av.setEmotion("neutral"); av.setMode("listening");
    const c = current; current = null;
    if (c && c.onend) c.onend();
  };
  av.onSpeechEnd = finish;

  // Voice service down: browser voice with a flapping jaw (same stand-in as the twin's own page).
  function fallbackSpeak(text) {
    const parts = text.match(/[^.!?]+[.!?]*/g) || [text];
    av.fallbackJaw = true; av.setMode("speaking");
    const next = () => {
      const s = parts.shift();
      if (!s || !current) { av.fallbackJaw = false; av.setMouth(0); finish(); return; }
      const u = new SpeechSynthesisUtterance(s.trim()); let iv;
      u.onstart = () => { iv = setInterval(() => av.setMouth(0.25 + Math.random() * 0.75), 110); };
      u.onend = u.onerror = () => { clearInterval(iv); av.setMouth(0); av.nod(); next(); };
      speechSynthesis.speak(u);
    };
    next();
  }

  ws.onmessage = e => {
    if (e.data instanceof ArrayBuffer) { av.pushChunk(e.data); return; }
    const m = JSON.parse(e.data);
    if (m.type === "speak_start" && current && !current.id) {
      current.id = m.id; current.text = current.text || "";
      av.setEmotion(m.emotion || "neutral"); av.startUtterance(m.id);
    } else if (m.type === "end" && current && m.id === current.id) {
      av.endUtterance(m.id);
    } else if (m.type === "voice_fallback" && current && m.id === current.id) {
      fallbackSpeak(current.text);
    } else if (m.type === "answer" && pendingAsk) {
      const p = pendingAsk; pendingAsk = null; p.resolve(m);
    } else if (m.type === "answer_error" && pendingAsk) {
      const p = pendingAsk; pendingAsk = null; av.setMode("listening"); p.reject(new Error(m.message));
    } else if (m.type === "error") {
      console.error("teacher twin voice:", m.message);
    }
  };
  ws.onclose = () => { api.active = false; api.canAsk = false; if (pendingAsk) pendingAsk.reject(new Error("closed")); };

  let lastAnswer = null;          // emotion of the last ask() answer, reused when that text is spoken
  const api = {
    active: true,
    canAsk: !!hello.ask,
    speak(text, { emotion, onend } = {}) {
      text = String(text || "").replace(/\s*\[\d+\]/g, "").trim();
      if (!text || ws.readyState !== 1) return false;
      api.stop(false);
      av.audio();
      if (!emotion && lastAnswer && lastAnswer.text === text) emotion = lastAnswer.emotion;
      current = { id: null, onend, text };
      ws.send(JSON.stringify({ type: "speak", text, emotion: emotion || "neutral" }));
      av.setMode("thinking");
      return true;
    },
    stop(notify = true) {
      const c = current; current = null;
      speechSynthesis.cancel(); av.fallbackJaw = false; av.setMouth(0);
      av.stopSpeech(); av.setMode("listening");
      if (ws.readyState === 1) ws.send(JSON.stringify({ type: "stop" }));
      if (notify && c && c.onend) c.onend();
    },
    history: [],
    ask(module, question) {
      if (ws.readyState !== 1 || !api.canAsk) return Promise.reject(new Error("teacher twin unavailable"));
      if (pendingAsk) pendingAsk.reject(new Error("superseded"));
      av.setMode("thinking");
      return new Promise((resolve, reject) => {
        pendingAsk = { resolve, reject };
        ws.send(JSON.stringify({ type: "ask", text: question, module, history: api.history }));
      }).then(m => {
        api.history.push({ role: "user", content: question }, { role: "assistant", content: m.text });
        api.history.splice(0, Math.max(0, api.history.length - 12));
        lastAnswer = { text: m.text.trim(), emotion: m.emotion };
        return m;
      });
    },
    avatar: av,
  };
  window.TeachReachTwin = api;
  document.dispatchEvent(new CustomEvent("teachreach-twin-ready"));
  return api;
}
