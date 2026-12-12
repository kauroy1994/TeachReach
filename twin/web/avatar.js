// Placeholder 2D avatar + rule-based gaze/head controller (client-side, no GPU).
// The LAM / HRAvatar Gaussian renderer will replace draw() but keep the same state fields:
// jaw, smile, brow, gazeX/gazeY, yaw, pitch, roll, blink.
const EMOTIONS = {
  neutral:     { smile: 0.15, brow: 0.0,  roll: 0 },
  warm:        { smile: 0.7,  brow: 0.2,  roll: 0.03 },
  serious:     { smile: -0.1, brow: -0.5, roll: 0 },
  encouraging: { smile: 0.85, brow: 0.4,  roll: -0.03 },
  curious:     { smile: 0.1,  brow: 0.6,  roll: 0.07 },
  apologetic:  { smile: -0.25, brow: 0.35, roll: 0.04 },
};
const lerp = (a, b, t) => a + (b - a) * t;
const rnd = (a, b) => a + Math.random() * (b - a);

class Avatar {
  constructor(canvas) {
    this.cv = canvas; this.g = canvas ? canvas.getContext("2d") : null;   // no canvas: controller only (LAM head)
    this.mode = "idle";              // idle | listening | thinking | speaking
    this.s = { jaw: 0, smile: 0.15, brow: 0, gazeX: 0, gazeY: 0, yaw: 0, pitch: 0, roll: 0, blink: 0 };
    this.t = { smile: 0.15, brow: 0, roll: 0, gazeX: 0, gazeY: 0, yaw: 0, pitch: 0 };
    this.mouthTarget = 0; this.nodUntil = 0; this.awayUntil = 0; this.nextBlink = 1; this.nextAway = 2;
    this.t0 = performance.now(); requestAnimationFrame(() => this.loop());
  }
  setMode(m) { this.mode = m; }
  setEmotion(name) { Object.assign(this.t, EMOTIONS[name] || EMOTIONS.neutral); }
  setMouth(v) { this.mouthTarget = v; }
  nod() { this.nodUntil = performance.now() + 450; }

  // Rule-based controller: eye contact ~100% listening, ~75% speaking, glances away while thinking.
  controller(now, dt) {
    const sec = (now - this.t0) / 1000, t = this.t;
    t.yaw = Math.sin(sec * 0.5) * 0.12 + Math.sin(sec * 0.23) * 0.05;      // about +/-8 degrees
    t.pitch = Math.sin(sec * 0.4 + 1) * 0.05;
    if (now < this.nodUntil) t.pitch += Math.sin(((this.nodUntil - now) / 450) * Math.PI) * 0.12;
    const contact = { listening: 1.0, speaking: 0.75, thinking: 0.2, idle: 0.9 }[this.mode];
    if (now > this.awayUntil && sec > this.nextAway) {
      if (Math.random() > contact) {
        this.awayUntil = now + rnd(600, 1400);
        const up = this.mode === "thinking";
        t.gazeX = rnd(0.4, 0.9) * (Math.random() < 0.5 ? -1 : 1); t.gazeY = up ? -0.6 : rnd(-0.1, 0.4);
      }
      this.nextAway = sec + rnd(1.2, 3);
    }
    if (now > this.awayUntil) { t.gazeX = -this.s.yaw * 2; t.gazeY = 0; }   // look at the student
    if (sec > this.nextBlink) { this.s.blink = 1; this.nextBlink = sec + rnd(2, 5); }
    this.s.blink = Math.max(0, this.s.blink - dt * 8);
  }

  loop() {
    const now = performance.now(), dt = 1 / 60, s = this.s, t = this.t;
    this.controller(now, dt);
    for (const k of ["smile", "brow", "roll", "yaw", "pitch", "gazeX", "gazeY"]) s[k] = lerp(s[k], t[k], 0.1);
    s.jaw = lerp(s.jaw, this.mouthTarget, 0.35);
    this.draw(); requestAnimationFrame(() => this.loop());
  }

  draw() {
    if (!this.g) return;
    const { g, cv, s } = this, W = cv.width, H = cv.height;
    g.clearRect(0, 0, W, H);
    g.save(); g.translate(W / 2 + s.yaw * 60, H / 2 + s.pitch * 60); g.rotate(s.roll);
    // hair + head + neck
    g.fillStyle = "#3b2a20"; g.beginPath(); g.ellipse(0, -30, 150, 175, 0, 0, Math.PI * 2); g.fill();
    g.fillStyle = "#e9b894"; g.fillRect(-45, 120, 90, 90);
    g.beginPath(); g.ellipse(0, 0, 125, 155, 0, 0, Math.PI * 2); g.fill();
    const fx = s.yaw * 30, fy = s.pitch * 30;               // features shift with head turn (fake 3D)
    for (const sx of [-1, 1]) {
      const ex = sx * 48 + fx, ey = -25 + fy;
      g.fillStyle = "#fff"; g.beginPath(); g.ellipse(ex, ey, 22, 14 * (1 - s.blink * 0.95), 0, 0, Math.PI * 2); g.fill();
      g.fillStyle = "#2a1c12"; g.beginPath(); g.arc(ex + s.gazeX * 8, ey + s.gazeY * 5, 8, 0, Math.PI * 2); g.fill();
      g.strokeStyle = "#3b2a20"; g.lineWidth = 6; g.lineCap = "round"; g.beginPath();   // brows
      const by = ey - 28 - s.brow * 12, inner = by + (s.brow < 0 ? 8 : -2) * Math.abs(s.brow) * sx * 0;
      g.moveTo(ex - sx * -18, by + (s.brow < 0 ? 8 * -s.brow : 0)); g.lineTo(ex + sx * 20, by + (s.brow < 0 ? 0 : -4 * s.brow)); g.stroke();
    }
    g.strokeStyle = "#c99a78"; g.lineWidth = 4; g.beginPath(); g.moveTo(fx * 0.8, -5 + fy); g.lineTo(fx * 0.8 + 6, 35 + fy); g.stroke();
    // mouth: smile curvature + jaw opening
    const my = 75 + fy, mw = 46, open = s.jaw * 30, curve = s.smile * 18;
    g.fillStyle = "#7a2b2b"; g.strokeStyle = "#8a3d3d"; g.lineWidth = 4;
    g.beginPath(); g.moveTo(fx - mw, my - curve * 0.3);
    g.quadraticCurveTo(fx, my + curve * 1.6, fx + mw, my - curve * 0.3);
    g.quadraticCurveTo(fx, my + curve * 1.6 + open * 2, fx - mw, my - curve * 0.3);
    g.fill(); g.stroke();
    g.restore();
  }
}
window.Avatar = Avatar;
