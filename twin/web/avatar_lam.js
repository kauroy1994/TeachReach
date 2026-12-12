// LAM Gaussian head avatar (phase 2 step 5). Replaces the placeholder drawing but keeps avatar.js's controller and
// its state fields (jaw, smile, brow, gazeX/gazeY, yaw, pitch, roll, blink).
//   face per frame = Audio2Expression ARKit frames (lips/jaw/blinks, synced to the teacher-voice audio)
//                  + emotion overlay (smile, brow) + blinks at human rates from the controller.
// Eye contact: the eyes keep the photo's gaze and the camera sits at eye height in front (see EYE_GAZE_GAIN).
// Head/body motion, including glances away while thinking, comes from the renderer's animation.glb (chat state).
// yaw/pitch/roll are computed by the controller but not applied (the renderer has no head-pose API).
import * as GS from "./vendor/lam-renderer/gaussian-splat-renderer-for-lam.module.js";
import { MouthLayer } from "./mouth_layer.js";

// ARKit-52 order of LAM Audio2Expression output (models/utils.py ARKitBlendShape)
const ARKIT = ["browDownLeft", "browDownRight", "browInnerUp", "browOuterUpLeft", "browOuterUpRight", "cheekPuff",
  "cheekSquintLeft", "cheekSquintRight", "eyeBlinkLeft", "eyeBlinkRight", "eyeLookDownLeft", "eyeLookDownRight",
  "eyeLookInLeft", "eyeLookInRight", "eyeLookOutLeft", "eyeLookOutRight", "eyeLookUpLeft", "eyeLookUpRight",
  "eyeSquintLeft", "eyeSquintRight", "eyeWideLeft", "eyeWideRight", "jawForward", "jawLeft", "jawOpen", "jawRight",
  "mouthClose", "mouthDimpleLeft", "mouthDimpleRight", "mouthFrownLeft", "mouthFrownRight", "mouthFunnel", "mouthLeft",
  "mouthLowerDownLeft", "mouthLowerDownRight", "mouthPressLeft", "mouthPressRight", "mouthPucker", "mouthRight",
  "mouthRollLower", "mouthRollUpper", "mouthShrugLower", "mouthShrugUpper", "mouthSmileLeft", "mouthSmileRight",
  "mouthStretchLeft", "mouthStretchRight", "mouthUpperUpLeft", "mouthUpperUpRight", "noseSneerLeft", "noseSneerRight",
  "tongueOut"];
const CHAT_STATE ={ idle: "Idle", listening: "Listening", thinking: "Thinking", speaking: "Responding" };
// Camera at the teacher's eye height, straight in front: the photo's own eye contact then meets the viewer.
// (Eye centre in the template is y 1.692, z 0.07; renderer default 0, 1.8, 1 looked down from above.)
const CAMERA = [0, 1.692, 0.47], CAMERA_LOOK_AT = [0, 1.655, 0];
// Eye blendshape gaze. On a one-photo LAM head, eyeLook* slides the whole eye region (iris + lids + skin) instead of
// rotating the iris, which looks uncanny. 0 = eyes keep the photo's gaze (default); ?gaze=1 in the URL turns it on.
// Head turns on the neck: splats above y=1.57 follow the head bone, below 1.45 (shoulders/torso) stay still, blended
// through the neck. Needs the patched renderer (tools/web/patch_lam_renderer.py); upstream turns the whole bust.
const NECK_BLEND = [1.45, 1.57];
// Body fade: the one-photo shoulders/chest are smeared, so only the head, hair and neck are kept. Oval around the head
// (bind space: centre x, y, radius x, y); splats fade out between 1.0 and 1.3 oval radii (below the centre only).
// ?bodyfade=0 turns it off; ?bodyfade=cx,cy,rx,ry tries another oval.
const BODY_FADE = (() => {
  const q = new URLSearchParams(location.search).get("bodyfade");
  if (q === "0") return null;
  const v = (q || "").split(",").map(Number);
  return v.length === 4 && v.every(Number.isFinite) ? v : [0, 1.66, 0.115, 0.165];
})();
const EYE_GAZE_GAIN =+(new URLSearchParams(location.search).get("gaze") || 0);
const MOUTH_GAIN = 1.0;
const CLOSEUP = /[?&]closeup=1(&|$)/.test(location.search);
const JAW_TEST = +(new URLSearchParams(location.search).get("jawtest") || 0);
const MOUTH_KEYS = /^(jaw|mouth)/;
// A2E eye channels are dropped: eyeLook/Wide/Squint are ~0 anyway, and its random blinks come ~40/min (too many).
const A2E_EYE_KEYS = /^eye/;
const BLINK_EVERY_S = { speaking: [2.2, 4.5], other: [3, 6.5] };   // ~15-20/min speaking, ~12/min otherwise
// Blink: eyeBlink* moves a skin "curtain" down over the eye (tools/lam/patch_skin_blink.py); eyeWide* is repurposed
// as an on/off switch that removes the iris/lash splats once the curtain covers this much of the eye.
const BLINK_HIDE_AT = 0.5;
// Eye rotation (deg) at blendshape weight 1, from the template's max displacement on a ~1.25 cm eyeball:
// eyeLookOut 0.54 cm, In 0.27, Up 0.53, Down 0.32 (measured from skin.glb, 4 Dec 2026).
const EYE_RANGE = { out: 25.6, in: 12.5, up: 25.0, down: 14.8 };
// Gaze behaviour: share of time holding eye contact, glance size (deg) and length (ms) per mode.
const GAZE = {
  listening: { contact: 0.95, yaw: [3, 6],  pitch: [-2, 1], ms: [300, 600] },
  speaking:  { contact: 0.8,  yaw: [4, 9],  pitch: [-4, 2], ms: [350, 800] },
  thinking:  { contact: 0.15, yaw: [6, 12], pitch: [6, 11], ms: [900, 1800] },   // up and to the side
  idle:      { contact: 0.9,  yaw: [3, 7],  pitch: [-3, 1], ms: [400, 900] },
};
const clamp01 = v => (v < 0 ? 0 : v > 1 ? 1 : v);
const rnd = (a, b) => a + Math.random() * (b - a);
const DEG = 180 / Math.PI;

