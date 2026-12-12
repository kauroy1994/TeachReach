"""Pick the best eye-contact frames from a talking-head video (no glasses) and crop around the face: the input photo
for building a 3D head (docs/ADD_A_TEACHER.md).

Setup (separate environment):  python -m venv .venv-prep, then  pip install mediapipe opencv-python numpy  in it
Usage:  <.venv-prep python> tools/prep/select_frames.py <video.mp4>
Outputs in <video folder>/prepared/frames_<video stem>/: full frames, square face crops, a contact sheet and
frame_scores.csv.

Score per frame (MediaPipe FaceMesh with iris landmarks):
  - gaze: iris centre relative to eye corners / lids (0 = looking straight at lens)
  - head pose: yaw/pitch from solvePnP (0 = frontal)
  - eye openness (looking down at a script lowers the lids)
  - sharpness: Laplacian variance of the face crop (motion blur)
  - mouth closed preferred for a neutral one-shot reference
"""
import csv
import math
import sys
from pathlib import Path

import cv2
import mediapipe as mp
import numpy as np

ROOT = Path(__file__).resolve().parents[2]
if len(sys.argv) < 2:
    raise SystemExit("usage: select_frames.py <video.mp4>")
VIDEO = Path(sys.argv[1]).resolve()
OUT = VIDEO.parent / "prepared" / ("frames" if VIDEO.stem == "face_no_glasses" else f"frames_{VIDEO.stem}")
N_PICK = 8
MIN_GAP_S = 0.25  # frontal eye-contact moments are short in this clip
CROP_SIZE = 1024

# FaceMesh indices
L_EYE_OUT, L_EYE_IN, L_EYE_TOP, L_EYE_BOT = 33, 133, 159, 145   # subject's right eye (image left)
R_EYE_IN, R_EYE_OUT, R_EYE_TOP, R_EYE_BOT = 362, 263, 386, 374
L_IRIS, R_IRIS = 468, 473
LIP_TOP, LIP_BOT, MOUTH_L, MOUTH_R = 13, 14, 61, 291
POSE_IDX = [1, 152, 33, 263, 61, 291]  # nose tip, chin, eye corners, mouth corners
POSE_3D = np.array([
    [0.0, 0.0, 0.0], [0.0, -63.6, -12.5], [-43.3, 32.7, -26.0],
    [43.3, 32.7, -26.0], [-28.9, -28.9, -24.1], [28.9, -28.9, -24.1]], dtype=np.float64)


def eye_metrics(p, out_i, in_i, top_i, bot_i, iris_i):
    a, b = p[out_i], p[in_i]
    width = np.linalg.norm(b - a) + 1e-6
    axis = (b - a) / width
    rel = p[iris_i] - a
    h = float(np.dot(rel, axis) / width)                  # 0.5 = centred horizontally
    top, bot = p[top_i], p[bot_i]
    open_ = float(np.linalg.norm(bot - top) / width)      # lid opening / eye width
    v = float((p[iris_i][1] - top[1]) / (bot[1] - top[1] + 1e-6))  # 0.5 = centred vertically
    return h, v, open_


def head_pose(p, w, h):
    cam = np.array([[w, 0, w / 2], [0, w, h / 2], [0, 0, 1]], dtype=np.float64)
    ok, rvec, _ = cv2.solvePnP(POSE_3D, p[POSE_IDX].astype(np.float64), cam, None, flags=cv2.SOLVEPNP_ITERATIVE)
    if not ok:
        return 99.0, 99.0, 99.0
    R, _ = cv2.Rodrigues(rvec)
    sy = math.hypot(R[0, 0], R[1, 0])
    pitch = math.degrees(math.atan2(R[2, 1], R[2, 2]))
    yaw = math.degrees(math.atan2(-R[2, 0], sy))
    roll = math.degrees(math.atan2(R[1, 0], R[0, 0]))
    pitch = (pitch + 180) % 360 - 180
    if pitch > 90:
        pitch -= 180
    elif pitch < -90:
        pitch += 180
    return yaw, pitch, roll


