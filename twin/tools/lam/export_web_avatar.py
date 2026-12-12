"""Export a built LAM head (output/heads/<name>) as the asset zip for the WebGL renderer in web/.

Same files as LAM's app_lam.py "OpenAvatarChat export" (offset.ply, skin.glb, animation.glb, vertex_order.json), but
without the Autodesk FBX SDK: tools/lam/fbx_ascii2bin.py converts the ASCII template instead.

Usage (Linux/WSL, LAM env):  source ~/lam/env.sh
  python <twin>/tools/lam/export_web_avatar.py --name <head> [--animation clips.glb]
Needs Blender 4.2 LTS and LAM's sample_oac template; tools/lam/wsl_setup_lam.sh (stage "export") installs both into
~/software/blender and ~/dl/sample_oac (override with BLENDER / SAMPLE_OAC).
Head-motion clips: --animation from tools/motion (your own video). Without it, the clips of the shipped head
web/assets/closeup_t03_j3.zip are reused (the patched renderer expects their 13-clip layout).
Writes: output/heads/<name>/web/<name>/... and web/assets/<name>.zip + <name>.json
"""
import argparse
import os
import shutil
import subprocess
import sys
import time
import zipfile
from pathlib import Path

import numpy as np
import torch

DEMO = Path(__file__).resolve().parents[2]
TOOLS = DEMO / "tools" / "lam"
BLENDER = Path(os.path.expanduser(os.environ.get("BLENDER", "~/software/blender/blender")))
OAC = Path(os.path.expanduser(os.environ.get("SAMPLE_OAC", "~/dl/sample_oac/sample_oac")))
SHIPPED_CLIPS = ("web/assets/closeup_t03_j3.zip", "closeup_t03_j3/animation.glb")


def run(cmd):
    r = subprocess.run(cmd, capture_output=True, text=True)
    tail = "\n".join((r.stdout + r.stderr).strip().splitlines()[-8:])
    if r.returncode != 0:
        raise RuntimeError(f"{cmd[0]} failed:\n{tail}")
    return r.stdout


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--name", required=True, help="folder in output/heads (must contain offset.ply, shape_param.npy)")
    ap.add_argument("--animation", default="",
                    help="head-motion clips from tools/motion/build_head_clips.py (default: the shipped head's clips)")
    args = ap.parse_args()
    sys.argv[:] = sys.argv[:1]

    head = DEMO / "output" / "heads" / args.name
    out = head / "web" / args.name
    out.mkdir(parents=True, exist_ok=True)
    work = Path(os.path.expanduser(f"~/lam/work/{args.name}/web"))
    work.mkdir(parents=True, exist_ok=True)
    t0 = time.perf_counter()
    if not args.animation:   # reuse the head-motion clips of the shipped head
        with zipfile.ZipFile(DEMO / SHIPPED_CLIPS[0]) as z:
            (work / "animation.glb").write_bytes(z.read(SHIPPED_CLIPS[1]))
        args.animation = str(work / "animation.glb")
    if not Path(args.animation).exists():
        raise SystemExit(f"missing {args.animation}: run tools/motion/track_head.py and build_head_clips.py first")
    for need, what in ((BLENDER, "Blender"), (OAC / "template_file.fbx", "LAM sample_oac template")):
        if not need.exists():
            raise SystemExit(f"{what} not found at {need}: run tools/lam/wsl_setup_lam.sh export")

    # 1. shaped FLAME mesh (20018 verts) from the head's betas
    sys.path.insert(0, str(TOOLS))
    from omegaconf import OmegaConf
    from build_head import CFG_PATH, build_model
    model = build_model(OmegaConf.load(CFG_PATH))
    shape = torch.from_numpy(np.load(head / "shape_param.npy")).float().cuda()
    if shape.dim() == 1:
        shape = shape.unsqueeze(0)
    obj = model.renderer.flame_model.save_shaped_mesh(shape, fd=str(work))
    del model
    torch.cuda.empty_cache()

    # 2. template ASCII FBX with our vertices -> binary FBX -> skin.glb (Blender)
    fbx = work / "skin_bin.fbx"
    print(run([sys.executable, str(TOOLS / "fbx_ascii2bin.py"), str(OAC / "template_file.fbx"), str(fbx), obj]).strip())
    rep = run([str(BLENDER), "--background", "--python", str(TOOLS / "blender_fbx2glb.py"), "--", str(fbx),
               str(out / "skin.glb")])
    print([l for l in rep.splitlines() if l.startswith("IMPORT_REPORT")][0][:300])
    # blinks must hide the eyes: eyeball vertices move back behind the closing lids
    print(run([sys.executable, str(TOOLS / "patch_skin_blink.py"), str(out / "skin.glb"),
               "--ply", str(head / "offset.ply")]).strip())

    # 3. vertex_order.json (LAM's Blender script, run from the LAM repo root)
    run([str(BLENDER), "--background", "--python", "tools/generateVertexIndices.py", "--", obj,
         str(out / "vertex_order.json")])

    # 4. Gaussians + the teacher's own head-motion clips
    shutil.copy(head / "offset.ply", out / "offset.ply")
    shutil.copy(args.animation, out / "animation.glb")

    # 5. zip: <name>/<files>, as LAM's export does
    zdir = DEMO / "web" / "assets"
    zdir.mkdir(parents=True, exist_ok=True)
    zpath = zdir / f"{args.name}.zip"
    with zipfile.ZipFile(zpath, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr(f"{args.name}/", "")  # the renderer finds the folder via this directory entry ("file fold is not found")
        for f in sorted(out.iterdir()):
            z.write(f, arcname=f"{args.name}/{f.name}")
    # 6. photo gaze: the head was rotated in the photo, so the baked-in eye contact points at the photo camera, not
    #    straight ahead. Head frame: FLAME rotation x (+ = chin down) puts the camera above, y (+ = turned to +x)
    #    puts it towards -x. The page places its camera along this direction (small-angle Euler approximation).
    import glob
    import json
    import math
    tracked = sorted(glob.glob(os.path.expanduser(f"~/lam/work/{args.name}/tracking/tracking/*/tracked_flame_params_0.npz")))
    if tracked:
        rot = np.load(tracked[-1], allow_pickle=False)["rotation"].ravel().astype(float)
        meta = {"photo_head_rotation_rad": [round(x, 4) for x in rot],
                "photo_gaze_deg": {"pitch": round(math.degrees(rot[0]), 2), "yaw": round(-math.degrees(rot[1]), 2)}}
        (zdir / f"{args.name}.json").write_text(json.dumps(meta, indent=1))
        print("photo gaze", meta["photo_gaze_deg"])
    for f in sorted(out.iterdir()):
        print(f"{f.name:20s} {f.stat().st_size / 1e6:7.2f} MB")
    print(f"zip {zpath} {zpath.stat().st_size / 1e6:.1f} MB, {time.perf_counter() - t0:.0f} s")


if __name__ == "__main__":
    main()
