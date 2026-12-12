"""Build a LAM-20K Gaussian head from one photo and render test videos (no Gradio).

Usage (WSL):
  source ~/lam/env.sh
  python <twin>/tools/lam/build_head.py --image <png> --name <id> [--motion Look_In_My_Eyes] [--frames 240]

Outputs (Windows-visible) in <twin>/output/heads/<name>/:
  ref_input.png       masked, cropped image LAM actually sees
  probe.mp4           controlled test: yaw +/-25 deg, pitch +/-12 deg, jaw open/close (static camera)
  probe_sheet.jpg     key frames of the probe (front, left, right, up, down, jaw open)
  motion_<m>.mp4      speech-driven sample motion (+ its audio) for lip-movement check (internal test only)
  offset.ply          canonical Gaussians (for the web renderer later), shape_param.npy (FLAME betas)
  timings.json        tracking / inference / render times and peak VRAM
"""
import argparse
import json
import math
import os
import subprocess
import sys
import time
from pathlib import Path

LAM_DIR = os.path.expanduser("~/lam/LAM")
os.chdir(LAM_DIR)
sys.path.insert(0, LAM_DIR)
os.environ.setdefault("LAM_DINOV2_PRETRAINED", "0")

import cv2
import numpy as np
import torch
from omegaconf import OmegaConf
from PIL import Image
from safetensors.torch import load_file

torch._dynamo.config.suppress_errors = True
torch._dynamo.config.disable = True

CFG_PATH = "configs/inference/lam-20k-8gpu.yaml"
MODEL_DIR = "model_zoo/lam_models/releases/lam/lam-20k/step_045500"
OUT_ROOT = Path(__file__).resolve().parents[2] / "output" / "heads"


def build_model(cfg):
    from lam.models import ModelLAM
    model = ModelLAM(**cfg.model)
    ckpt = load_file(os.path.join(MODEL_DIR, "model.safetensors"), device="cpu")
    sd = model.state_dict()
    for k, v in ckpt.items():
        if k in sd and sd[k].shape == v.shape:
            sd[k].copy_(v)
    return model.to("cuda").eval()


def axis_angle_y(deg):
    return torch.tensor([0.0, math.radians(deg), 0.0])


def compose_rot(base_aa, extra_aa):
    """rotation = extra * base (axis-angle in, axis-angle out)."""
    from pytorch3d.transforms import axis_angle_to_matrix, matrix_to_axis_angle
    return matrix_to_axis_angle(axis_angle_to_matrix(extra_aa) @ axis_angle_to_matrix(base_aa))


def probe_sequence(motion_seq, n=180):
    """Static camera from frame 0; head yaw sweep, pitch sweep, then jaw open/close; neutral expression."""
    # all motion tensors are [1 (batch), frames, ...]
    fp0 = {k: v[0, 0:1] for k, v in motion_seq["flame_params"].items() if k != "betas"}
    seq = {k: v.repeat(n, *[1] * (v.dim() - 1)).clone() for k, v in fp0.items()}
    seq["expr"].zero_()
    seq["jaw_pose"].zero_()
    seq["neck_pose"].zero_()
    seq["eyes_pose"].zero_()
    if "teeth_bs" in seq:
        seq["teeth_bs"].zero_()
    base_rot = torch.zeros(3)  # canonical: face the camera (sample frame 0 has its own head pose)
    for i in range(n):
        yaw = pitch = jaw = 0.0
        if i < 60:                      # yaw: 0 -> +25 -> -25 -> 0
            yaw = 25 * math.sin(2 * math.pi * i / 60)
        elif i < 100:                   # pitch: 0 -> +12 -> -12 -> 0
            pitch = 12 * math.sin(2 * math.pi * (i - 60) / 40)
        elif i < 160:                   # jaw: closed -> open 0.35 rad -> closed
            jaw = 0.35 * math.sin(math.pi * (i - 100) / 60)
        extra = torch.tensor([math.radians(pitch), math.radians(yaw), 0.0])
        seq["rotation"][i] = compose_rot(base_rot, extra)
        seq["jaw_pose"][i, 0] = jaw
    labels = {"front": 0, "yaw_+25": 15, "yaw_-25": 45, "pitch_+12": 70, "pitch_-12": 90, "jaw_open": 130}
    def rep(x):  # [1, F, ...] -> [1, n, ...] using frame 0
        return x[:, 0:1].repeat(1, n, *[1] * (x.dim() - 2))
    out = {
        "render_c2ws": rep(motion_seq["render_c2ws"]),
        "render_intrs": rep(motion_seq["render_intrs"]),
        "render_bg_colors": rep(motion_seq["render_bg_colors"]),
        "flame_params": {k: v.unsqueeze(0) for k, v in seq.items()},
    }
    return out, labels


