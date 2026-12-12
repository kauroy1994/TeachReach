"""Build the LAM renderer's animation.glb from the teacher's own head motion (tracked by track_head.py).

The renderer (gaussian-splat-renderer-for-lam) moves the splats with the head bone only (plus our neck-blend patch), so
the clips only need the head chain: the tracked head rotation is split over neckLower / neckUpper / head (25/25/50 %,
a pivot through the neck rather than one point). Every other node gets constant rest keys so no pose leaks between
clips. Rest rotations in the LAM template are identity, so model-frame rotations go straight onto the bones.

Clip order must match the renderer's config (patched by tools/web/patch_lam_renderer.py to listen size 1):
  hello x2 (unused by the renderer; copies of idle), idle x1, listen x1, speak x6 (random, chained), think x3
  (enter once / loop / exit once).
Sources in all_retaken.mp4 (eyes on the lens; reading-the-phone stretches skipped):
  idle   = still holds 35.5-41.0 s           listen = stills 18-25.6, 254-258.4, 35.5-41 s + ONE double nod 210.6-216.3 s
  speak  = 6 windows of talking at the lens, 115.8-149.0 s
  think  = "what do you think would happen if we swapped..." 188.0-193.6 s (head tilt), x1.5, eased in/out
Rotations are relative to the median pose while talking at the lens (115.8-149.0 s), and idle/listen/speak are
centred on their own median: "looking at the student" stays the avatar's rest pose, where the page calibrates eye
contact (the eyes are fixed to the head).

Usage (.venv-prep):  python tools/motion/build_head_clips.py [--track output/motion/all_retaken_track.npz]
Writes output/motion/teacher_animation.glb (+ .json summary). export_web_avatar.py uses it when present.
"""
import argparse
import json
import struct
from pathlib import Path

import numpy as np
from scipy.signal import butter, filtfilt, savgol_filter
from scipy.spatial.transform import Rotation as R

DEMO = Path(__file__).resolve().parents[2]
FPS_OUT = 30.0
SPLIT = {"neckLower": 0.25, "neckUpper": 0.25, "head": 0.5}
LIMIT_DEG = {"yaw": 12.0, "pitch": 10.0, "roll": 8.0}   # soft limits (step 3: the one-photo head is good to ~+/-15 deg)
BASELINE = (115.8, 149.0)
F = np.diag([1.0, -1.0, -1.0])   # camera frame (x right, y down, z away) -> model frame (x = avatar's left, y up, z front)

SPEAK = [(115.8, 120.4), (121.0, 125.2), (125.6, 129.6), (130.0, 134.0), (136.0, 141.2), (141.4, 149.0)]
# low-pass (Hz, zero-phase): the first version (0.23 s smoothing only) moved "too frequently" (user, 4 Dec 2026):
# small quick moves, mostly landmark jitter on a ~155 px face. Slow sway only; the listen clip keeps its nods.
CUTOFF_HZ = {"slow": 0.8, "nod": 2.0}
CLIPS = [  # (name, kind, spec, gain, cutoff)
    ("idle", "loop", [(35.5, 41.0)], 1.0, "slow"),
    # ~23 s loop with ONE double nod (the 9.7 s version nodded every 10 s); a segment may name its own cutoff
    ("listen", "loop", [(18.0, 25.6), (254.0, 258.4), (210.6, 216.3, "nod"), (35.5, 41.0)], 1.0, "slow"),
    *[(f"speak_{i + 1}", "once", [w], 1.0, "slow") for i, w in enumerate(SPEAK)],
    ("think", "think", [(188.0, 193.6)], 1.5, "slow"),
]
LOOP_BLEND_S = 0.6
SPEAK_TAPER_S = 0.6
JOIN_BLEND_S = 0.4
THINK_IN_S, THINK_OUT_S = 1.2, 1.3


def load_track(path):
    d = np.load(path)
    fps = float(d["fps"])
    rv = d["rotvec"].astype(np.float64)
    ok = d["ok"] & np.isfinite(rv).all(1)
    idx = np.arange(len(rv))
    for k in range(3):   # fill gaps, then smooth landmark jitter (~0.23 s window)
        rv[:, k] = np.interp(idx, idx[ok], rv[ok, k])
    rv = savgol_filter(rv, 7, 2, axis=0)
    M = np.einsum("ij,njk,kl->nil", F, R.from_rotvec(rv).as_matrix(), F)   # head rotation in the model frame
    q = R.from_matrix(M)
    a, b = (int(x * fps) for x in BASELINE)
    base = q[a:b].mean()
    rel = (q * base.inv()).as_rotvec()   # relative to "talking at the lens"
    out = {}
    for k, hz in CUTOFF_HZ.items():   # filter the whole track, then cut (no edge effects inside the clips)
        bb, aa = butter(2, hz / (fps / 2))
        out[k] = filtfilt(bb, aa, rel, axis=0)
    return fps, out