export class LamAvatar extends window.Avatar {
  constructor(container, assetUrl, onStatus = () => {}) {
    super(null);
    this.names = ARKIT; this.chunks = []; this.ctx = null; this.nextTime = 0; this.sources = [];
    this.streamEnded = true; this.uid = null; this.onSpeechEnd = null; this.fallbackJaw = false;
    // gaze: offset from "look at the camera" (deg), its target, glance timing, micro-saccades, blink phase
    this.off = { yaw: 0, pitch: 0 }; this.offT = { yaw: 0, pitch: 0 };
    this.glanceUntil = 0; this.nextDecision = 0; this.nextMicro = 0; this.blinkStart = -1; this.nextIdleBlink = 2;
    this.gazeDebug = {};
    this.ready = GS.GaussianSplatRenderer.getInstance(container, assetUrl, {
      getChatState: () => CHAT_STATE[this.mode] || "Idle",
      getExpressionData: () => this.expression(),
      backgroundColor: "0x22314f",
      downloadProgress: p => onStatus(`loading head ${(p * 100) | 0}%`),
      loadProgress: p => p >= 1 && onStatus("head loaded"),
    }).then(r => {
      if (!r) throw new Error("LAM renderer failed to start (WebGL2 needed)");
      this.renderer = r;
      const cam = r.getCamera(); cam.position.set(...CAMERA); cam.lookAt(...CAMERA_LOOK_AT); cam.updateMatrixWorld();
      this.cam = cam;
      const sk = r.viewer.skinModel && r.viewer.skinModel.skeleton;
      if (sk) {   // head + eye bones (the clips move the head; we counter-rotate the eyes to keep eye contact)
        const idx = n => sk.bones.findIndex(b => b.name === n);
        const hi = idx("head");
        if (hi >= 0 && idx("lEye") >= 0 && idx("rEye") >= 0) {
          const bindQ = sk.bones[hi].quaternion.clone(), p = cam.position.clone(), sc = cam.position.clone();
          sk.boneInverses[hi].clone().invert().decompose(p, bindQ, sc);
          this.bones = { head: sk.bones[hi], l: sk.bones[idx("lEye")], r: sk.bones[idx("rEye")], bindQInv: bindQ.invert(),
                         v1: cam.position.clone(), v2: cam.position.clone(), q: bindQ.clone() };
        }
        // teeth + mouth interior (web/mouth_layer.js; ?teeth=0 turns it off)
        if (hi >= 0 && GS.THREE_LITE) {
          try { this.mouth = new MouthLayer(GS.THREE_LITE, r.viewer, r.viewer.skinModel, hi); }
          catch (e) { console.warn("mouth layer off:", e); }
        }
      }
      return fetch(assetUrl.replace(/\.zip(\?.*)?$/, ".json")).then(x => (x.ok ? x.json() : {})).catch(() => ({}));
    }).then(meta => {
      // eye contact calibration: average the eyes->camera direction over the idle animation, then move the camera
      // onto the photo's gaze direction (where the teacher was looking when the photo was taken)
      const target = (meta && meta.photo_gaze_deg) || { pitch: 0, yaw: 0 };
      // per-head body fade: "body_fade": false in <head>.json keeps a clean body (e.g. a merged one) unfaded
      if (meta && meta.body_fade === false && !new URLSearchParams(location.search).get("bodyfade")) {
        this.noBodyFade = true;
        const u = this.renderer && this.renderer.viewer.splatMesh && this.renderer.viewer.splatMesh.material &&
                  this.renderer.viewer.splatMesh.material.uniforms;
        if (u && u.bodyFadeHigh) u.bodyFadeHigh.value = 0;   // in case the fade was already set
      }
      this.calib = { target, pass: 0, n: 0, yaw: 0, pitch: 0, startAt: performance.now() + 800 };
      if (CLOSEUP) {   // ?closeup=1 : camera close on the mouth, no eye-contact calibration (to check the teeth layer)
        this.calib.pass = 9;
      }
      return this.renderer;
    });
  }
  calibrate(c) {
    const k = this.calib;
    if (!k || k.pass >= 2 || !this.bones || performance.now() < k.startAt) return;
    k.yaw += c.yaw; k.pitch += c.pitch;
    if (++k.n < 60) return;                                     // ~2 s of frames
    const my = k.yaw / k.n, mp = k.pitch / k.n, b = this.bones, cam = this.cam;
    b.l.getWorldPosition(b.v1); b.r.getWorldPosition(b.v2);
    const eyes = b.v1.clone().add(b.v2).multiplyScalar(0.5);
    const dist = Math.hypot(cam.position.z - eyes.z, cam.position.x - eyes.x);
    const t = Math.PI / 180;
    cam.position.y += dist * (Math.tan(k.target.pitch * t) - Math.tan(mp * t));
    cam.position.x += dist * (Math.tan(k.target.yaw * t) - Math.tan(my * t));
    cam.lookAt(...CAMERA_LOOK_AT); cam.updateMatrixWorld();
    k.result = { measuredYaw: +my.toFixed(2), measuredPitch: +mp.toFixed(2), camera: cam.position.toArray().map(v => +v.toFixed(3)) };
    k.pass++; k.n = 0; k.yaw = 0; k.pitch = 0; k.startAt = performance.now() + 300;
  }

