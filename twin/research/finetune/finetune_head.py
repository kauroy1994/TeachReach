"""Head fine-tune, step 2: refine a one-photo LAM head on tracked frames of the teacher's own video.

The LAM network predicts one Gaussian per FLAME vertex (offset, colour, opacity, scale, rotation) from one photo. Here those
Gaussians become free parameters and are fitted to many video frames (other head angles, open mouth), together with a
small per-frame correction of the tracked FLAME pose/jaw/expression. The result has the same layout as before
(offset.ply + shape_param.npy), so tools/lam/export_web_avatar.py and the web player work unchanged.

Usage (WSL, LAM env), after prep_track_video.py:
  source ~/lam/env.sh
  python <twin>/tools/finetune/finetune_head.py --name retake_t22 [--iters 4000]
Writes Demo/output/heads/<name>_ft/: offset.ply, shape_param.npy, probe_sheet.jpg (before/after), frames_compare.jpg,
metrics.json.
"""
import argparse
import json
import math
import os
import random
import sys
import time
from pathlib import Path

DEMO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(DEMO / "tools" / "lam"))
import build_head as bh  # chdirs into ~/lam/LAM and sets up sys.path

import cv2
import numpy as np
import torch
import torch.nn.functional as F
from omegaconf import OmegaConf
from PIL import Image

from lam.models.rendering.gaussian_model import GaussianModel
from lam.runners.infer.head_utils import prepare_motion_seqs

POSE_KEYS = ("rotation", "translation", "jaw_pose", "neck_pose", "expr")
DELTA_LR = {"rotation": 2e-4, "translation": 1e-4, "jaw_pose": 1e-3, "neck_pose": 2e-4, "expr": 5e-3}
DELTA_W = {"rotation": 1e2, "translation": 1e3, "jaw_pose": 1e1, "neck_pose": 1e2, "expr": 1e-3}


