"""Clean the fuzzy outline of a LAM head for the web player's dark background.

Two kinds of Gaussians are made invisible (opacity ~0; the splat count and order stay as in every other head file):
  --haze:       large, nearly transparent Gaussians LAM spreads around uncertain edges
                (opacity < --max-opacity and largest scale > --min-scale-mm)
  --light-rim:  light grey/white, not fully opaque Gaussians in the hair and body areas: the source photo's white
                matting background baked into the outline (thin light rim around the hair, pale glows). Skin is pink,
                not grey, and the eyes/mouth lie between the two areas, so they are not touched.

Usage (WSL, LAM env: the light-rim test needs the FLAME template):
  source ~/lam/env.sh
  python <twin>/tools/lam/clean_haze.py --src closeup_t03_body22b --out <name> --light-rim [--haze]
Then export: tools/lam/export_web_avatar.py --name <out> (and copy the source head's json to web/assets/<out>.json).
"""
import argparse
import json
import shutil
import sys
from pathlib import Path

import numpy as np
from plyfile import PlyData

DEMO = Path(__file__).resolve().parents[2]


def template_positions(v_offset):
    sys.path.insert(0, str(DEMO / "tools" / "lam"))
    import build_head as bh  # chdirs into ~/lam/LAM and sets up sys.path
    from omegaconf import OmegaConf
    from merge_body import template_vertices
    sys.argv[:] = sys.argv[:1]
    model = bh.build_model(OmegaConf.load(bh.CFG_PATH))
    v = template_vertices(model.renderer.flame_model)
    return v + v_offset, v[3533]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--src", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--haze", action="store_true")
    ap.add_argument("--max-opacity", type=float, default=0.05)
    ap.add_argument("--min-scale-mm", type=float, default=5.0)
    ap.add_argument("--light-rim", action="store_true")
    ap.add_argument("--rim-brightness", type=float, default=0.45, help="mean RGB above this ...")
    ap.add_argument("--rim-saturation", type=float, default=0.10, help="... and max-min RGB below this = grey/white")
    ap.add_argument("--rim-max-opacity", type=float, default=0.9)
    ap.add_argument("--jaw-sides", action="store_true",
                    help="drop faint splats at the sides of the jaw and neck (soft halo / smear at the silhouette)")
    ap.add_argument("--side-band", type=float, nargs=2, default=[-0.08, 0.02], help="y range relative to the mouth (m)")
    ap.add_argument("--side-x", type=float, default=0.05, help="|x| beyond this (m) counts as the side")
    ap.add_argument("--side-max-opacity", type=float, default=0.3)
    ap.add_argument("--side-streak", type=float, default=0.0,
                    help="also drop side splats longer than 3 mm with max/min scale above this (0 = off)")
    ap.add_argument("--hair-above", type=float, default=0.060, help="hair area: y above the mouth by this (m)")
    ap.add_argument("--body-below", type=float, default=0.070, help="body area: y below the mouth by this (m)")
    args = ap.parse_args()
    heads = DEMO / "output" / "heads"
    src, out = heads / args.src, heads / args.out
    out.mkdir(parents=True, exist_ok=True)

    ply = PlyData.read(str(src / "offset.ply"))
    v = ply["vertex"].data
    op = 1 / (1 + np.exp(-v["opacity"]))
    drop = np.zeros(len(v), bool)
    info = {"src": args.src, "total": int(len(v))}
    if args.haze:
        mx = np.exp(np.stack([v[f"scale_{i}"] for i in range(3)], 1)).max(1) * 1000
        h = (op < args.max_opacity) & (mx > args.min_scale_mm)
        drop |= h
        info["n_haze"] = int(h.sum())
    if args.light_rim:
        pos, mouth = template_positions(np.stack([v["x"], v["y"], v["z"]], 1))
        rgb = np.stack([v["f_dc_0"], v["f_dc_1"], v["f_dc_2"]], 1)
        grey = (rgb.mean(1) > args.rim_brightness) & (rgb.max(1) - rgb.min(1) < args.rim_saturation)
        area = (pos[:, 1] > mouth[1] + args.hair_above) | (pos[:, 1] < mouth[1] - args.body_below)
        r = grey & area & (op < args.rim_max_opacity)
        # light bluish splats below the nose: background/collar colour at the jaw line (skin is never bluish; the
        # eyes are above this line)
        blue = (rgb[:, 2] > rgb[:, 0] + 0.02) & (rgb.mean(1) > 0.30) & (pos[:, 1] < mouth[1] + 0.010)
        drop |= r | blue
        info["n_light_rim"] = int(r.sum())
        info["n_bluish_jaw"] = int(blue.sum())
    if args.jaw_sides:
        if not args.light_rim:
            pos, mouth = template_positions(np.stack([v["x"], v["y"], v["z"]], 1))
        rel = pos - mouth
        j = ((rel[:, 1] > args.side_band[0]) & (rel[:, 1] < args.side_band[1]) & (np.abs(rel[:, 0]) > args.side_x)
             & (op < args.side_max_opacity))
        if args.side_streak > 0:   # needle-shaped splats at the side (thin dark streaks outside the cheek), any opacity
            sc = np.exp(np.stack([v[f"scale_{i}"] for i in range(3)], 1))
            j |= ((rel[:, 1] > args.side_band[0]) & (rel[:, 1] < args.side_band[1]) & (np.abs(rel[:, 0]) > args.side_x)
                  & (sc.max(1) / sc.min(1) > args.side_streak) & (sc.max(1) > 0.003))
        drop |= j
        info["n_jaw_sides"] = int(j.sum())
    v["opacity"][drop] = -12.0  # sigmoid -> 6e-6: invisible
    ply.write(str(out / "offset.ply"))
    for f in ("shape_param.npy", "ref_input.png"):
        if (src / f).exists():
            shutil.copy(src / f, out / f)
    info.update({k: getattr(args, k) for k in vars(args) if k not in ("src", "out")})
    info["dropped"] = int(drop.sum())
    (out / "clean_haze.json").write_text(json.dumps(info, indent=1))
    print(json.dumps(info))


if __name__ == "__main__":
    main()
