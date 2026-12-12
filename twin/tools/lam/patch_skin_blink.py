"""Make blinks close the eyes on a one-photo LAM web head (skin.glb morph targets; needs --ply offset.ply).

Why: FLAME's upper-lid vertices lie over most of the photo's eye opening, so the splats that paint the iris, sclera and
lashes are bound to lid vertices and the FLAME blink only squeezes that dark band down; splats pushed back into the head
stay visible through the thin closed lid (a splat head is only a surface), and any linear morph path crosses the face.
What (per eye, eye-centred, splat i of offset.ply is bound to vertex i):
  eyeBlink*  - curtain: the lid-skin band [Y_LASH, Y_LASH + CURTAIN_H] above the eye stretches down to Y_LOW in front of
               the eye surface; the lower-lid band (LOWER_H) rises a little behind it as a second layer. The lid edge
               moves linearly with the weight (the FLAME shape mostly closed between 0.5 and 1). Replaces FLAME's delta
               for those splats.
  eyeWide*   - repurposed as a hide SWITCH (the page drops A2E's eye channels, so it is unused): moves every splat of
               the almond opening |x| < HALF_W, y in [Y_LOW, Y_LASH] (iris, sclera, lashes), the dark lash remnants of
               the curtain band and the eyeball vertices HIDE_M away behind the head. web/avatar_lam.js snaps it 0 -> 1
               once the blink weight passes BLINK_HIDE_AT (curtain over half the eye), never in between.
History (4 Dec 2026): eyeballs pushed 1.6 cm, then 3.5 cm back, then dark lid splats too - each still showed the iris
or a grey band through the closed lid; kept sclera as a backing looked milky.

Usage: python patch_skin_blink.py skin.glb [out.glb] [--ply offset.ply]   (in place if no out)
"""
import json
import struct
import sys

import numpy as np

# glTF axes: +y up, +z towards the viewer.
HIDE_M = np.array([0.0, 0.0, -50.0], np.float32)
PUSH_M = HIDE_M   # recorded in extras
SCLERA_MIN_LUM = 9.0   # > 1: no backing; every opening splat goes with the hide switch (kept sclera looked milky)
RADIUS_M = 0.016
# curtain geometry (m, relative to the eyeball centre), measured on retake_t22 from offset.ply colours: iris band -3..+5 mm,
# lash band +4..+7 mm (stretched, it became a grey blob over the closed eye, so it is hidden too), lid skin above
HALF_W = 0.0145
Y_LOW, Y_LASH, CURTAIN_H = -0.0040, 0.0062, 0.0110
LOWER_H, LOWER_RISE = 0.0050, 0.40   # lower-lid skin band below the eye rises 40 % of the opening (second layer)
CURTAIN_MIN_LUM = 0.3   # darker curtain splats (lash remnants) are hidden instead (offset.ply f_dc is plain RGB)
Y_MID = 0.0


def read_ply_splats(path):
    """offset.ply of a LAM head: (offset xyz, rgb, opacity) per splat, splat i bound to mesh vertex i."""
    raw = open(path, "rb").read()
    h = raw.index(b"end_header\n") + 11
    props = [l.split()[-1] for l in raw[:h].decode().splitlines() if l.startswith("property")]
    a = np.frombuffer(raw[h:], "<f4").reshape(-1, len(props))
    col = lambda *n: a[:, [props.index(x) for x in n]]  # noqa: E731
    return col("x", "y", "z"), col("f_dc_0", "f_dc_1", "f_dc_2"), 1 / (1 + np.exp(-col("opacity")[:, 0]))


def read_glb(path):
    b = open(path, "rb").read()
    jl = struct.unpack("<I", b[12:16])[0]
    j = json.loads(b[20:20 + jl])
    off = 20 + jl
    bl = struct.unpack("<I", b[off:off + 4])[0]
    return j, bytearray(b[off + 8:off + 8 + bl])


