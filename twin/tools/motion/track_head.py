"""Track the teacher's head rotation per frame in a video (MediaPipe FaceMesh + rigid alignment), for head-motion clips.

Rotation of frame t = Kabsch fit of ~40 rigid landmarks (forehead, nose bridge, cheekbones, eye corners, temples; no
mouth/jaw) onto the same landmarks of a reference frame. Reference = the frame the LAM head was built from (retake
t = 22.43 s, frame 673), so "rotation 0" is exactly the avatar's rest pose. Landmarks in pixels (x*W, y*H, z*W);
weak perspective is fine for the +/-15 deg we use.

Output npz: t, ok, rotvec [n,3] (camera frame: x right, y down, z away from the camera), landmarks [n,468,3] (pixels),
ref_frame, fps.

Usage (.venv-prep):  python tools/motion/track_head.py teacher/all_retaken.mp4 output/motion/all_retaken_track.npz --ref-time 22.43
"""
import argparse
import time

import cv2
import mediapipe as mp
import numpy as np
from scipy.spatial.transform import Rotation as R

# rigid-ish FaceMesh points: forehead, nose bridge/tip, cheekbones, eye corners, temples, under-eye
RIGID = [10, 109, 338, 67, 297, 151, 9, 108, 337, 69, 299,
         6, 168, 197, 195, 5, 4, 1,
         234, 454, 93, 323, 116, 345, 50, 280, 123, 352,
         33, 263, 133, 362, 130, 359,
         127, 356, 21, 251, 162, 389]


def kabsch(A, B):
    """Rotation Rm with Rm @ (A - mean) ~ (B - mean); A, B [n,3]."""
    a = A - A.mean(0)
    b = B - B.mean(0)
    U, _, Vt = np.linalg.svd(a.T @ b)
    d = np.sign(np.linalg.det(Vt.T @ U.T))
    return Vt.T @ np.diag([1, 1, d]) @ U.T


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("video")
    ap.add_argument("out")
    ap.add_argument("--ref-time", type=float, default=22.43, help="s; the frame the head was built from")
    ap.add_argument("--max-seconds", type=float, default=0)
    args = ap.parse_args()

    cap = cv2.VideoCapture(args.video)
    fps = cap.get(cv2.CAP_PROP_FPS)
    W = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH))
    H = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
    n_total = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
    mesh = mp.solutions.face_mesh.FaceMesh(static_image_mode=False, max_num_faces=1, refine_landmarks=False,
                                           min_detection_confidence=0.5, min_tracking_confidence=0.5)
    lms, oks = [], []
    t0 = time.perf_counter()
    i = 0
    while True:
        okf, frame = cap.read()
        if not okf or (args.max_seconds and i / fps > args.max_seconds):
            break
        res = mesh.process(cv2.cvtColor(frame, cv2.COLOR_BGR2RGB))
        if res.multi_face_landmarks:
            p = np.array([[q.x * W, q.y * H, q.z * W] for q in res.multi_face_landmarks[0].landmark[:468]], np.float32)
            lms.append(p)
            oks.append(True)
        else:
            lms.append(np.full((468, 3), np.nan, np.float32))
            oks.append(False)
        i += 1
        if i % 900 == 0:
            print(f"{i}/{n_total} frames, {i / (time.perf_counter() - t0):.0f} fps")
    lms = np.stack(lms)
    oks = np.array(oks)
    ref = int(round(args.ref_time * fps))
    assert oks[ref], "no face in the reference frame"
    rot = np.full((len(lms), 3), np.nan, np.float32)
    for k in np.flatnonzero(oks):
        rot[k] = R.from_matrix(kabsch(lms[ref][RIGID], lms[k][RIGID])).as_rotvec()
    np.savez_compressed(args.out, t=np.arange(len(lms)) / fps, ok=oks, rotvec=rot, landmarks=lms, ref_frame=ref, fps=fps,
                        size=(W, H))
    eul = np.degrees(R.from_rotvec(rot[oks]).as_euler("YXZ"))
    print(f"{len(lms)} frames, face in {oks.mean() * 100:.1f}%, {time.perf_counter() - t0:.0f} s")
    print("yaw/pitch/roll deg (camera frame, rel. to ref) p5/p50/p95:",
          np.round(np.percentile(eul, [5, 50, 95], axis=0), 1).tolist())
    print("wrote", args.out)


if __name__ == "__main__":
    main()
