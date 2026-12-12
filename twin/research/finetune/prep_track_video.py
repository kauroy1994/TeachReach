"""Head fine-tune, step 1: pick frames from the teacher's video and track FLAME on them with LAM's VHAP tracker.

Usage (WSL, LAM env):
  source ~/lam/env.sh
  python <twin>/tools/finetune/prep_track_video.py --name retake_t22 \
      --video <twin>/teacher/all_retaken.mp4 --ref 22.43 \
      --spans 10-50:1 51-152:0.5 161-218:0.5 222-250:0.2

--ref is the time of the photo the head was built from: it becomes frame 0, where VHAP fits the face shape.
--spans are start-end:step in seconds. One fixed crop box for all frames (one static camera, as VHAP assumes).
Writes ~/lam/work/ft_<name>/seq/{images,mask,alpha_maps,landmark2d}, tracks, and exports to ~/lam/work/ft_<name>/export
(flame_param/*.npz + transforms.json, the same layout as LAM's sample motions).
"""
import argparse
import os
import sys
import time
from pathlib import Path

LAM_DIR = os.path.expanduser("~/lam/LAM")
os.chdir(LAM_DIR)
sys.path.insert(0, LAM_DIR)

import cv2
import numpy as np
import torch
import torchvision


def frame_times(spans, ref):
    ts = [ref]
    for s in spans:
        rng, step = s.split(":")
        a, b = map(float, rng.split("-"))
        ts += list(np.arange(a, b, float(step)))
    out = []
    for t in ts:  # keep order, drop near-duplicates of the ref frame
        if t is ref or abs(t - ref) > 0.05:
            out.append(round(float(t), 3))
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--name", required=True)
    ap.add_argument("--video", required=True)
    ap.add_argument("--ref", type=float, required=True)
    ap.add_argument("--spans", nargs="+", required=True)
    ap.add_argument("--scale", type=float, default=1.65, help="crop box size relative to the head box (as LAM)")
    ap.add_argument("--skip-prep", action="store_true")
    args = ap.parse_args()
    sys.argv[:] = sys.argv[:1]

    work = Path(os.path.expanduser(f"~/lam/work/ft_{args.name}"))
    seq = work / "seq"
    for d in ["images", "mask", "alpha_maps", "landmark2d"]:
        (seq / d).mkdir(parents=True, exist_ok=True)

    from tools.flame_tracking_single_image import FlameTrackingSingleImage
    trk = FlameTrackingSingleImage(output_dir=str(work / "tracking_tmp"))

    if not args.skip_prep:
        t0 = time.perf_counter()
        times = frame_times(args.spans, args.ref)
        cap = cv2.VideoCapture(args.video)
        fps = cap.get(cv2.CAP_PROP_FPS)
        frames, boxes, kept = [], [], []
        for t in times:
            cap.set(cv2.CAP_PROP_POS_FRAMES, int(round(t * fps)))
            ok, bgr = cap.read()
            if not ok:
                continue
            rgb = torch.from_numpy(cv2.cvtColor(bgr, cv2.COLOR_BGR2RGB)).permute(2, 0, 1)
            try:
                _, bbox, _ = trk.vgghead_encoder(rgb, 0)
            except Exception:
                bbox = None
            if bbox is None:
                print("no head at", t)
                continue
            frames.append(rgb)
            boxes.append(bbox.float().cpu().numpy())
            kept.append(t)
        boxes = np.stack(boxes)
        ctr = np.stack([(boxes[:, 0] + boxes[:, 2]) / 2, (boxes[:, 1] + boxes[:, 3]) / 2], 1)
        size = np.sqrt((boxes[:, 2] - boxes[:, 0]) * (boxes[:, 3] - boxes[:, 1])) * args.scale
        # one static box: median size, centre between the extremes, grown to keep every head inside
        c = (ctr.min(0) + ctr.max(0)) / 2
        half = float(np.percentile((np.abs(ctr - c).max(1) + size / 2), 95))
        H, W = frames[0].shape[1:]
        x0, y0 = int(round(c[0] - half)), int(round(c[1] - half))
        side = int(round(2 * half))
        print(f"{len(kept)} frames, crop box x{x0} y{y0} side {side}px (head box median {np.median(size)/args.scale:.0f}px)")

        lmks = []
        for i, (t, rgb) in enumerate(zip(kept, frames)):
            pad = torch.nn.functional.pad(rgb, (max(0, -x0), max(0, x0 + side - W), max(0, -y0), max(0, y0 + side - H)),
                                          value=255)
            crop = pad[:, max(0, y0):max(0, y0) + side, max(0, x0):max(0, x0) + side]
            crop = torchvision.transforms.functional.resize(crop, (1024, 1024), antialias=True)
            img, mask = trk.matting_engine(crop / 255.0, return_type="matting", background_rgb=1.0)
            img = np.round(img.cpu().permute(1, 2, 0).numpy() * 255).astype(np.uint8)[:, :, ::-1]
            name = f"{i:05d}.png"
            cv2.imwrite(str(seq / "images" / name), img)
            cv2.imwrite(str(seq / "mask" / name), (mask.cpu().numpy() * 255).astype(np.uint8))
            cv2.imwrite(str(seq / "alpha_maps" / name.replace(".png", ".jpg")), np.full_like(img, 255))
            det, _ = trk.detector.detect(img, 0.8, 1)
            if len(det) == 0:
                lmks.append(np.full((68, 3), -1.0))
                print("no landmarks at", t)
                continue
            d = det[0]
            x1, y1, x2, y2 = d[2], d[3], d[2] + d[4], d[3] + d[5]
            sc = max(x2 - x1, y2 - y1) / 180
            lm = trk.alignment.analyze(img, float(sc), float((x1 + x2) / 2), float((y1 + y2) / 2))
            l3 = np.zeros((lm.shape[0], 3))
            l3[:, :2] = lm / 1024
            lmks.append(l3)
        np.savez(seq / "landmark2d" / "landmarks.npz", bounding_box=[], face_landmark_2d=np.stack(lmks))
        np.save(work / "frame_times.npy", np.array(kept))
        (work / "crop.txt").write_text(f"x0 {x0} y0 {y0} side {side} src {W}x{H}\n")
        print(f"prep {time.perf_counter() - t0:.0f}s")

    # VHAP: landmark tracking, shape from frame 0 (the reference photo), then pose/jaw/expression per frame
    import tyro
    from yaml import safe_load
    from vhap.config.base import BaseTrackingConfig
    from vhap.model.tracker import GlobalTracker
    from tools.flame_tracking_single_image import load_config
    from vhap.export_as_nerf_dataset import NeRFDatasetWriter, TrackedFLAMEDatasetWriter, split_json

    t0 = time.perf_counter()
    cfg = tyro.from_yaml(BaseTrackingConfig, safe_load(open("configs/vhap_tracking/base_tracking_config.yaml")))
    cfg.data.sequence = seq.name
    cfg.data.root_folder = seq.parent
    cfg.exp.output_folder = work / "tracking"
    # frames are sampled (0.2-1 s apart), not consecutive: weaken the temporal smoothness terms
    cfg.w.smooth_rot /= 10
    cfg.w.smooth_trans /= 10
    cfg.w.smooth_neck /= 10
    cfg.pipeline.lmk_sequential_tracking.num_steps = 100
    cfg.pipeline.lmk_global_tracking.num_epochs = 3
    GlobalTracker(cfg).optimize()
    print(f"tracking {time.perf_counter() - t0:.0f}s")

    src, cfgd = load_config(work / "tracking")
    tgt = work / "export"
    NeRFDatasetWriter(cfgd.data, tgt, None, None, "white").write()
    TrackedFLAMEDatasetWriter(cfgd.model, src, tgt, mode="param", epoch=-1).write()
    split_json(tgt)
    print("export in", tgt)


if __name__ == "__main__":
    main()