def write_glb(path, j, bin_):
    while len(bin_) % 4:
        bin_ += b"\x00"
    js = json.dumps(j, separators=(",", ":")).encode()
    js += b" " * ((4 - len(js) % 4) % 4)
    j["buffers"][0]["byteLength"] = len(bin_)
    js = json.dumps(j, separators=(",", ":")).encode()
    js += b" " * ((4 - len(js) % 4) % 4)
    total = 12 + 8 + len(js) + 8 + len(bin_)
    with open(path, "wb") as f:
        f.write(struct.pack("<III", 0x46546C67, 2, total))
        f.write(struct.pack("<II", len(js), 0x4E4F534A) + js)
        f.write(struct.pack("<II", len(bin_), 0x004E4942) + bytes(bin_))


def view(j, bin_, bvi, dt, cnt, k, extra=0):
    bv = j["bufferViews"][bvi]
    s = bv.get("byteOffset", 0) + extra
    return np.frombuffer(bytes(bin_[s:s + cnt * k * np.dtype(dt).itemsize]), dtype=dt).reshape(cnt, k)


def accessor(j, bin_, i):
    a = j["accessors"][i]
    k = {"SCALAR": 1, "VEC3": 3, "VEC4": 4}[a["type"]]
    out = (np.zeros((a["count"], k), "f4") if "bufferView" not in a
           else view(j, bin_, a["bufferView"], "<f4", a["count"], k, a.get("byteOffset", 0)).copy())
    if "sparse" in a:
        sp = a["sparse"]
        idt = {5121: "u1", 5123: "<u2", 5125: "<u4"}[sp["indices"]["componentType"]]
        idx = view(j, bin_, sp["indices"]["bufferView"], idt, sp["count"], 1, sp["indices"].get("byteOffset", 0)).ravel()
        out[idx] = view(j, bin_, sp["values"]["bufferView"], "<f4", sp["count"], k, sp["values"].get("byteOffset", 0))
    return out


