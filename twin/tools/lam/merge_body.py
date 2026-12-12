"""Combine two LAM heads of the same person: face, hair and neck from one, shoulders/chest from another.

Every LAM head has one Gaussian per subdivided FLAME vertex (same order for all heads), so a per-vertex blend works.
Inside an oval around the face (template space, below the eye line only) the splats come from --head; outside it they
come from --body; in between, the attributes are blended (offset, colour, opacity, scale; rotation from the dominant one).

Usage (WSL, LAM env):
  source ~/lam/env.sh
  python <twin>/tools/lam/merge_body.py --head closeup_t03 --body retake_t22 --out closeup_t03_body22
Writes <twin>/output/heads/<out>/{offset.ply, shape_param.npy (from --head), ref_input.png, merge_weights.json};
then export it with tools/lam/export_web_avatar.py --name <out>.
"""
import argparse
import json
import shutil
import sys
from pathlib import Path

DEMO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(DEMO / "tools" / "lam"))
import build_head as bh  # chdirs into ~/lam/LAM and sets up sys.path

import numpy as np
import torch
from omegaconf import OmegaConf
from plyfile import PlyData


def template_vertices(flame):
    """Subdivided FLAME template positions (the order of the Gaussians)."""
    from pytorch3d.structures import Meshes
    mesh = Meshes(flame.v_template.float().cpu()[None], flame.faces.long().cpu()[None])
    for sub in (flame.subdivider_cpu_list if flame.subdivide_num > 0 else []):
        mesh = sub(mesh)
    return mesh.verts_packed().numpy()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--head", required=True, help="head folder in output/heads: face, hair, neck")
    ap.add_argument("--body", required=True, help="head folder in output/heads: shoulders and chest")
    ap.add_argument("--out", required=True)
    ap.add_argument("--oval", type=float, nargs=4, default=[0.0, 0.035, 0.095, 0.135],
                    help="cx, cy (relative to the mouth centre), rx, ry in metres")
    ap.add_argument("--blend", type=float, nargs=2, default=[0.9, 1.15], help="oval radii: all head .. all body")
    ap.add_argument("--clash", type=float, default=0.15,
                    help="below the chin, a bluish --head splat whose colour differs from --body by more than this "
                         "comes from --body (the new photo's collar)")
    args = ap.parse_args()
    sys.argv[:] = sys.argv[:1]

    heads = DEMO / "output" / "heads"
    out = heads / args.out
    out.mkdir(parents=True, exist_ok=True)

    cfg = OmegaConf.load(bh.CFG_PATH)
    model = bh.build_model(cfg)
    v = template_vertices(model.renderer.flame_model)
    A = PlyData.read(str(heads / args.head / "offset.ply"))
    B = PlyData.read(str(heads / args.body / "offset.ply"))
    a, b = A["vertex"].data, B["vertex"].data
    assert len(a) == len(b) == len(v), (len(a), len(b), len(v))
    # where each splat actually sits: template point + its offset (LAM builds the shoulders by pushing neck-edge
    # splats far out, so the template alone has no shoulders). Use the mean of both heads' positions.
    off = (np.stack([a["x"], a["y"], a["z"]], 1) + np.stack([b["x"], b["y"], b["z"]], 1)) / 2
    print("offset length (mm): median %.1f, p99 %.1f, max %.1f" % tuple(np.percentile(np.linalg.norm(off, axis=1),
                                                                                      [50, 99, 100]) * 1000))
    mouth = v[3533]  # inner upper-lip midpoint (same index as web/mouth_layer.js)
    v = v + off
    cx, cy, rx, ry = args.oval
    qx = (v[:, 0] - (mouth[0] + cx)) / rx
    qy = np.minimum(v[:, 1] - (mouth[1] + cy), 0.0) / ry
    d = np.sqrt(qx ** 2 + qy ** 2)
    t = np.clip((d - args.blend[0]) / (args.blend[1] - args.blend[0]), 0, 1)
    wb = t * t * (3 - 2 * t)  # weight of the body head
    # clothing of the --head photo that reaches into the oval below the chin (e.g. a collar of another colour): when
    # the two heads disagree strongly in colour there, the body head wins
    below_chin = v[:, 1] < mouth[1] - 0.045
    ca = np.stack([a["f_dc_0"], a["f_dc_1"], a["f_dc_2"]], 1)
    cb = np.stack([b["f_dc_0"], b["f_dc_1"], b["f_dc_2"]], 1)
    clash = below_chin & (np.abs(ca - cb).max(1) > args.clash) & (ca[:, 2] > ca[:, 0] + 0.03)  # bluish in --head
    wb = np.where(clash, np.maximum(wb, 1.0), wb)
    print(f"collar splats taken from --body: {int(clash.sum())}")

    m = a.copy()
    for name in a.dtype.names:
        if name.startswith("rot_"):
            continue
        m[name] = (1 - wb) * a[name] + wb * b[name]
    rot_from_b = wb > 0.5
    for k in range(4):
        m[f"rot_{k}"] = np.where(rot_from_b, b[f"rot_{k}"], a[f"rot_{k}"])
    A["vertex"].data = m
    A.write(str(out / "offset.ply"))

    shutil.copy(heads / args.head / "shape_param.npy", out / "shape_param.npy")
    if (heads / args.head / "ref_input.png").exists():
        shutil.copy(heads / args.head / "ref_input.png", out / "ref_input.png")
    info = {"head": args.head, "body": args.body, "oval": args.oval, "blend": args.blend,
            "from_head": int((wb < 0.01).sum()), "from_body": int((wb > 0.99).sum()),
            "blended": int(((wb >= 0.01) & (wb <= 0.99)).sum())}
    (out / "merge_weights.json").write_text(json.dumps(info, indent=1))
    print(json.dumps(info))


if __name__ == "__main__":
    main()
