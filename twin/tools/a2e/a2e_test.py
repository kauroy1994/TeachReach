"""LAM Audio2Expression (streaming): loader used by the voice service, and a test on WAV files.

Usage (Linux/WSL): ~/teachreach-twin/.venv/bin/python tools/a2e/a2e_test.py <wav> [wav ...]
Feeds audio in 1 s chunks (as the live service will), times each chunk, writes <wav>.arkit.json next to the wav:
{"names": [52 ARKit names], "fps": 30, "frames": [[52 floats], ...]}.
"""
import json
import os
import sys
import time
from pathlib import Path

import numpy as np
import soundfile as sf
import torch

# Installed by tools/voice/setup_voice.sh under TWIN_HOME (default ~/teachreach-twin); each path can be overridden.
TWIN_HOME = Path(os.environ.get("TWIN_HOME", Path.home() / "teachreach-twin")).expanduser()
A2E_DIR = Path(os.environ.get("A2E_DIR", TWIN_HOME / "LAM_Audio2Expression"))
WEIGHT = Path(os.environ.get("A2E_WEIGHT", TWIN_HOME / "a2e" / "pretrained_models" / "lam_audio2exp_streaming.tar"))


def load_a2e():
    for p, what in ((A2E_DIR, "LAM_Audio2Expression code"), (WEIGHT, "Audio2Expression weights")):
        if not p.exists():
            raise SystemExit(f"{what} not found at {p}. Run tools/voice/setup_voice.sh (or set A2E_DIR / A2E_WEIGHT).")
    os.chdir(A2E_DIR)
    sys.path.insert(0, str(A2E_DIR))
    argv, sys.argv[:] = sys.argv[:], sys.argv[:1]
    from engines.defaults import default_config_parser, default_setup
    from engines.infer import INFER
    from models.utils import ARKitBlendShape
    import models.network as net
    from transformers.models.wav2vec2.configuration_wav2vec2 import Wav2Vec2Config

    class EagerConfig(Wav2Vec2Config):  # transformers 5: their encoder sets output_attentions, which sdpa rejects
        @classmethod
        def from_pretrained(cls, *a, **k):
            return Wav2Vec2Config.from_pretrained(*a, attn_implementation="eager", **k)
    net.Wav2Vec2Config = EagerConfig
    # encoder path that does not exist -> built from wav2vec2_config.json; its weights come from the checkpoint
    cfg = default_config_parser("configs/lam_audio2exp_config_streaming.py",
                                {"weight": str(WEIGHT), "ex_vol": False,
                                 "model.backbone.pretrained_encoder_path": "/nonexistent/wav2vec2-base-960h"})
    cfg = default_setup(cfg)
    infer = INFER.build(dict(type=cfg.infer.type, cfg=cfg))
    infer.model.eval()
    sys.argv[:] = argv
    return infer, list(ARKitBlendShape)


def run(infer, wav, sr, chunk_s=1.0):
    ctx, out, times = None, [], []
    step = int(sr * chunk_s)
    for i in range(0, len(wav), step):
        t0 = time.perf_counter()
        res, ctx = infer.infer_streaming_audio(wav[i:i + step].astype(np.float32), sr, ctx)
        torch.cuda.synchronize()
        times.append(time.perf_counter() - t0)
        out.append(res["expression"])
    return np.concatenate(out, 0), times


def main():
    wavs = sys.argv[1:]
    if not wavs:
        raise SystemExit("usage: a2e_test.py <wav> [wav ...]")
    t0 = time.perf_counter()
    infer, names = load_a2e()
    print("load_s", round(time.perf_counter() - t0, 1), "names", len(names), names[:3], names[-2:])
    w0, sr0 = sf.read(wavs[0], dtype="float32")
    run(infer, w0[: sr0 * 2], sr0)  # warm-up
    torch.cuda.reset_peak_memory_stats()
    for p in wavs:
        wav, sr = sf.read(p, dtype="float32")
        exp, times = run(infer, wav, sr)
        j = {k: round(float(exp[:, names.index(k)].max()), 3) for k in ("jawOpen", "mouthClose", "eyeBlinkLeft",
                                                                        "mouthSmileLeft", "browInnerUp")}
        print(Path(p).name, "audio_s", round(len(wav) / sr, 2), "frames", exp.shape, "chunk_ms mean",
              round(1000 * float(np.mean(times[1:] or times)), 1), "max", round(1000 * max(times), 1), "max per key", j)
        Path(p + ".arkit.json").write_text(json.dumps({"names": names, "fps": 30,
                                                       "frames": np.round(exp, 4).tolist()}))
    print("peak_vram_gib", round(torch.cuda.max_memory_allocated() / 2**30, 2))


if __name__ == "__main__":
    main()
