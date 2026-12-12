# Teacher head-motion clips (4 Dec 2026)

The LAM renderer plays body/head clips from `animation.glb` per chat state. LAM's sample clips were a generic rig;
these come from the teacher's own video. Runs in `.venv-prep` (Windows, CPU, ~80 s for 4.5 min of 1080p30).

```
.venv-prep\Scripts\python.exe tools\motion\track_head.py teacher\all_retaken.mp4 output\motion\all_retaken_track.npz --ref-time 22.43
.venv-prep\Scripts\python.exe tools\motion\build_head_clips.py
```
Then re-export the head (`tools/lam/export_web_avatar.py`, WSL), or for a quick swap copy
`output/motion/teacher_animation.glb` to `output/heads/<head>/web/<head>/animation.glb` and re-zip.

- **track_head.py**: MediaPipe FaceMesh per frame, then a rigid (Kabsch) fit of ~40 landmarks that don't move with
  expressions (forehead, nose bridge, cheekbones, eye corners, temples) against the frame the head was built from.
  Output: rotation per frame (camera frame), landmarks. On all_retaken.mp4 the face is found in 100% of the 8104 frames.
- **build_head_clips.py**: smooths (Savitzky-Golay 0.23 s, then zero-phase low-pass 0.8 Hz; 2 Hz on the nod segment),
  maps to the avatar frame, takes "talking at the lens" as
  the zero pose, cuts the clips (windows at the top of the file), centres idle/listen/speak, tapers speak clips to rest at both ends, makes the loops seamless,
  soft-limits to yaw 12 / pitch 10 / roll 8 deg, splits the rotation over neckLower/neckUpper/head and writes 13 clips
  in the order the patched renderer expects (hello 2 unused, idle, listen, speak x6, think x3). Summary in
  `output/motion/teacher_animation.json`.
- `output/motion/template_animation.glb` = LAM's sample_oac animation.glb, used only for node names and hierarchy.

For a new teacher: record about a minute of talking to the lens, a listening hold with a nod or two, and a "thinking"
line. Then set the time windows in build_head_clips.py.
