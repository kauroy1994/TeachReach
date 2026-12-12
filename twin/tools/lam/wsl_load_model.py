"""Step 2 check: build LAM-20K, load model.safetensors, move to GPU, report VRAM. No inference.
Usage (WSL): source ~/lam/env.sh && python <twin>/tools/lam/wsl_load_model.py
"""
import os
import sys
import time

os.chdir(os.path.expanduser("~/lam/LAM"))
sys.path.insert(0, os.getcwd())
os.environ.setdefault("LAM_DINOV2_PRETRAINED", "0")  # checkpoint already contains the DINOv2 encoder

import torch
from omegaconf import OmegaConf
from safetensors.torch import load_file

cfg = OmegaConf.load("configs/inference/lam-20k-8gpu.yaml")
ckpt_path = "model_zoo/lam_models/releases/lam/lam-20k/step_045500/model.safetensors"

t0 = time.time()
from lam.models import ModelLAM
model = ModelLAM(**cfg.model)
print(f"model built in {time.time()-t0:.1f}s, params {sum(p.numel() for p in model.parameters())/1e6:.1f}M")

ckpt = load_file(ckpt_path, device="cpu")
sd = model.state_dict()
loaded = mismatched = unexpected = 0
for k, v in ckpt.items():
    if k in sd:
        if sd[k].shape == v.shape:
            sd[k].copy_(v); loaded += 1
        else:
            mismatched += 1; print("  shape mismatch:", k, tuple(v.shape), tuple(sd[k].shape))
    else:
        unexpected += 1
missing = [k for k in sd if k not in ckpt]
print(f"checkpoint: loaded {loaded}, mismatched {mismatched}, unexpected {unexpected}, missing in ckpt {len(missing)}")
if missing:
    print("  missing examples:", missing[:8])

torch.cuda.reset_peak_memory_stats()
model.to("cuda").eval()
torch.cuda.synchronize()
print(f"on GPU: allocated {torch.cuda.memory_allocated()/2**30:.2f} GiB, "
      f"free/total {[round(x/2**30, 2) for x in torch.cuda.mem_get_info()]} GiB")
print("LAM model load OK")