  // ---- teacher-voice playback (chunks from the voice service) ----
  // If the audio device changes or fails (a screen recorder starting, headset switching mode), Chrome moves the
  // AudioContext to a silent fallback output and its clock keeps running: speech plays to nowhere. Mark it stale and
  // build a fresh context (on the current default device) at the next utterance.
  audio() {
    if (!this.ctx) {
      const ctx = new (window.AudioContext || window.webkitAudioContext)();
      ctx.onerror = () => { console.warn("audio device error: output will be rebuilt"); this.audioStale = true; };
      if (!this.deviceWatch && navigator.mediaDevices) {
        this.deviceWatch = true;
        navigator.mediaDevices.addEventListener("devicechange", () => { this.audioStale = true; });
      }
      this.ctx = ctx; this.audioStale = false; this.nextTime = 0;
    }
    if (this.ctx.state === "suspended") this.ctx.resume();
    return this.ctx;
  }
  startUtterance(uid) {
    this.stopSpeech(); this.uid = uid; this.streamEnded = false;
    if (this.audioStale && this.ctx) { this.ctx.close().catch(() => {}); this.ctx = null; }
  }
  pushChunk(buf) {            // buf: ArrayBuffer "TTSC" + u32 hdrLen + JSON + int16 PCM + float32 [n, 52]
    const dv = new DataView(buf), hl = dv.getUint32(4, true);
    const h = JSON.parse(new TextDecoder().decode(new Uint8Array(buf, 8, hl)));
    if (h.id !== this.uid) return;
    const ctx = this.audio(), off = 8 + hl;
    const pcm = new Int16Array(buf.slice(off, off + h.n_samples * 2));
    const frames = new Float32Array(buf.slice(off + h.n_samples * 2, off + h.n_samples * 2 + h.n_frames * 52 * 4));
    const ab = ctx.createBuffer(1, pcm.length, h.sr), ch = ab.getChannelData(0);
    for (let i = 0; i < pcm.length; i++) ch[i] = pcm[i] / 32768;
    const src = ctx.createBufferSource(); src.buffer = ab; src.connect(ctx.destination);
    const start = Math.max(ctx.currentTime + 0.05, this.nextTime);
    src.start(start); this.sources.push(src);
    this.nextTime = start + ab.duration;
    this.chunks.push({ start, end: start + ab.duration, frames, n: h.n_frames, fps: h.fps });
    if (this.mode !== "speaking") this.setMode("speaking");
    src.onended = () => this.checkEnd();
  }
  endUtterance(uid) { if (uid === this.uid) { this.streamEnded = true; this.checkEnd(); } }
  checkEnd() {
    if (!this.streamEnded || !this.ctx || this.ctx.currentTime < this.nextTime - 0.02) return;
    this.chunks = []; this.sources = [];
    if (this.mode === "speaking") { this.nod(); this.onSpeechEnd && this.onSpeechEnd(); }
  }
  stopSpeech() {
    for (const s of this.sources) { try { s.stop(); } catch (e) {} }
    this.sources = []; this.chunks = []; this.nextTime = 0; this.streamEnded = true; this.uid = null;
  }