def cut(rv, fps, a, b):
    t = np.arange(a, b, 1 / FPS_OUT)
    return np.stack([np.interp(t * fps, np.arange(len(rv)), rv[:, k]) for k in range(3)], 1)


def smooth_join(parts, n_blend):
    out = parts[0]
    for p in parts[1:]:
        w = 0.5 - 0.5 * np.cos(np.linspace(0, np.pi, n_blend))[:, None]
        out = np.concatenate([out[:-n_blend], out[-n_blend:] * (1 - w) + p[:n_blend] * w, p[n_blend:]])
    return out


def make_loop(x, n_blend):
    """Seamless loop: the first n_blend frames fade in from the clip's own tail (x is n_blend longer than the result)."""
    T = len(x) - n_blend
    o = x[:T].copy()
    w = (0.5 - 0.5 * np.cos(np.linspace(0, np.pi, n_blend)))[:, None]
    o[:n_blend] = x[T:T + n_blend] * (1 - w) + x[:n_blend] * w
    return o


def centre(x):
    """Median pose -> rest. The eyes are fixed to the head (the page keeps the photo's gaze), so a constant head offset
    would move the eye contact; idle/listen/speak keep only their motion. Think keeps its offset (a glance away)."""
    return x - np.median(x, 0)


def ease(a, b, n):
    w = (0.5 - 0.5 * np.cos(np.linspace(0, np.pi, n)))[:, None]
    return a[None] * (1 - w) + b[None] * w


def soft_limit(rv):
    e = R.from_rotvec(rv).as_euler("YXZ", degrees=True)   # yaw (y), pitch (x), roll (z)
    for k, lim in enumerate((LIMIT_DEG["yaw"], LIMIT_DEG["pitch"], LIMIT_DEG["roll"])):
        e[:, k] = lim * np.tanh(e[:, k] / lim)
    return R.from_euler("YXZ", e, degrees=True).as_rotvec()


def build(track):
    fps, tracks = load_track(track)
    clips = {}
    nl, nj = int(LOOP_BLEND_S * FPS_OUT), int(JOIN_BLEND_S * FPS_OUT)
    for name, kind, spec, gain, cutoff in CLIPS:
        rv = tracks[cutoff]
        if kind == "loop":
            # the last segment runs LOOP_BLEND_S longer in the video: make_loop fades that natural continuation into the start
            parts = [cut(tracks[seg[2]] if len(seg) > 2 else rv, fps, seg[0],
                         seg[1] + (LOOP_BLEND_S if k == len(spec) - 1 else 0)) for k, seg in enumerate(spec)]
            x = make_loop(smooth_join(parts, nj), nl)
            clips[name] = soft_limit(centre(x) * gain)
        elif kind == "once":
            x = centre(cut(rv, fps, *spec[0])) * gain
            n = int(SPEAK_TAPER_S * FPS_OUT)   # start/end at rest: the renderer chains speak clips at random
            w = np.ones(len(x))
            w[:n] = w[-n:][::-1] = 0.5 - 0.5 * np.cos(np.linspace(0, np.pi, n))
            clips[name] = soft_limit(x * w[:, None])
        else:   # think: enter (ease from rest), loop, exit (ease back to rest)
            a, b = spec[0]
            x = make_loop(cut(rv, fps, a, b + LOOP_BLEND_S) * gain, nl)
            x = soft_limit(x)
            clips["think_in"] = ease(np.zeros(3), x[0], int(THINK_IN_S * FPS_OUT))
            clips["think_loop"] = x
            clips["think_out"] = ease(x[0], np.zeros(3), int(THINK_OUT_S * FPS_OUT))
    order = ["idle", "idle", "idle", "listen"] + [f"speak_{i + 1}" for i in range(6)] + ["think_in", "think_loop", "think_out"]
    names = ["hello_unused_1", "hello_unused_2", "idle", "listen"] + [f"speak_{i + 1}" for i in range(6)] + \
            ["think_part_1", "think_part_2", "think_part_3"]
    return [(n, clips[k]) for n, k in zip(names, order)]


def read_glb(path):
    b = open(path, "rb").read()
    jl = struct.unpack("<I", b[12:16])[0]
    return json.loads(b[20:20 + jl])


def write_glb(path, j, bin_):
    bin_ += b"\x00" * ((-len(bin_)) % 4)
    j["buffers"] = [{"byteLength": len(bin_)}]
    js = json.dumps(j, separators=(",", ":")).encode()
    js += b" " * ((-len(js)) % 4)
    with open(path, "wb") as f:
        f.write(struct.pack("<III", 0x46546C67, 2, 12 + 8 + len(js) + 8 + len(bin_)))
        f.write(struct.pack("<II", len(js), 0x4E4F534A) + js)
        f.write(struct.pack("<II", len(bin_), 0x004E4942) + bin_)