def square_crop(frame, p, scale=2.0):
    x0, y0 = p[:, 0].min(), p[:, 1].min()
    x1, y1 = p[:, 0].max(), p[:, 1].max()
    cx, cy = (x0 + x1) / 2, (y0 + y1) / 2 - 0.05 * (y1 - y0)
    side = max(x1 - x0, y1 - y0) * scale
    H, W = frame.shape[:2]
    side = min(side, W, H)
    xa = int(round(min(max(cx - side / 2, 0), W - side)))
    ya = int(round(min(max(cy - side / 2, 0), H - side)))
    s = int(round(side))
    return frame[ya:ya + s, xa:xa + s], (xa, ya, s)


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    cap = cv2.VideoCapture(str(VIDEO))
    if not cap.isOpened():
        sys.exit(f"cannot open {VIDEO}")
    mesh = mp.solutions.face_mesh.FaceMesh(static_image_mode=False, max_num_faces=1, refine_landmarks=True,
                                           min_detection_confidence=0.5, min_tracking_confidence=0.5)
    rows = []
    landmarks = {}
    idx = 0
    while True:
        ok, frame = cap.read()
        if not ok:
            break
        t = cap.get(cv2.CAP_PROP_POS_MSEC) / 1000.0
        H, W = frame.shape[:2]
        res = mesh.process(cv2.cvtColor(frame, cv2.COLOR_BGR2RGB))
        if res.multi_face_landmarks:
            lm = res.multi_face_landmarks[0].landmark
            p = np.array([[q.x * W, q.y * H] for q in lm])
            landmarks[idx] = p
            lh, lv, lo = eye_metrics(p, L_EYE_OUT, L_EYE_IN, L_EYE_TOP, L_EYE_BOT, L_IRIS)
            rh, rv, ro = eye_metrics(p, R_EYE_OUT, R_EYE_IN, R_EYE_TOP, R_EYE_BOT, R_IRIS)
            yaw, pitch, roll = head_pose(p, W, H)
            crop, _ = square_crop(frame, p, scale=1.2)
            gray = cv2.cvtColor(cv2.resize(crop, (512, 512)), cv2.COLOR_BGR2GRAY)
            sharp = float(cv2.Laplacian(gray, cv2.CV_64F).var())
            mw = np.linalg.norm(p[MOUTH_R] - p[MOUTH_L]) + 1e-6
            mouth = float(np.linalg.norm(p[LIP_BOT] - p[LIP_TOP]) / mw)
            x0, y0 = p.min(0); x1, y1 = p.max(0)                          # face size in pixels + face brightness
            face_w, face_h = float(x1 - x0), float(y1 - y0)
            luma = float(cv2.cvtColor(frame[int(max(y0, 0)):int(y1), int(max(x0, 0)):int(x1)], cv2.COLOR_BGR2GRAY).mean())
            rows.append(dict(frame=idx, t=round(t, 3), gaze_h=(lh + rh) / 2 - 0.5, gaze_v=(lv + rv) / 2 - 0.5,
                             eye_open=(lo + ro) / 2, yaw=yaw, pitch=pitch, roll=roll, sharp=sharp, mouth=mouth,
                             face_w=face_w, face_h=face_h, luma=luma))
        idx += 1
    cap.release()
    if not rows:
        sys.exit("no face found")

    sharp_med = np.median([r["sharp"] for r in rows])
    open_med = np.median([r["eye_open"] for r in rows])
    open_p90 = np.percentile([r["eye_open"] for r in rows], 90)
    for r in rows:
        gaze = math.hypot(r["gaze_h"] * 4, r["gaze_v"] * 2.5)           # roughly normalised gaze offset
        # head pitched down toward the script is the main failure in this video, so pose dominates
        pose = math.hypot(r["yaw"], r["pitch"]) / 4.0 + abs(r["roll"]) / 10.0
        lids = max(0.0, (open_p90 - r["eye_open"]) / (open_p90 + 1e-6)) * 3   # lowered lids = looking down
        blur = max(0.0, (sharp_med - r["sharp"]) / sharp_med) * 2
        mouth = min(r["mouth"], 0.4) * 2
        r["score"] = round(gaze + pose + lids + blur + mouth, 4)       # lower is better
        r["open_rel"] = round(r["eye_open"] / open_med, 3)

    with open(OUT / "frame_scores.csv", "w", newline="") as f:
        wr = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
        wr.writeheader()
        for r in rows:
            wr.writerow({k: (round(v, 4) if isinstance(v, float) else v) for k, v in r.items()})

    picked = []
    for r in sorted(rows, key=lambda r: r["score"]):
        if all(abs(r["t"] - q["t"]) >= MIN_GAP_S for q in picked):
            picked.append(r)
        if len(picked) == N_PICK:
            break

    cap = cv2.VideoCapture(str(VIDEO))
    want = {r["frame"]: r for r in picked}
    thumbs = {}
    idx = 0
    while want:
        ok, frame = cap.read()
        if not ok:
            break
        if idx in want:
            r = want.pop(idx)
            rank = picked.index(r) + 1
            p = landmarks[r["frame"]]
            crop, box = square_crop(frame, p, scale=2.0)
            crop = cv2.resize(crop, (CROP_SIZE, CROP_SIZE), interpolation=cv2.INTER_LANCZOS4)
            stem = f"rank{rank:02d}_t{r['t']:06.2f}s"
            cv2.imwrite(str(OUT / f"{stem}_full.png"), frame)
            cv2.imwrite(str(OUT / f"{stem}_crop.png"), crop)
            r["crop_box_xys"] = box
            thumb = cv2.resize(crop, (320, 320))
            cv2.putText(thumb, f"#{rank} {r['t']:.1f}s s={r['score']:.2f}", (6, 22),
                        cv2.FONT_HERSHEY_SIMPLEX, 0.6, (0, 255, 0), 2)
            thumbs[rank] = thumb
        idx += 1
    cap.release()
    mesh.close()

    order = [thumbs[k] for k in sorted(thumbs)]
    while len(order) % 4:
        order.append(np.zeros_like(order[0]))
    sheet = np.vstack([np.hstack(order[i:i + 4]) for i in range(0, len(order), 4)])
    cv2.imwrite(str(OUT / "contact_sheet.jpg"), sheet)

    print(f"frames with face: {len(rows)}")
    for k, r in enumerate(picked, 1):
        print(f"#{k} t={r['t']:.2f}s score={r['score']:.3f} gaze=({r['gaze_h']:+.3f},{r['gaze_v']:+.3f}) "
              f"open_rel={r['open_rel']:.2f} yaw={r['yaw']:+.1f} pitch={r['pitch']:+.1f} roll={r['roll']:+.1f} "
              f"sharp={r['sharp']:.0f} mouth={r['mouth']:.2f} box={r.get('crop_box_xys')}")


if __name__ == "__main__":
    main()