  // ---- gaze + blink controller (replaces avatar.js's 2D version; same state fields) ----
  controller(now, dt) {
    const sec = (now - this.t0) / 1000, t = this.t, s = this.s, g = GAZE[this.mode] || GAZE.idle;
    t.yaw = Math.sin(sec * 0.5) * 0.12 + Math.sin(sec * 0.23) * 0.05;   // kept for the state fields (not applied)
    t.pitch = Math.sin(sec * 0.4 + 1) * 0.05;
    if (now < this.nodUntil) t.pitch += Math.sin(((this.nodUntil - now) / 450) * Math.PI) * 0.12;
    // glances: quick saccade away, hold, quick saccade back; otherwise fixate on the student with micro-saccades
    if (now >= this.glanceUntil && this.glanceUntil) { this.glanceUntil = 0; this.offT = { yaw: 0, pitch: 0 }; }
    if (!this.glanceUntil && now > this.nextDecision) {
      if (Math.random() > g.contact) {
        const side = Math.random() < 0.5 ? -1 : 1;
        this.offT = { yaw: side * rnd(...g.yaw), pitch: rnd(...g.pitch) };
        this.glanceUntil = now + rnd(...g.ms);
        if (EYE_GAZE_GAIN && Math.random() < 0.3) this.blink(now);   // visible gaze shifts often come with a blink
      }
      this.nextDecision = now + rnd(1500, 3500);
    }
    if (!this.glanceUntil && now > this.nextMicro) {                 // tiny fixational jitter, not a frozen stare
      this.offT = { yaw: rnd(-0.6, 0.6), pitch: rnd(-0.4, 0.4) };
      this.nextMicro = now + rnd(400, 1200);
    }
    const k = 1 - Math.exp(-dt / 0.025);                             // saccade: ~25 ms time constant
    this.off.yaw += (this.offT.yaw - this.off.yaw) * k; this.off.pitch += (this.offT.pitch - this.off.pitch) * k;
    // blinks at human rates (A2E's own blinks are dropped)
    if (sec > this.nextIdleBlink) {
      this.blink(now);
      this.nextIdleBlink = sec + rnd(...(this.mode === "speaking" ? BLINK_EVERY_S.speaking : BLINK_EVERY_S.other));
    }
    const bt = this.blinkStart < 0 ? 1e9 : now - this.blinkStart;   // 70 ms close, 70 ms closed, 150 ms open
    s.blink = bt < 70 ? bt / 70 : bt < 140 ? 1 : bt < 290 ? 1 - (bt - 140) / 150 : 0;
    s.gazeX = t.gazeX = this.off.yaw / 20; s.gazeY = t.gazeY = -this.off.pitch / 20;   // state fields, -1..1
  }
  blink(now) { this.blinkStart = now; }
  a2eActive() { return !!(this.ctx && this.chunks.length && this.ctx.currentTime >= this.chunks[0].start); }

  // eye direction (deg, in the head's own frame) that looks at the camera, so eye contact survives head motion
  contactAngles() {
    const b = this.bones;
    if (!b || !this.cam) return { yaw: 0, pitch: 0 };
    b.l.getWorldPosition(b.v1); b.r.getWorldPosition(b.v2);
    const d = b.v1.add(b.v2).multiplyScalar(0.5).negate().add(this.cam.position);   // eyes -> camera
    b.head.getWorldQuaternion(b.q);
    d.applyQuaternion(b.q.multiply(b.bindQInv).invert());                            // into the head's rest frame
    return { yaw: Math.atan2(d.x, d.z) * DEG, pitch: Math.atan2(d.y, Math.hypot(d.x, d.z)) * DEG };
  }