def ssim(a, b, w=11):
    """a, b: [B, 3, H, W] in [0, 1]; returns the SSIM map mean."""
    g = torch.exp(-((torch.arange(w, device=a.device) - w // 2) ** 2) / (2 * 1.5 ** 2))
    g = (g / g.sum())
    k = (g[:, None] * g[None, :]).expand(3, 1, w, w)
    mu_a, mu_b = F.conv2d(a, k, padding=w // 2, groups=3), F.conv2d(b, k, padding=w // 2, groups=3)
    sa = F.conv2d(a * a, k, padding=w // 2, groups=3) - mu_a ** 2
    sb = F.conv2d(b * b, k, padding=w // 2, groups=3) - mu_b ** 2
    sab = F.conv2d(a * b, k, padding=w // 2, groups=3) - mu_a * mu_b
    c1, c2 = 0.01 ** 2, 0.03 ** 2
    return ((2 * mu_a * mu_b + c1) * (2 * sab + c2)) / ((mu_a ** 2 + mu_b ** 2 + c1) * (sa + sb + c2))


def eyeball_vertices(flame):
    """Indices of the subdivided-mesh vertices that lie on the eyeballs (kept frozen: gaze is not tracked)."""
    from pytorch3d.structures import Meshes
    vid = flame.mask.get_vid_by_region(["left_eyeball", "right_eyeball"])
    m = torch.zeros(flame.v_template.shape[0], 1)
    m[vid] = 1.0
    mesh = Meshes(flame.v_template.float().cpu()[None], flame.faces.long().cpu()[None])
    for sub in (flame.subdivider_cpu_list if flame.subdivide_num > 0 else []):
        mesh, m = sub(mesh, feats=m)  # midpoints get the mean of their edge ends
        m = m.reshape(-1, 1)
    return torch.nonzero(m[:, 0] > 0.99).squeeze(1)


class Head:
    """Free Gaussian parameters in pre-activation form (same activations as LAM's GSLayer)."""

    def __init__(self, gs, frozen):
        self.offset = gs.offset.detach().clone().requires_grad_(True)
        op = gs.opacity.detach().clamp(1e-4, 1 - 1e-4)
        self.op_logit = torch.log(op / (1 - op)).requires_grad_(True)
        self.log_scale = torch.log(gs.scaling.detach().clamp(min=1e-6)).requires_grad_(True)
        self.rot = gs.rotation.detach().clone().requires_grad_(True)
        self.rgb = gs.shs.detach().clone().reshape(gs.shs.shape[0], 3).requires_grad_(True)
        self.offset0 = self.offset.detach().clone()
        self.rgb0 = self.rgb.detach().clone()
        self.frozen = frozen
        self.gscale = None  # per-Gaussian gradient scale [N, 1] (front of the face anchored to the photo)

    def params(self):
        return [self.offset, self.op_logit, self.log_scale, self.rot, self.rgb]

    def model(self, qp, clip_scaling):
        return GaussianModel(xyz=qp + self.offset, opacity=torch.sigmoid(self.op_logit),
                             rotation=F.normalize(self.rot, dim=-1),
                             scaling=torch.exp(self.log_scale).clamp(max=clip_scaling),
                             shs=self.rgb.clamp(0, 1).unsqueeze(1), offset=self.offset)

    def zero_frozen_grads(self):
        for p in self.params():
            if p.grad is not None:
                p.grad[self.frozen] = 0
                if self.gscale is not None:
                    p.grad.mul_(self.gscale)


def render_one(renderer, gs, qp, fp, c2w, intr, hw, bg):
    out = renderer.forward_animate_gs([gs], qp, fp, c2w, intr, hw, hw, bg)
    return out["comp_rgb"][0, 0], out["comp_mask"][0, 0]  # [3, H, W], [1, H, W]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--name", required=True)
    ap.add_argument("--iters", type=int, default=4000)
    ap.add_argument("--batch", type=int, default=4)
    ap.add_argument("--w-offset", type=float, default=10.0)
    ap.add_argument("--lr-offset", type=float, default=1e-4)
    ap.add_argument("--w-rgb", type=float, default=0.5)
    ap.add_argument("--ref-prob", type=float, default=0.15, help="chance to add the reference frame to each batch")
    ap.add_argument("--out", default=None)
    ap.add_argument("--anchor-front", type=float, default=0.0,
                    help="gradient scale for Gaussians facing the camera in the photo (0 = keep them as LAM made them, "
                         "1 = no anchoring); sides and back always learn")
    ap.add_argument("--exclude", default=None, help="text file of frame indices to skip (phone or hand over the face)")
    ap.add_argument("--w-prior", type=float, default=0.0,
                    help="weight of the prior-view loss: at the probe's novel angles (eye level, sides, jaw open) the "
                         "low-passed render must stay close to the original head (stops view-specific overfitting)")
    ap.add_argument("--color-only", action="store_true",
                    help="train colour and small position shifts only; opacity, size and shape stay as LAM made them "
                         "(the web renderer handles stacks of faint splats differently from LAM's rasteriser)")
    ap.add_argument("--random-bg", action="store_true",
                    help="random background colour per training sample, so splats cannot hide by matching white")
    ap.add_argument("--prior-res", type=int, default=64, help="resolution the prior-view comparison is made at")
    ap.add_argument("--dry", action="store_true", help="only write per-frame start error (errors.json + worst.jpg)")
    args = ap.parse_args()
    sys.argv[:] = sys.argv[:1]
    torch.manual_seed(0); random.seed(0)

    head_dir = DEMO / "output" / "heads" / args.name
    out = DEMO / "output" / "heads" / (args.out or f"{args.name}_ft")
    out.mkdir(parents=True, exist_ok=True)
    work = Path(os.path.expanduser(f"~/lam/work/ft_{args.name}"))
    exp = work / "export"
    t_start = time.perf_counter()

    cfg = OmegaConf.load(bh.CFG_PATH)
    hw = int(cfg.dataset.render_image.high)
    model = bh.build_model(cfg)
    for p in model.parameters():
        p.requires_grad_(False)
    R = model.renderer
    clip_scaling = float(cfg.model.gs_clip_scaling) if "gs_clip_scaling" in cfg.model else 0.01

    # 1. the LAM prediction from the original photo = starting point
    betas = torch.from_numpy(np.load(head_dir / "shape_param.npy")).float().reshape(1, -1).cuda()
    ref = np.asarray(Image.open(head_dir / "ref_input.png").convert("RGB"), dtype=np.float32) / 255.0
    image = torch.from_numpy(ref).permute(2, 0, 1)[None, None].cuda()
    with torch.no_grad():
        qp, fd = R.get_query_points({"betas": betas}, device=image.device)
        latent, feats = model.forward_latent_points(image[:, 0], camera=None, query_points=qp)
        from einops import rearrange
        fb = rearrange(feats, "b (h w) c -> b c h w", h=int(math.sqrt(feats.shape[1])))
        gs_list, qp, _, _ = R.forward_gs(gs_hidden_features=latent, query_points=qp, flame_data={"betas": betas},
                                         additional_features={"image_feats": feats, "image": image[:, 0],
                                                              "image_feats_bchw": fb})
    gs0 = gs_list[0]
    frozen = eyeball_vertices(R.flame_model).cuda()
    print(f"{gs0.xyz.shape[0]} Gaussians, {len(frozen)} on the eyeballs (frozen)")
    head = Head(gs0, frozen)
    if args.anchor_front < 1.0:
        from pytorch3d.structures import Meshes
        nrm = Meshes(qp[0][None].float(), torch.from_numpy(R.flame_model.face_upsampled).long().cuda()[None]
                     ).verts_normals_packed()
        front = ((nrm[:, 2] - 0.2) / 0.3).clamp(0, 1)  # 0 at nz<=0.2 (sides), 1 at nz>=0.5 (front)
        head.gscale = (1 - front * (1 - args.anchor_front))[:, None]
        print(f"anchored front Gaussians: {int((front > 0.99).sum())} fully, {int(((front > 0) & (front < 1)).sum())} partly")

    # 2. tracked frames
    seq = prepare_motion_seqs(str(exp / "flame_param"), None, save_root=str(work), fps=30, bg_color=1.,
                              aspect_standard=1.0, enlarge_ratio=[1.0, 1, 0], render_image_res=hw, multiply=16,
                              need_mask=False, vis_motion=False, shape_param=betas[0].cpu(), test_sample=False)
    frames_meta = sorted(json.load(open(exp / "transforms.json"))["frames"], key=lambda x: x["flame_param_path"])
    n = len(frames_meta)
    tgt, msk = [], []
    for fm in frames_meta:
        ip = exp / fm["file_path"]
        mp = exp / fm["file_path"].replace("images/", "fg_masks/")
        sm = work / "seq" / "mask" / (Path(fm["file_path"]).stem.split("_")[0] + ".png")
        if sm.exists():   # the real matte (prep_track_video.py writes all-white fg/alpha maps for the tracker)
            mp = sm
        img = cv2.resize(cv2.imread(str(ip))[:, :, ::-1], (hw, hw), interpolation=cv2.INTER_AREA)
        tgt.append(torch.from_numpy(img.astype(np.float32) / 255.0).permute(2, 0, 1))
        m = cv2.imread(str(mp), cv2.IMREAD_GRAYSCALE) if mp.exists() else np.full(img.shape[:2], 255, np.uint8)
        msk.append(torch.from_numpy(cv2.resize(m, (hw, hw)).astype(np.float32) / 255.0)[None])
    tgt, msk = torch.stack(tgt).cuda(), torch.stack(msk).cuda()
    c2ws, intrs = seq["render_c2ws"].cuda(), seq["render_intrs"].cuda()
    bg = seq["render_bg_colors"].cuda()
    fp_all = {k: v.cuda() for k, v in seq["flame_params"].items()}
    excl = set()
    if args.exclude and Path(args.exclude).exists():
        excl = {int(x) for x in Path(args.exclude).read_text().split()}
    val = [i for i in range(1, n) if i % 10 == 5 and i not in excl]
    train = [i for i in range(n) if i not in val and i not in excl]
    print(f"{n} frames ({len(train)} train, {len(val)} held out), render {hw}px")

    def frame_fp(i, deltas=None):
        fp = {k: v[:, i:i + 1] for k, v in fp_all.items() if k != "betas"}
        fp["betas"] = betas
        if deltas is not None:
            for k in POSE_KEYS:
                fp[k] = fp[k] + deltas[k][i][None, None]
        return fp

    def render_frame(i, gs, deltas=None, bgc=None):
        b = bg[:, i:i + 1] if bgc is None else bg[:, i:i + 1] * 0 + bgc
        return render_one(R, gs, qp[0], frame_fp(i, deltas), c2ws[:, i:i + 1], intrs[:, i:i + 1], hw, b)

    # loss region per frame: around the initial head render (head + hair + neck), so the body is ignored
    region = []
    with torch.no_grad():
        g = head.model(qp[0], clip_scaling)
        for i in range(n):
            _, a = render_frame(i, g)
            r = F.max_pool2d((a > 0.3).float()[None], 31, stride=1, padding=15)[0]
            region.append(r)
    region = torch.stack(region)

    def psnr_on(ids, gs, deltas=None):
        vals = []
        with torch.no_grad():
            for i in ids:
                rgb, _ = render_frame(i, gs, deltas)
                m = region[i]
                mse = (((rgb - tgt[i]) ** 2) * m).sum() / (m.sum() * 3)
                vals.append(float(-10 * torch.log10(mse)))
        return float(np.mean(vals))

    g = head.model(qp[0], clip_scaling)
    if args.dry:
        errs = []
        with torch.no_grad():
            for i in range(n):
                rgb, _ = render_frame(i, g)
                m = region[i]
                errs.append(float((torch.abs(rgb - tgt[i]) * m).sum() / (m.sum() * 3)))
        (work / "errors.json").write_text(json.dumps(errs))
        worst = np.argsort(errs)[::-1][:48]
        tiles = []
        for i in worst:
            t = (tgt[i].permute(1, 2, 0).cpu().numpy() * 255).astype(np.uint8)
            t = cv2.resize(t, (192, 192)).copy()
            cv2.putText(t, str(int(i)), (4, 20), cv2.FONT_HERSHEY_SIMPLEX, 0.6, (255, 0, 0), 2)
            tiles.append(t)
        rows = [np.hstack(tiles[r:r + 8]) for r in range(0, len(tiles), 8)]
        Image.fromarray(np.vstack(rows)).save(work / "worst.jpg", quality=88)
        print("worst frames:", [int(i) for i in worst])
        return
    metrics = {"frames": n, "psnr_before_train": psnr_on(train[::5], g), "psnr_before_heldout": psnr_on(val, g)}
    print(json.dumps(metrics))
    with torch.no_grad():
        before = {i: render_frame(i, g)[0].clamp(0, 1).cpu() for i in [0] + val[:: max(1, len(val) // 5)][:5]}

    # probe cameras (novel views), used by the prior-view loss and the final sheet
    motion_dir = "./assets/sample_motion/export/Look_In_My_Eyes/flame_param"
    mseq = prepare_motion_seqs(motion_dir, None, save_root=str(work), fps=30, bg_color=1., aspect_standard=1.0,
                               enlarge_ratio=[1.0, 1, 0], render_image_res=hw, multiply=16, need_mask=False,
                               vis_motion=False, shape_param=betas[0].cpu(), test_sample=False, cross_id=False,
                               src_driven=[args.name, "probe"])
    probe, labels = bh.probe_sequence(mseq)
    n_probe = probe["render_c2ws"].shape[1]

    def render_probe(gg, i):
        fp = {k: v[:, i:i + 1].cuda() for k, v in probe["flame_params"].items() if k != "betas"}
        fp["betas"] = betas
        return render_one(R, gg, qp[0], fp, probe["render_c2ws"][:, i:i + 1].cuda(),
                          probe["render_intrs"][:, i:i + 1].cuda(), hw, probe["render_bg_colors"][:, i:i + 1].cuda())

    lowpass = lambda x: F.adaptive_avg_pool2d(x[None], args.prior_res)[0]
    prior = None
    if args.w_prior > 0:
        with torch.no_grad():
            g_b = Head(gs0, frozen).model(qp[0], clip_scaling)
            prior = torch.stack([lowpass(render_probe(g_b, i)[0]) for i in range(n_probe)])
        print(f"prior views: {n_probe} probe frames at {args.prior_res}px, weight {args.w_prior}")

    # 3. optimise
    deltas = {k: torch.zeros(n, fp_all[k].shape[-1], device="cuda", requires_grad=True) for k in POSE_KEYS}
    groups = [{"params": [head.offset], "lr": args.lr_offset}, {"params": [head.rgb], "lr": 4e-3}]
    if not args.color_only:
        groups += [{"params": [head.op_logit], "lr": 2e-2}, {"params": [head.log_scale], "lr": 4e-3},
                   {"params": [head.rot], "lr": 2e-3}]
    opt = torch.optim.Adam(groups + [{"params": [deltas[k]], "lr": DELTA_LR[k]} for k in POSE_KEYS])
    sched = torch.optim.lr_scheduler.LambdaLR(opt, lambda s: 1.0 if s < args.iters * 0.6 else 0.3)
    t0 = time.perf_counter()
    for it in range(args.iters):
        ids = random.sample(train, args.batch)
        if random.random() < args.ref_prob:
            ids[0] = 0
        g = head.model(qp[0], clip_scaling)
        loss_img = 0.0
        for i in ids:
            t = tgt[i]
            if args.random_bg:   # targets are matted on white: swap the white for a random colour
                bgc = torch.rand(3, device="cuda")
                t = t - (1 - msk[i]) * (1 - bgc[:, None, None])
                rgb, _ = render_frame(i, g, deltas, bgc)
            else:
                rgb, _ = render_frame(i, g, deltas)
            m = region[i]
            l1 = (torch.abs(rgb - t) * m).sum() / (m.sum() * 3)
            ds = ((1 - ssim(rgb[None], t[None]))[0] * m).sum() / (m.sum() * 3)
            loss_img = loss_img + (0.8 * l1 + 0.2 * ds) / len(ids)
        if prior is not None:
            j = random.randrange(n_probe)
            loss_img = loss_img + args.w_prior * torch.abs(lowpass(render_probe(g, j)[0]) - prior[j]).mean()
        reg = args.w_offset * ((head.offset - head.offset0) ** 2).sum(-1).mean() * 1e2
        reg = reg + args.w_rgb * ((head.rgb - head.rgb0) ** 2).mean()
        for k in POSE_KEYS:
            reg = reg + DELTA_W[k] * (deltas[k][ids] ** 2).mean()
        loss = loss_img + reg
        opt.zero_grad(set_to_none=True)
        loss.backward()
        head.zero_frozen_grads()
        for k in POSE_KEYS:
            if deltas[k].grad is not None:
                deltas[k].grad[0] = 0  # the reference frame keeps its tracked pose
        opt.step(); sched.step()
        if it % 250 == 0 or it == args.iters - 1:
            el = time.perf_counter() - t0
            print(f"it {it:5d}  img {float(loss_img):.4f}  reg {float(reg):.4f}  "
                  f"offset drift {float((head.offset - head.offset0).norm(dim=-1).mean())*1000:.2f} mm  {el:.0f}s",
                  flush=True)

    g = head.model(qp[0], clip_scaling)
    metrics.update({"psnr_after_train": psnr_on(train[::5], g, deltas), "psnr_after_heldout": psnr_on(val, g),
                    "iters": args.iters, "train_s": round(time.perf_counter() - t0, 1)})
    with torch.no_grad():   # drift from the original head at the probe's novel views (low-passed; lower = closer)
        g_b = Head(gs0, frozen).model(qp[0], clip_scaling)
        metrics["probe_drift_l1"] = float(np.mean([float(torch.abs(lowpass(render_probe(g, i)[0]) -
                                                                  lowpass(render_probe(g_b, i)[0])).mean())
                                                   for i in range(0, n_probe, 6)]))

    # 4. save in the same layout as build_head.py
    with torch.no_grad():
        final = GaussianModel(xyz=g.xyz.detach(), opacity=g.opacity.detach(), rotation=g.rotation.detach(),
                              scaling=g.scaling.detach(), shs=g.shs.detach(), offset=g.offset.detach())
    final.save_ply(str(out / "offset.ply"), rgb2sh=False, offset2xyz=True)
    np.save(out / "shape_param.npy", betas[0].cpu().numpy())
    Image.fromarray((ref * 255).astype(np.uint8)).save(out / "ref_input.png")

    # 5. pictures: held-out frames (target | before | after) and the controlled probe (before / after)
    with torch.no_grad():
        rows = []
        for i, b in before.items():
            a = render_frame(i, g)[0].clamp(0, 1).cpu()
            row = torch.cat([tgt[i].cpu(), b, a], 2).permute(1, 2, 0).numpy()
            rows.append((row * 255).astype(np.uint8))
        sheet = np.ascontiguousarray(np.vstack(rows))
        for j, lab in enumerate(["video frame", "before", "after"]):
            cv2.putText(sheet, lab, (j * hw + 8, 28), cv2.FONT_HERSHEY_SIMPLEX, 0.8, (200, 0, 0), 2)
        Image.fromarray(sheet).resize((sheet.shape[1] * 3 // 4, sheet.shape[0] * 3 // 4)).save(
            out / "frames_compare.jpg", quality=90)

        pick = ["front", "yaw_+25", "yaw_-25", "pitch_+12", "jaw_open"]
        sheet_rows = []
        g_before = Head(gs0, frozen).model(qp[0], clip_scaling)
        for gg in (g_before, g):
            ims = []
            for lab in pick:
                i = labels[lab]
                fp = {k: v[:, i:i + 1].cuda() for k, v in probe["flame_params"].items() if k != "betas"}
                fp["betas"] = betas
                rgb, a = render_one(R, gg, qp[0], fp, probe["render_c2ws"][:, i:i + 1].cuda(),
                                    probe["render_intrs"][:, i:i + 1].cuda(), hw,
                                    probe["render_bg_colors"][:, i:i + 1].cuda())
                ims.append((rgb.clamp(0, 1).permute(1, 2, 0).cpu().numpy() * 255).astype(np.uint8))
            sheet_rows.append(np.hstack([cv2.resize(x, (384, 384)) for x in ims]))
        sheet = np.ascontiguousarray(np.vstack(sheet_rows))
        for j, lab in enumerate(pick):
            cv2.putText(sheet, lab, (j * 384 + 8, 28), cv2.FONT_HERSHEY_SIMPLEX, 0.8, (200, 0, 0), 2)
        cv2.putText(sheet, "before", (8, 384 - 12), cv2.FONT_HERSHEY_SIMPLEX, 0.8, (0, 0, 200), 2)
        cv2.putText(sheet, "after", (8, 768 - 12), cv2.FONT_HERSHEY_SIMPLEX, 0.8, (0, 0, 200), 2)
        Image.fromarray(sheet).save(out / "probe_sheet.jpg", quality=92)

    metrics["total_s"] = round(time.perf_counter() - t_start, 1)
    metrics["peak_vram_gib"] = round(torch.cuda.max_memory_allocated() / 2 ** 30, 2)
    (out / "metrics.json").write_text(json.dumps(metrics, indent=1))
    print(json.dumps(metrics, indent=1))
    print("outputs in", out)


if __name__ == "__main__":
    main()
