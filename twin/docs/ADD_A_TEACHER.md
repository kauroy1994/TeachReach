# Add a teacher: voice and 3D head

Two parts, independent of each other:
1. **Voice** (easy, 10 minutes): a 20-30 s recording. Needed for the cloned voice at all, since none ship with the repo.
2. **3D head** (advanced, a few hours the first time): one photo -> LAM head -> browser asset.

Only use a person's face or voice with their **written consent**, for the purpose they agreed to. Keep the
"AI likeness and voice" label that every page with a head shows.

## 1. Voice
See [voices/README.md](../voices/README.md). In short: `voices/<name>.wav` + `voices/<name>.txt`, listed in
`config.yaml` under `voice: voices:`, picked per course with `voice: <name>`.

What makes a good prompt (from testing several clips): 20-30 s, one speaker, natural pace, a quiet room, and a
microphone close to the mouth. The clone copies the recording conditions: a laptop or webcam microphone gives a
muffled clone (boosting the highs by ~8 dB above 3 kHz helps a little). The transcript must match the audio word for
word. Speaker-similarity scores were saturated for every clip tried, so choose the clip by ear.

## 2. 3D head

### What you need
- Linux or WSL2 Ubuntu 24.04 with an NVIDIA GPU (12 GB+), ~15 GB more disk.
- The LAM weights are **non-commercial** (LAM-20K: CC BY-NC 4.0; FLAME 2023: research only). Heads built with them are
  for non-commercial research use.
- **A photo**: the person looking straight into the camera, no glasses, neutral face with the mouth closed, even light,
  face at least ~300 px wide, plain background. A frame from a short talking-head video works well:
  `tools/prep/select_frames.py <video>` scores every frame for eye contact, head pose, open eyes and sharpness and
  writes square face crops plus a contact sheet.

### Install LAM (once, 1-2 hours)
From Windows PowerShell (`$d` as in the Windows guide, step 8.1), or the same scripts directly on Linux:
```powershell
wsl -d Ubuntu-24.04 -u root -- bash "$d/tools/lam/wsl_setup_system.sh"   # build tools + CUDA 12.8 toolkit
wsl -d Ubuntu-24.04 -- bash "$d/tools/lam/wsl_setup_lam.sh"              # LAM, extensions, weights, Blender, template
```
**Check:** `stage all done` and `OK` for every extension (chumpy, simple-knn, diff-gaussian-rasterization, nvdiffrast,
pytorch3d, faceboxes). Then in Ubuntu: `source ~/lam/env.sh && python <twin>/tools/lam/wsl_smoke_test.py`.

### Build, check and export
In Ubuntu (`<twin>` = the twin folder, e.g. `/mnt/c/TeachReach/twin`):
```bash
source ~/lam/env.sh
python <twin>/tools/lam/build_head.py --image <twin>/photo.png --name myhead
```
Look at `output/heads/myhead/probe_sheet.jpg` and `probe.mp4` (yaw +/-25 deg, pitch, jaw open). One-photo heads look
good within about +/-15 deg and with normal speech mouth shapes; they are weak at wide jaw opening and steep side
views (the browser driver limits both, and draws its own teeth).

Optional clean-up: `tools/lam/clean_haze.py --src myhead --out myhead_c --light-rim` removes the photo's light
background baked into the outline; `tools/lam/merge_body.py` combines the face of one head with the shoulders of
another.

Export for the browser:
```bash
python <twin>/tools/lam/export_web_avatar.py --name myhead
```
It writes `web/assets/myhead.zip` and `web/assets/myhead.json` (the photo's head rotation, so the page can keep eye
contact). The head-motion clips (idle, listening nod, speaking, thinking) are reused from the shipped head unless you
pass `--animation`.

### Use it
Preview: `http://127.0.0.1:8000/?head=myhead`. Then set it in `config.yaml`, as the default (`avatar: asset:`) or for
one course (`avatar: assets/myhead.zip` under `embed: teachreach: courses: <course>:`), and restart.

### Optional: the teacher's own head motion
`tools/motion/` tracks head rotation in a video of the teacher (about a minute talking to the lens, a listening hold
with a nod or two, and a "thinking" moment) and builds the 13 clips the renderer expects. Set the time windows at the
top of `build_head_clips.py`, then pass the result to `export_web_avatar.py --animation`. See
[tools/motion/README.md](../tools/motion/README.md).

Building heads was developed and tested on Windows 11 + WSL2 with an RTX 5070. The automatic download stages for the
weights, Blender and the template (`wsl_setup_lam.sh` stages `weights` and `export`) were added for this repository
and have not yet been run on a clean machine; please report problems. Details and local patches:
[tools/lam/README.md](../tools/lam/README.md).