  // ---- per-frame face: A2E frame + emotion + gaze + blink ----
  expression() {
    const s = this.s, o = {};
    if (!this.neckSet && this.renderer && this.renderer.viewer.splatMesh) {   // splat mesh exists once the scene loaded
      const u = this.renderer.viewer.splatMesh.material && this.renderer.viewer.splatMesh.material.uniforms;
      if (u && u.neckBlendLow) { u.neckBlendLow.value = NECK_BLEND[0]; u.neckBlendHigh.value = NECK_BLEND[1]; this.neckSet = true; }
      if (u && u.bodyFadeOval && BODY_FADE && !this.noBodyFade) {
        u.bodyFadeOval.value.set(...BODY_FADE); u.bodyFadeLow.value = 1.0; u.bodyFadeHigh.value = 1.3;
      }
    }
    if (this.ctx && this.chunks.length && this.names) {
      const t = this.ctx.currentTime;
      while (this.chunks.length > 1 && t >= this.chunks[0].end) this.chunks.shift();
      const c = this.chunks[0];
      if (t >= c.start && t < c.end) {
        const i = Math.min(c.n - 1, Math.floor((t - c.start) * c.fps)) * 52;
        for (let k = 0; k < 52; k++) {
          const n = this.names[k], v = c.frames[i + k];
          if (!A2E_EYE_KEYS.test(n)) o[n] = MOUTH_KEYS.test(n) ? v * MOUTH_GAIN : v;
        }
      }
    }
    if (this.fallbackJaw) {    // browser-voice fallback: rough mouth from avatar.js's jaw value
      o.jawOpen = s.jaw * 0.25; o.mouthLowerDownLeft = o.mouthLowerDownRight = s.jaw * 0.5;
    }
    const add = (k, v) => { if (v > 0) o[k] = clamp01((o[k] || 0) + v); };
    add("mouthSmileLeft", s.smile * 0.6); add("mouthSmileRight", s.smile * 0.6);
    add("cheekSquintLeft", s.smile * 0.25); add("cheekSquintRight", s.smile * 0.25);
    add("mouthFrownLeft", -s.smile * 0.6); add("mouthFrownRight", -s.smile * 0.6);
    add("browInnerUp", s.brow * 0.7); add("browOuterUpLeft", s.brow * 0.4); add("browOuterUpRight", s.brow * 0.4);
    add("browDownLeft", -s.brow * 0.6); add("browDownRight", -s.brow * 0.6);
    // eyes: look at the camera (counter-rotating against the head animation) + glance/micro-saccade offset.
    // +yaw = towards the subject's left (screen right): left eye looks out, right eye looks in.
    const c = this.contactAngles();
    this.calibrate(c);
    const yaw = Math.max(-25, Math.min(25, c.yaw + this.off.yaw)) * EYE_GAZE_GAIN;
    const pitch = Math.max(-20, Math.min(20, c.pitch + this.off.pitch)) * EYE_GAZE_GAIN;
    this.gazeDebug = { contactYaw: c.yaw, contactPitch: c.pitch, yaw, pitch, gain: EYE_GAZE_GAIN };
    add("eyeLookOutLeft", yaw / EYE_RANGE.out); add("eyeLookInRight", yaw / EYE_RANGE.in);
    add("eyeLookInLeft", -yaw / EYE_RANGE.in); add("eyeLookOutRight", -yaw / EYE_RANGE.out);
    add("eyeLookUpLeft", pitch / EYE_RANGE.up); add("eyeLookUpRight", pitch / EYE_RANGE.up);
    add("eyeLookDownLeft", -pitch / EYE_RANGE.down); add("eyeLookDownRight", -pitch / EYE_RANGE.down);
    o.eyeBlinkLeft = s.blink; o.eyeBlinkRight = s.blink;
    o.eyeWideLeft = o.eyeWideRight = s.blink >= BLINK_HIDE_AT ? 1 : 0;   // hide switch, never in between
    if (JAW_TEST) {   // ?jawtest=<max> : open and close the jaw slowly (to check the teeth without speech)
      const v = JAW_TEST < 0 ? -JAW_TEST : JAW_TEST * (0.5 - 0.5 * Math.cos(performance.now() / 700));   // negative = hold
      o.jawOpen = v; o.mouthLowerDownLeft = o.mouthLowerDownRight = v * 0.6;
    }
    if (CLOSEUP && this.cam) { this.cam.position.set(0, 1.635, 0.24); this.cam.lookAt(0, 1.628, 0); this.cam.updateMatrixWorld(); }
    if (this.mouth) this.mouth.update(o);
    return o;
  }
}
