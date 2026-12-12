// Teeth + mouth interior for one-photo LAM heads (8 Dec 2026).
// LAM's FLAME mesh has no teeth and no mouth cavity. When the jaw opens, the gap between the lips shows a pale smear
// that LAM painted with its own (opaque) splats. This draws a thin surface that fills exactly the opening between the
// inner lip edges, rebuilt every frame from the head's own mesh and the blendshape weights the renderer is applying,
// and paints on it, in head space:
//   upper teeth  - above a fixed line (rigid with the skull)
//   lower teeth  - below a line that drops with jawOpen
//   dark cavity (+ a hint of tongue) in between.
// It is drawn AFTER the splats (viewer.overlayScene, tools/web/patch_lam_renderer.py edit 4), with soft edges that fade
// out toward the lip edges, so the lips stay on top visually. Closed mouth: zero area, nothing drawn.
// Vertex indices are FLAME template indices (one topology for every LAM head): inner upper / lower lip edge points at
// x = -18, -12, -6, 0, 6, 12, 18 mm.
const UPPER = [14426, 2784, 2785, 3533, 1668, 1667, 11055];
const LOWER = [14184, 14538, 2937, 3509, 1848, 11204, 10804];
const LIP_MARGIN = 0.0010;     // keep this far inside the lip edge points (the lip edges stay visible)
const CORNER_PAD = 0.0;        // extend past the outer points toward the mouth corners
// Lower incisors follow the jaw: jawOpen weight 1 moves them by this (between the lower lip and chin deltas, measured
// from skin.glb: lip (0, -0.0376, -0.0170), chin (0, -0.0281, -0.0405)).
const JAW_TEETH_DY = -0.0345;
const UP_EDGE = -0.0060;       // upper incisal edge, relative to the lip line at rest (y of the mid upper-lip point)
const OPEN_FADE = [0.0045, 0.0090];   // lip gap (m) where the layer starts to show / is fully shown
const OPEN_LIT = [0.0100, 0.0220];    // lip gap (m) over which the teeth go from in shadow to fully lit
const LOW_EDGE = -0.0070;      // lower incisal edge at rest (behind the upper teeth: hidden until the jaw opens)

const VERT = `
attribute vec2 aEdge;          // x: 0 at the corner columns .. 1 inside; y: 0 at the upper lip .. 1 at the lower lip
varying vec3 vPos;
varying vec2 vEdge;
void main() { vPos = position; vEdge = aEdge; gl_Position = projectionMatrix * modelViewMatrix * vec4(position, 1.0); }`;
const FRAG = `
uniform float yUp, yLow, shade, fade, lit;
varying vec3 vPos;
varying vec2 vEdge;
// Everything is deliberately soft (blur widths of 1.5-2.5 mm): the splat head itself carries no detail finer than
// that, and crisp teeth on a soft face look pasted on.
const float BLUR = 0.0022;
vec3 teeth(float x) {
  float a = abs(x);
  vec3 c = vec3(0.76, 0.72, 0.68);
  // faint, wide gaps between incisors / laterals / canines (mm from the midline: 0, 8.5, 15)
  float g = 1.0 - smoothstep(0.0, 0.0018, a);
  g = max(g, 1.0 - smoothstep(0.0, 0.0018, abs(a - 0.0085)));
  g = max(g, 1.0 - smoothstep(0.0, 0.0018, abs(a - 0.0150)));
  c *= 1.0 - 0.08 * g;
  c *= mix(1.0, 0.35, smoothstep(0.004, 0.019, a));                        // toward the mouth corners: in shadow
  return c;
}
void main() {
  float t = clamp((yUp - vPos.y) / max(yUp - yLow, 0.001), 0.0, 1.0);
  vec3 cav = mix(vec3(0.24, 0.10, 0.09), vec3(0.38, 0.17, 0.16), smoothstep(0.55, 1.0, t) * (1.0 - smoothstep(0.010, 0.016, abs(vPos.x))));
  // teeth are in the shadow of the lips until the mouth opens wide (a bright band under the lip reads as a stuck line).
  // Shadowed teeth blend toward the warm cavity colour: plain darkening turns the grey-white olive next to pink lips.
  float vis = mix(0.22, 1.0, lit);
  vec3 up = mix(cav, teeth(vPos.x) * mix(1.0, 0.75, smoothstep(0.0, 0.010, vPos.y - yUp)), vis);
  vec3 low = mix(cav, teeth(vPos.x) * 0.80, vis);                            // lower teeth sit deeper: darker
  // blurred boundaries instead of hard cuts between teeth and cavity
  float wUp = smoothstep(yUp - BLUR * 0.5, yUp + BLUR, vPos.y);
  float wLow = 1.0 - smoothstep(yLow - BLUR, yLow + BLUR * 0.5, vPos.y);
  vec3 c = mix(mix(cav, low, wLow), up, wUp);
  // soft edges: fade out toward the lips and the corners (the lip splats underneath show through there)
  float alpha = smoothstep(0.0, 0.50, vEdge.y) * smoothstep(0.0, 0.45, 1.0 - vEdge.y) * smoothstep(0.0, 0.8, vEdge.x) * (1.0 - smoothstep(0.006, 0.013, abs(vPos.x)));   // corners: the photo's lip corners need not match the template
  c *= mix(0.85, 1.0, smoothstep(0.0, 0.45, vEdge.y));                       // shadow under the upper lip
  gl_FragColor = vec4(c * shade, alpha * fade);
}`;

