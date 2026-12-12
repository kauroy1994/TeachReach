# LAM: building 3D heads

Tools to build a new Gaussian-splat head from one photo with [LAM](https://github.com/aigc3d/LAM) and export it for
the browser renderer. The step-by-step guide is **[docs/ADD_A_TEACHER.md](../../docs/ADD_A_TEACHER.md)**; this page
lists the pieces. You do **not** need any of this to run the twin with the shipped heads.

LAM runs in Linux (WSL2 Ubuntu 24.04 on Windows, or native Ubuntu 24.04) with an NVIDIA GPU. On Windows, WSL avoids
Smart App Control blocking locally built, unsigned Python extensions.

## Install (once, 1-2 hours, ~15 GB)
```
# as root:            build tools, CUDA 12.8 toolkit (no driver), OpenGL libs
bash tools/lam/wsl_setup_system.sh
# as your user:       Python 3.10 venv in ~/lam, torch, LAM, CUDA extensions, weights, Blender + template
bash tools/lam/wsl_setup_lam.sh            # or one stage: python | lam | ext | weights | faceboxes | export
```
The extensions are compiled for the GPU in the machine (`TORCH_CUDA_ARCH_LIST`, detected with `nvidia-smi`).
`MAX_JOBS=4` by default: more parallel compile jobs ran out of memory in WSL.

## Use
```
source ~/lam/env.sh                                  # venv, CUDA paths, cd ~/lam/LAM
python <twin>/tools/lam/wsl_smoke_test.py            # extensions work on the GPU
python <twin>/tools/lam/build_head.py --image <photo.png> --name <id>    # -> output/heads/<id>/
python <twin>/tools/lam/export_web_avatar.py --name <id>                 # -> web/assets/<id>.zip + .json
```

| Script | Role |
|---|---|
| `build_head.py` | Photo -> LAM-20K head (`offset.ply`, `shape_param.npy`) plus probe video and stills to judge it |
| `export_web_avatar.py` | Head -> renderer zip (`offset.ply`, `skin.glb`, `animation.glb`, `vertex_order.json`) + photo gaze `.json` |
| `fbx_ascii2bin.py`, `blender_fbx2glb.py` | Replace LAM's Autodesk FBX SDK step (Blender 4.2 LTS makes `skin.glb`) |
| `patch_skin_blink.py` | Blink shapes push the eyeballs back so closed lids cover them |
| `merge_body.py` | Face/hair of one head + shoulders of another, per splat |
| `clean_haze.py` | Drops semi-transparent background splats around the outline (`--light-rim`, `--jaw-sides`) |
| `scan_pickles.py` | Static scan of LAM's pickled weights before they are loaded (run by the weights stage) |
| `wsl_load_model.py`, `wsl_smoke_test.py`, `wsl_watch.sh` | Checks and a log watcher for long builds |

## Pinned versions
- Python 3.10 (uv); torch 2.11.0+cu128, torchvision 0.26.0, torchaudio 2.11.0. Full list: `requirements-wsl-frozen.txt`.
- LAM `3166feb` (branch feat/windows; its fixes are platform-neutral). Weights: Hugging Face 3DAIGC/LAM-20K
  `f489b1a`, 3DAIGC/LAM-assets `284d319`.
- Extensions (built from source): chumpy `580566e`, simple-knn `60f461f`, diff-gaussian-rasterization `8829d14`,
  nvdiffrast (ShenhanQian backface-culling) `2271858`, pytorch3d `590f163` (0.7.9).
- Requirements (`requirements-lam-win.txt`, used on Linux too): numpy 1.23.5, **diffusers 0.32.2** (0.30.3 imports but
  renders pure noise), scipy 1.13.1, accelerate 0.31.0, iopath; xformers dropped.

## Local patches (applied by wsl_setup_lam.sh)
1. **nvdiffrast** `torch/ops.py`: use the module returned by `torch.utils.cpp_extension.load()` (torch >= 2.6).
2. **LAM** `dinov2_fusion_wrapper.py`: DINOv2 pretrain download off by default (`LAM_DINOV2_PRETRAINED=1` restores it);
   the LAM-20K checkpoint already contains the encoder.
3. `TORCH_FORCE_NO_WEIGHTS_ONLY_LOAD=1` in `env.sh`: LAM's legacy checkpoints need full unpickling under torch >= 2.6.
   They are scanned first; do not load other unscanned .pkl/.pth files in this environment.

## Licences
LAM code: Apache-2.0. **LAM-20K weights: CC BY-NC 4.0** (the model card says Apache-2.0; treat as non-commercial).
**FLAME 2023** (bundled in LAM-assets): non-commercial research only. Heads built with these are for non-commercial
research use. LAM's sample motions are driven by clips of real public figures: test only, never ship.
