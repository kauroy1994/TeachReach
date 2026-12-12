"""Does each narration sentence end with falling pitch? (A statement should; TTS sometimes ends one rising.)

Usage (any Python with numpy):  python end_pitch.py <dir> [id ...]
For <id>.wav: autocorrelation F0 track (10 ms hop), then over the last voiced stretch compare the median F0 of its
final 150 ms with the 300 ms before. Prints the ratio; > 1.04 = ends rising.
"""
import sys
import wave
from pathlib import Path

import numpy as np


def f0_track(x, sr, hop=0.01, win=0.04, fmin=60, fmax=190):
    n, h = int(win * sr), int(hop * sr)
    lo, hi = int(sr / fmax), int(sr / fmin)
    rms_all = np.sqrt(np.mean(x ** 2)) + 1e-9
    out = []
    for i in range(0, len(x) - n, h):
        f = x[i:i + n] - np.mean(x[i:i + n])
        e = np.sqrt(np.mean(f ** 2))
        if e < 0.1 * rms_all:
            out.append(np.nan); continue
        ac = np.correlate(f, f, "full")[n - 1:]
        ac /= ac[0] + 1e-9
        k = lo + int(np.argmax(ac[lo:hi]))
        out.append(sr / k if ac[k] > 0.3 else np.nan)
    return np.array(out)


def end_ratio(path):
    with wave.open(str(path)) as w:
        sr = w.getframerate()
        x = np.frombuffer(w.readframes(w.getnframes()), "<i2").astype(np.float32) / 32768
    f0 = f0_track(x, sr)
    voiced = np.where(~np.isnan(f0))[0]
    if len(voiced) < 20:
        return None, None
    # last voiced stretch: allow gaps up to 60 ms (consonants) inside it
    end = voiced[-1]
    start = end
    for v in voiced[::-1]:
        if start - v > 6:
            break
        start = v
    seg = f0[max(start, end - 45):end + 1]       # at most the last 450 ms of that stretch
    seg = seg[~np.isnan(seg)]
    if len(seg) < 8:
        return None, None
    tail, before = np.median(seg[-15:]), np.median(seg[:-15]) if len(seg) > 15 else np.median(seg[:len(seg) // 2])
    return float(tail / before), (float(before), float(tail))


if __name__ == "__main__":
    d = Path(sys.argv[1])
    ids = sys.argv[2:] or sorted(p.stem for p in d.glob("n*.wav") if not p.stem.endswith("_t"))
    for i in ids:
        r, hz = end_ratio(d / f"{i}.wav")
        if r is None:
            print(f"{i}: no clear pitch at the end")
        else:
            print(f"{i}: end/before = {r:.3f} ({hz[0]:.0f} -> {hz[1]:.0f} Hz){'   RISING' if r > 1.04 else ''}")