def main():
    args = sys.argv[1:]
    ply = None
    if "--ply" in args:
        i = args.index("--ply")
        ply = read_ply_splats(args[i + 1])
        del args[i:i + 2]
    src = args[0]
    dst = args[1] if len(args) > 1 else src
    j, bin_ = read_glb(src)
    if (j.get("extras") or {}).get("blink_patch"):
        print("already patched")
        return
    mesh = j["meshes"][0]
    prim = mesh["primitives"][0]
    names = mesh["extras"]["targetNames"]
    P = accessor(j, bin_, prim["attributes"]["POSITION"])
    tgt = lambda n: prim["targets"][names.index(n)]["POSITION"]  # noqa: E731
    mag = lambda n: np.linalg.norm(accessor(j, bin_, tgt(n)), axis=1)  # noqa: E731
    for side in ("Left", "Right"):
        look = (mag("eyeLookOut" + side) > 1e-4) | (mag("eyeLookUp" + side) > 1e-4)
        ball = look & ~(mag("eyeBlink" + side) > 1e-5)
        centre = P[ball].mean(0)
        ball &= np.linalg.norm(P - centre, axis=1) < RADIUS_M
        ai = tgt("eyeBlink" + side)
        d = accessor(j, bin_, ai)
        hide_d = np.zeros_like(d)   # new eyeWide target: the hide switch
        n_hide = n_cur = n_low = 0
        if ply is not None:
            off_xyz, rgb = ply[0], ply[1]
            assert len(off_xyz) == len(P), "offset.ply and skin.glb vertex counts differ"
            sp = P + off_xyz - centre   # splat positions at rest, eye-centred
            f = np.sqrt(np.clip(1 - (sp[:, 0] / HALF_W) ** 2, 0, 1))   # almond: opening height shrinks to the corners
            lo = Y_MID + (Y_LOW - Y_MID) * f
            up = Y_MID + (Y_LASH - Y_MID) * f
            front = (sp[:, 2] > 0.0) & (np.abs(sp[:, 0]) < HALF_W)
            opening = front & (sp[:, 1] >= lo - 0.0005) & (sp[:, 1] < up)
            cur = front & (sp[:, 1] >= up) & (sp[:, 1] < up + CURTAIN_H)
            dark = cur & (rgb.mean(1) < CURTAIN_MIN_LUM) & (sp[:, 1] < up + 0.4 * CURTAIN_H)
            cur &= ~dark
            backing = opening & (rgb.mean(1) >= SCLERA_MIN_LUM)   # sclera stays put, a light backing behind the lid
            hide = ((opening | dark) & ~backing) | (ball & ~opening & ~cur)
            d[hide] = 0.0        # they stay put while the lid closes, then the switch removes them
            d[backing] = 0.0
            hide_d[hide] = HIDE_M
            # curtain: [up, up + H] -> [lo, up + H]; z: stay in front of the eye surface (frontmost opening splats)
            z_front = np.full(len(sp), -1.0)
            for xb in np.unique(np.round(sp[opening, 0] / 0.002)):
                colm = np.abs(sp[:, 0] / 0.002 - xb) <= 1.0
                if (opening & colm).any():
                    z_front[colm] = np.maximum(z_front[colm], sp[opening & colm, 2].max())
            yt = up + CURTAIN_H
            ny = lo + (sp[:, 1] - up) * (yt - lo) / (yt - up)
            nz = np.maximum(sp[:, 2], z_front + 0.001)
            tgt_d = np.stack([np.zeros(len(sp)), ny - sp[:, 1], nz - sp[:, 2]], 1).astype(np.float32)
            d[cur] = tgt_d[cur]
            # lower lid: band [lo - LOWER_H, lo] stretches up so its top reaches lo + LOWER_RISE * (up - lo), just behind
            # the upper curtain: a second skin layer where the stretched upper lid is thinnest
            low = front & (sp[:, 1] < lo - 0.0005) & (sp[:, 1] >= lo - LOWER_H) & ~hide
            yb, ytop = lo - LOWER_H, lo + LOWER_RISE * (up - lo)
            ly = yb + (sp[:, 1] - yb) * (ytop - yb) / (lo - yb)
            lz = np.maximum(sp[:, 2], z_front + 0.0005)
            low_d = np.stack([np.zeros(len(sp)), ly - sp[:, 1], lz - sp[:, 2]], 1).astype(np.float32)
            d[low] = low_d[low]
            n_low = int(low.sum())
            n_hide, n_cur = int(hide.sum()), int(cur.sum())
        # store the new targets densely (drop sparse), with the min/max glTF requires for POSITION targets
        for ai_, arr in ((ai, d), (tgt("eyeWide" + side), hide_d)):
            off = len(bin_) + (-len(bin_)) % 4
            bin_ += bytes(off - len(bin_)) + arr.astype("<f4").tobytes()
            j["bufferViews"].append({"buffer": 0, "byteOffset": off, "byteLength": arr.size * 4})
            a = j["accessors"][ai_]
            a.pop("sparse", None)
            a.update(bufferView=len(j["bufferViews"]) - 1, byteOffset=0, min=arr.min(0).tolist(), max=arr.max(0).tolist())
        print(f"eyeBlink{side}: eye centre {centre.round(4).tolist()}, {int(ball.sum())} eyeball vertices, "
              f"hide-switch splats {n_hide} (eyeWide{side}), curtain splats {n_cur}, lower-lid splats {n_low}")
    j.setdefault("extras", {})["blink_patch"] = {"push_m": PUSH_M.tolist(), "radius_m": RADIUS_M,
                                                 "curtain_m": [HALF_W, Y_LOW, Y_LASH, CURTAIN_H] if ply is not None else None}
    write_glb(dst, j, bin_)
    print("wrote", dst)


if __name__ == "__main__":
    main()