@torch.no_grad()
def render(model, image, seq, betas, chunk=40):
    frames = []
    n = seq["render_c2ws"].shape[1]  # [1, frames, ...]
    for s in range(0, n, chunk):
        e = min(n, s + chunk)
        fp = {k: v[:, s:e].to("cuda") for k, v in seq["flame_params"].items() if k != "betas"}
        fp["betas"] = betas.unsqueeze(0).to("cuda")
        res = model.infer_single_view(image.unsqueeze(0).to("cuda", torch.float32), None, None,
                                      render_c2ws=seq["render_c2ws"][:, s:e].to("cuda"),
                                      render_intrs=seq["render_intrs"][:, s:e].to("cuda"),
                                      render_bg_colors=seq["render_bg_colors"][:, s:e].to("cuda"),
                                      flame_params=fp)
        rgb = res["comp_rgb"].detach().cpu().numpy()
        mask = res["comp_mask"].detach().cpu().numpy()
        mask[mask < 0.5] = 0.0
        rgb = rgb * mask + (1 - mask) * 1.0
        frames.append((np.clip(rgb, 0, 1) * 255).astype(np.uint8))
        last = res
    return np.concatenate(frames, 0), last


def write_video(frames, path, fps=30, audio=None):
    h, w = frames.shape[1:3]
    tmp = str(path) + ".noaudio.mp4"
    cmd = ["ffmpeg", "-y", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{w}x{h}", "-r", str(fps),
           "-i", "-", "-c:v", "libx264", "-pix_fmt", "yuv420p", "-crf", "18", tmp]
    p = subprocess.Popen(cmd, stdin=subprocess.PIPE)
    p.stdin.write(frames.tobytes()); p.stdin.close(); p.wait()
    if audio and os.path.exists(audio):
        subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", tmp, "-i", audio, "-c:v", "copy", "-c:a", "aac",
                        "-shortest", str(path)], check=True)
        os.remove(tmp)
    else:
        os.replace(tmp, path)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--image", required=True)
    ap.add_argument("--name", required=True)
    ap.add_argument("--motion", default="Look_In_My_Eyes")
    ap.add_argument("--frames", type=int, default=240, help="max frames of the sample motion to render")
    args = ap.parse_args()
    sys.argv[:] = sys.argv[:1]  # some LAM modules call argparse at import time

    out = OUT_ROOT / args.name
    out.mkdir(parents=True, exist_ok=True)
    work = Path(os.path.expanduser(f"~/lam/work/{args.name}"))
    work.mkdir(parents=True, exist_ok=True)
    t = {}

    cfg = OmegaConf.load(CFG_PATH)
    source_size = cfg.dataset.source_image_res
    render_size = cfg.dataset.render_image.high

    t0 = time.perf_counter()
    model = build_model(cfg)
    t["model_load_s"] = round(time.perf_counter() - t0, 1)

    from tools.flame_tracking_single_image import FlameTrackingSingleImage
    from lam.runners.infer.head_utils import prepare_motion_seqs, preprocess_image

    raw = work / "raw.png"
    Image.open(args.image).convert("RGB").save(raw)
    t0 = time.perf_counter()
    tracker = FlameTrackingSingleImage(output_dir=str(work / "tracking"),
                                       alignment_model_path="./model_zoo/flame_tracking_models/68_keypoints_model.pkl",
                                       vgghead_model_path="./model_zoo/flame_tracking_models/vgghead/vgg_heads_l.trcd",
                                       human_matting_path="./model_zoo/flame_tracking_models/matting/stylematte_synth.pt",
                                       facebox_model_path="./model_zoo/flame_tracking_models/FaceBoxesV2.pth",
                                       detect_iris_landmarks=False)
    assert tracker.preprocess(str(raw)) == 0, "FLAME tracking: preprocess failed (face not detected?)"
    assert tracker.optimize() == 0, "FLAME tracking: optimize failed"
    rc, export_dir = tracker.export()
    assert rc == 0, "FLAME tracking: export failed"
    t["flame_tracking_s"] = round(time.perf_counter() - t0, 1)

    image_path = os.path.join(export_dir, "images/00000_00.png")
    mask_path = os.path.join(export_dir, "fg_masks/00000_00.png")
    image, _, _, shape_param = preprocess_image(image_path, mask_path=mask_path, intr=None, pad_ratio=0, bg_color=1.,
                                                max_tgt_size=None, aspect_standard=1.0, enlarge_ratio=[1.0, 1.0],
                                                render_tgt_size=source_size, multiply=14, need_mask=True,
                                                get_shape_param=True)
    Image.fromarray((image[0].permute(1, 2, 0).cpu().numpy() * 255).astype(np.uint8)).save(out / "ref_input.png")
    np.save(out / "shape_param.npy", shape_param.cpu().numpy())

    motion_dir = f"./assets/sample_motion/export/{args.motion}/flame_param"
    motion_seq = prepare_motion_seqs(motion_dir, None, save_root=str(work), fps=30, bg_color=1., aspect_standard=1.0,
                                     enlarge_ratio=[1.0, 1, 0], render_image_res=render_size, multiply=16,
                                     need_mask=False, vis_motion=False, shape_param=shape_param, test_sample=False,
                                     cross_id=False, src_driven=[args.name, args.motion])
    n = min(args.frames, motion_seq["render_c2ws"].shape[1])
    motion_cut = {"render_c2ws": motion_seq["render_c2ws"][:, :n], "render_intrs": motion_seq["render_intrs"][:, :n],
                  "render_bg_colors": motion_seq["render_bg_colors"][:, :n],
                  "flame_params": {k: v[:, :n] for k, v in motion_seq["flame_params"].items() if k != "betas"}}

    torch.cuda.reset_peak_memory_stats()
    probe, labels = probe_sequence(motion_seq)
    t0 = time.perf_counter()
    probe_frames, last = render(model, image, probe, shape_param)
    torch.cuda.synchronize()
    t["probe_render_s"] = round(time.perf_counter() - t0, 1)
    t["probe_frames"] = int(probe_frames.shape[0])
    write_video(probe_frames, out / "probe.mp4")
    for lab, i in labels.items():
        Image.fromarray(probe_frames[i]).save(out / f"probe_{lab}.png")
    thumbs = [cv2.resize(probe_frames[i], (384, 384)) for i in labels.values()]
    ref = cv2.resize((image[0].permute(1, 2, 0).cpu().numpy() * 255).astype(np.uint8), (384, 384))
    sheet = np.vstack([np.hstack([ref] + thumbs[:3]), np.hstack(thumbs[3:] + [np.full_like(ref, 255)])])
    for j, lab in enumerate(["input"] + list(labels)):
        r, c = divmod(j, 4)
        cv2.putText(sheet, lab, (c * 384 + 8, r * 384 + 28), cv2.FONT_HERSHEY_SIMPLEX, 0.8, (200, 0, 0), 2)
    Image.fromarray(sheet).save(out / "probe_sheet.jpg", quality=92)

    t0 = time.perf_counter()
    motion_frames, _ = render(model, image, motion_cut, shape_param)
    torch.cuda.synchronize()
    t["motion_render_s"] = round(time.perf_counter() - t0, 1)
    t["motion_frames"] = int(n)
    audio = f"./assets/sample_motion/export/{args.motion}/{args.motion}.wav"
    write_video(motion_frames, out / f"motion_{args.motion}.mp4", audio=audio)
    t["peak_vram_gib"] = round(torch.cuda.max_memory_allocated() / 2**30, 2)

    last["cano_gs_lst"][0].save_ply(str(out / "offset.ply"), rgb2sh=False, offset2xyz=True)
    t["render_size"] = int(render_size)
    t["source_size"] = int(source_size)
    (out / "timings.json").write_text(json.dumps(t, indent=1))
    print(json.dumps(t, indent=1))
    print("outputs in", out)


if __name__ == "__main__":
    main()
