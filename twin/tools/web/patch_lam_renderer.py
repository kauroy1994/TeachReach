"""Patch the vendored LAM WebGL renderer (gaussian-splat-renderer-for-lam 0.0.9-alpha.2, MIT): (1) the head turns on the
neck instead of the whole bust rotating rigidly; (2) the listen state gets its own clip (config listen size 0 -> 1).

Upstream drives EVERY splat with the head bone only (its shader comment: splat-to-vertex offsets broke normal skinning),
so torso/shoulder splats turn with the head. This adds two uniforms, neckBlendLow / neckBlendHigh (model-space y):
splats above neckBlendHigh follow the head bone, splats below neckBlendLow stay still (bind pose), with a smoothstep
blend through the neck. neckBlendHigh <= neckBlendLow restores upstream behaviour. The page sets the values.

Usage: python tools/web/patch_lam_renderer.py   (idempotent; keeps the original as *.orig.js)
"""
import shutil
from pathlib import Path

JS = Path(__file__).resolve().parents[2] / "web" / "vendor" / "lam-renderer" / "gaussian-splat-renderer-for-lam.module.js"
ORIG = JS.with_suffix(".orig.js")
MARK = "neckBlendLow"

EDITS = [
    ("        uniform float headBoneIndex;\n",
     "        uniform float headBoneIndex;\n        uniform float neckBlendLow;\n        uniform float neckBlendHigh;\n"
     "        uniform float bodyFadeLow;\n        uniform float bodyFadeHigh;\n        uniform vec4 bodyFadeOval;\n"),
    ("""            'headBoneIndex': {
                'type': 'f',
                'value': -1.0
            }
        };""",
     """            'headBoneIndex': {
                'type': 'f',
                'value': -1.0
            },
            'neckBlendLow': {
                'type': 'f',
                'value': 0.0
            },
            'neckBlendHigh': {
                'type': 'f',
                'value': 0.0
            },
            'bodyFadeLow': {
                'type': 'f',
                'value': 0.0
            },
            'bodyFadeHigh': {
                'type': 'f',
                'value': 0.0
            },
            'bodyFadeOval': {
                'type': 'v4',
                'value': new Vector4(0, 0, 1, 1)
            }
        };"""),
    ("""                    mat4 boneMat = getBoneMatrix0( headBoneIndex );
                    skinned += boneMat * skinVertex * 1.0;""",
     """                    mat4 boneMat = getBoneMatrix0( headBoneIndex );
                    // patched: head follows the head bone, torso stays, neck blends (tools/web/patch_lam_renderer.py)
                    float wHead = neckBlendHigh > neckBlendLow ? smoothstep(neckBlendLow, neckBlendHigh, skinVertex.y) : 1.0;
                    skinned += (boneMat * wHead + mat4(1.0) * (1.0 - wHead)) * skinVertex;"""),
    # own listen clip (teacher's attentive hold + nod) instead of a copy of idle. animation.glb must then hold 13 clips:
    # hello 2, idle 1, listen 1, speak 6, think 3 (tools/motion/build_head_clips.py writes exactly that)
    ("var listen = {\n\tsize: 0,", "var listen = {\n\tsize: 1,"),
    # (3) export the bundle's own three.js classes, so the page can build the teeth/mouth layer (objects must come
    # from the same three.js copy as the renderer)
    # (5) body fade: keep the head, hair and neck, fade out the shoulders/chest (the one-photo reconstruction of the body
    # is poor and smeared). bodyFadeOval = (cx, cy, rx, ry) in bind space; below cy, d = |((x-cx)/rx, (y-cy)/ry)|
    # (above cy only |x| counts, so hair is never cut); alpha fades from 1 at d = bodyFadeLow to 0 at d = bodyFadeHigh.
    # bodyFadeHigh <= bodyFadeLow (the default) leaves every splat as it is.
    ("            // splatCenter += uintBitsToFloat(uvec3(sampledflamePos.rgb));\n",
     "            // splatCenter += uintBitsToFloat(uvec3(sampledflamePos.rgb));\n"
     "            vec3 bindPos = splatCenter;   // patched: body fade\n"),
    ("            vColor = uintToRGBAVec(sampledCenterColor.r);\n",
     "            vColor = uintToRGBAVec(sampledCenterColor.r);\n"
     "            if (bodyFadeHigh > bodyFadeLow) {   // patched: body fade\n"
     "                vec2 q = vec2((bindPos.x - bodyFadeOval.x) / bodyFadeOval.z, min(bindPos.y - bodyFadeOval.y, 0.0) / bodyFadeOval.w);\n"
     "                vColor.a *= 1.0 - smoothstep(bodyFadeLow, bodyFadeHigh, length(q));\n"
     "            }\n"),
    ("export { AbortablePromise,",
     "const THREE_LITE = { Mesh, BufferGeometry, Float32BufferAttribute, ShaderMaterial, Group, Matrix4, Vector3, Scene };\n"
     "export { THREE_LITE, AbortablePromise,"),
    # (4) viewer.overlayScene: drawn AFTER the splats (threeScene is drawn before them). The teeth layer lives here:
    # LAM's own mouth-interior splats are opaque and would cover anything drawn first.
    ("""      this.renderer.render(this.splatMesh, this.camera);
      this.renderer.autoClear = false;
      if (this.sceneHelper.getFocusMarkerOpacity() > 0.0)""",
     """      this.renderer.render(this.splatMesh, this.camera);
      this.renderer.autoClear = false;
      if (this.overlayScene && this.overlayScene.children.some(c => c.visible))
        this.renderer.render(this.overlayScene, this.camera);   // patched: teeth layer (web/mouth_layer.js)
      if (this.sceneHelper.getFocusMarkerOpacity() > 0.0)"""),
]


def main():
    src = (ORIG if ORIG.exists() else JS).read_text(encoding="utf-8")
    if MARK in src:
        raise SystemExit("source already patched and no .orig.js found")
    if not ORIG.exists():
        shutil.copy(JS, ORIG)
    for old, new in EDITS:
        assert src.count(old) == 1, f"patch anchor not found exactly once: {old[:60]!r}"
        src = src.replace(old, new)
    JS.write_text(src, encoding="utf-8")
    print("patched", JS)


if __name__ == "__main__":
    main()