def make_glb(template, clips, out):
    t = read_glb(template)
    nodes = [{k: v for k, v in n.items() if k in ("name", "children", "translation", "rotation", "scale", "matrix")}
             for n in t["nodes"]]
    animated = sorted({c["target"]["node"] for a in t["animations"] for c in a["channels"]})
    name_idx = {n.get("name"): i for i, n in enumerate(nodes)}
    j = {"asset": {"version": "2.0", "generator": "tools/motion/build_head_clips.py"}, "scene": 0,
         "scenes": [{"nodes": [i for i in range(len(nodes)) if not any(i in n.get("children", []) for n in nodes)]}],
         "nodes": nodes, "accessors": [], "bufferViews": [], "animations": []}
    bin_ = bytearray()

    def add(arr, typ, minmax=False):
        arr = np.ascontiguousarray(arr, "<f4")
        bin_.extend(b"\x00" * ((-len(bin_)) % 4))
        j["bufferViews"].append({"buffer": 0, "byteOffset": len(bin_), "byteLength": arr.nbytes})
        bin_.extend(arr.tobytes())
        acc = {"bufferView": len(j["bufferViews"]) - 1, "componentType": 5126, "count": len(arr), "type": typ}
        if minmax:
            acc.update(min=[float(arr.min())], max=[float(arr.max())])
        j["accessors"].append(acc)
        return len(j["accessors"]) - 1

    summary = []
    for name, rv in clips:
        n = len(rv)
        dur = (n - 1) / FPS_OUT
        t_full = add(np.arange(n) / FPS_OUT, "SCALAR", True)
        t_const = add(np.array([0.0, dur]), "SCALAR", True)
        samplers, channels = [], []

        def chan(node, path, tin, values, typ):
            samplers.append({"input": tin, "output": add(values, typ), "interpolation": "LINEAR"})
            channels.append({"sampler": len(samplers) - 1, "target": {"node": node, "path": path}})

        for ni in animated:
            nd = nodes[ni]
            tr = np.array(nd.get("translation", [0, 0, 0]), float)
            sc = np.array(nd.get("scale", [1, 1, 1]), float)
            q0 = np.array(nd.get("rotation", [0, 0, 0, 1]), float)
            chan(ni, "translation", t_const, np.stack([tr, tr]), "VEC3")
            chan(ni, "scale", t_const, np.stack([sc, sc]), "VEC3")
            share = SPLIT.get(nd.get("name"))
            if share is None:
                chan(ni, "rotation", t_const, np.stack([q0, q0]), "VEC4")
            else:   # rest rotation is identity in the template; still compose for safety (local delta, parent rest frame)
                q = (R.from_rotvec(rv * share) * R.from_quat(q0)).as_quat()
                q *= np.sign(q[:, 3:4] + 1e-12)
                chan(ni, "rotation", t_full, q, "VEC4")
        j["animations"].append({"name": name, "samplers": samplers, "channels": channels})
        e = R.from_rotvec(rv).as_euler("YXZ", degrees=True)
        summary.append({"name": name, "seconds": round(dur, 2),
                        "yaw_deg": [round(float(e[:, 0].min()), 1), round(float(e[:, 0].max()), 1)],
                        "pitch_deg": [round(float(e[:, 1].min()), 1), round(float(e[:, 1].max()), 1)],
                        "roll_deg": [round(float(e[:, 2].min()), 1), round(float(e[:, 2].max()), 1)]})
    assert all(name_idx.get(b) is not None for b in SPLIT), "head chain bones missing in the template"
    write_glb(out, j, bin_)
    return summary


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--track", default=str(DEMO / "output/motion/all_retaken_track.npz"))
    ap.add_argument("--template", default=str(DEMO / "output/motion/template_animation.glb"),
                    help="LAM sample_oac animation.glb (node names/hierarchy)")
    ap.add_argument("--out", default=str(DEMO / "output/motion/teacher_animation.glb"))
    args = ap.parse_args()
    clips = build(args.track)
    summary = make_glb(args.template, clips, args.out)
    Path(args.out).with_suffix(".json").write_text(json.dumps(
        {"source": "teacher/all_retaken.mp4", "baseline_s": BASELINE, "split": SPLIT, "limits_deg": LIMIT_DEG,
         "clips": summary}, indent=1))
    for s in summary:
        print(f"{s['name']:15s} {s['seconds']:5.2f} s  yaw {s['yaw_deg']}  pitch {s['pitch_deg']}  roll {s['roll_deg']}")
    print("wrote", args.out, f"{Path(args.out).stat().st_size / 1e3:.0f} kB")


if __name__ == "__main__":
    main()