export class MouthLayer {
  constructor(THREE, viewer, skinModel, headBoneIndex) {
    this.sk = skinModel.skeleton; this.hi = headBoneIndex;
    const geo = skinModel.geometry;
    this.base = geo.attributes.position;
    this.morph = geo.morphAttributes.position || [];
    this.relative = geo.morphTargetsRelative !== false;
    this.dict = skinModel.morphTargetDictionary || {};
    this.ids = [...UPPER, ...LOWER];
    this.y0 = this.base.getY(UPPER[3]);
    this.uniforms = { yUp: { value: this.y0 + UP_EDGE }, yLow: { value: this.y0 + LOW_EDGE }, shade: { value: 0.78 }, fade: { value: 0 }, lit: { value: 0 } };

    // strip: column i joins upper point i (row 0) and lower point i (row 1); 7 columns + 2 corner columns
    const n = UPPER.length + 2;
    this.n = n;
    this.pos = new Float32Array(n * 2 * 3);
    const edge = new Float32Array(n * 2 * 2), idx = [];
    for (let c = 0; c < n; c++) {
      const inner = c === 0 || c === n - 1 ? 0 : c === 1 || c === n - 2 ? 0.35 : 1;
      edge.set([inner, 0, inner, 1], c * 4);
      if (c < n - 1) { const k = c * 2; idx.push(k, k + 2, k + 1, k + 1, k + 2, k + 3); }
    }
    const g = new THREE.BufferGeometry();
    this.attr = new THREE.Float32BufferAttribute(this.pos, 3);
    this.pos = this.attr.array;   // Float32BufferAttribute copies its input: write into the attribute's own array
    g.setAttribute("position", this.attr);
    g.setAttribute("aEdge", new THREE.Float32BufferAttribute(edge, 2));
    g.setIndex(idx);
    const mat = new THREE.ShaderMaterial({ vertexShader: VERT, fragmentShader: FRAG, uniforms: this.uniforms,
                                           side: 2, transparent: true, depthTest: false, depthWrite: false });
    this.mesh = new THREE.Mesh(g, mat);
    this.mesh.matrixAutoUpdate = false; this.mesh.frustumCulled = false; this.mesh.visible = false;
    if (!viewer.overlayScene) viewer.overlayScene = new THREE.Scene();
    viewer.overlayScene.add(this.mesh);
    this.head = new THREE.Matrix4();
    this.enabled = !/[?&]teeth=0(&|$)/.test(location.search);
    this.p = new Float32Array(this.ids.length * 3);
  }

  // morphed bind-space position of the tracked vertices for the given blendshape weights
  morphed(o) {
    const p = this.p, b = this.base;
    this.ids.forEach((v, j) => { p[j * 3] = b.getX(v); p[j * 3 + 1] = b.getY(v); p[j * 3 + 2] = b.getZ(v); });
    for (const name in o) {
      const w = o[name], k = this.dict[name];
      if (!w || k === undefined || !this.morph[k]) continue;
      const m = this.morph[k];
      this.ids.forEach((v, j) => {
        p[j * 3] += w * (this.relative ? m.getX(v) : m.getX(v) - b.getX(v));
        p[j * 3 + 1] += w * (this.relative ? m.getY(v) : m.getY(v) - b.getY(v));
        p[j * 3 + 2] += w * (this.relative ? m.getZ(v) : m.getZ(v) - b.getZ(v));
      });
    }
    return p;
  }

  update(o) {
    if (!this.enabled) return;
    const p = this.morphed(o), nU = UPPER.length, pos = this.pos;
    let open = 0;
    const put = (col, row, x, y, z) => { const k = (col * 2 + row) * 3; pos[k] = x; pos[k + 1] = y; pos[k + 2] = z; };
    for (let i = 0; i < nU; i++) {
      const u = i * 3, l = (nU + i) * 3;
      const gap = Math.max(0, p[u + 1] - p[l + 1]), m = Math.min(LIP_MARGIN, gap / 2);
      put(i + 1, 0, p[u], p[u + 1] - m, p[u + 2]);
      put(i + 1, 1, p[l], p[u + 1] - gap + m, p[l + 2]);
      open = Math.max(open, gap);
    }
    // corner columns: collapse onto the middle of the outermost pair, pushed outward
    for (const [col, src, s] of [[0, 1, -1], [nU + 1, nU, 1]]) {
      const a = src * 2 * 3, bq = (src * 2 + 1) * 3;
      const x = (pos[a] + pos[bq]) / 2 + s * CORNER_PAD, y = (pos[a + 1] + pos[bq + 1]) / 2, z = (pos[a + 2] + pos[bq + 2]) / 2;
      put(col, 0, x, y, z); put(col, 1, x, y, z);
    }
    this.attr.needsUpdate = true;
    const w = Math.max(0, Math.min(1, o.jawOpen || 0));
    this.uniforms.yLow.value = this.y0 + LOW_EDGE + JAW_TEETH_DY * w;
    // fade in with the opening: small speech openings (a few mm) would squeeze teeth + lip shadow into a thin line
    const f = Math.min(1, Math.max(0, (open - OPEN_FADE[0]) / (OPEN_FADE[1] - OPEN_FADE[0])));
    this.uniforms.fade.value = f * f * (3 - 2 * f);
    const l = Math.min(1, Math.max(0, (open - OPEN_LIT[0]) / (OPEN_LIT[1] - OPEN_LIT[0])));
    this.uniforms.lit.value = l * l * (3 - 2 * l);
    this.mesh.visible = this.uniforms.fade.value > 0.01;
    const bone = this.sk.bones[this.hi];
    bone.updateMatrixWorld(true);
    this.head.multiplyMatrices(bone.matrixWorld, this.sk.boneInverses[this.hi]);   // = the splat shader's head matrix
    this.mesh.matrix.copy(this.head);
    this.mesh.matrixWorldNeedsUpdate = true;
  }
}
