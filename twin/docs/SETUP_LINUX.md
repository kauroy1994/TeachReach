# Teacher twin on Ubuntu 24.04

Setup for native Linux (tested on Ubuntu 24.04; other recent Debian/Ubuntu releases should work with the same
packages). Windows: [SETUP_WINDOWS.md](SETUP_WINDOWS.md). Steps 1-3 give level 2 (3D heads + brain, browser voice);
steps 4-5 add the cloned voice and face motion.

## Requirements
- Python 3.10+, git, a WebGL2 browser (Chrome, Edge, Firefox).
- Level 3: an **NVIDIA GPU with 12 GB+** and the NVIDIA driver **570 or newer** (`nvidia-smi` works and shows CUDA
  12.8+), ~40 GB of disk. The CUDA toolkit is **not** needed: PyTorch brings its own CUDA libraries.

## 1. Code and twin server
```bash
sudo apt-get install -y git python3-venv
git clone https://github.com/kauroy1994/TeachReach.git ~/TeachReach
cd ~/TeachReach/twin
./setup.sh
```
`setup.sh` creates `twin/.venv`, installs the server packages and builds the TeachReach passages.

**Check:** it prints `1406 verified public source passages` (or more) and `Setup finished`.

## 2. Brain (Ollama)
```bash
curl -fsSL https://ollama.com/install.sh | sh     # or see https://ollama.com/download/linux
ollama pull qwen3:4b-instruct
```
**Check:** `ollama list` shows `qwen3:4b-instruct`. Use the `-instruct` model (plain `qwen3:4b` "thinks" for up to a
minute per answer). API brains (Claude, Gemini): [CONFIGURATION.md](CONFIGURATION.md#the-brain).

## 3. Run (level 2)
```bash
./run.sh
```
It starts the twin server (http://127.0.0.1:8000) and the TeachReach site (http://localhost:8080) and prints the
office-hours address. Open http://localhost:8080/courses/ml-foundations/module-01/office.html, click once on the
page (browsers only play sound after a click), and ask a question. Ctrl+C stops everything.

## 4. Voice service (level 3)
```bash
sudo bash tools/voice/setup_voice_system.sh      # git, curl, ffmpeg, build tools (2-5 minutes)
bash tools/voice/setup_voice.sh                  # Python 3.12 env, voice + face-motion models (15-40 min, ~9 GB)
```
Everything goes into `~/teachreach-twin` (set `TWIN_HOME` to use another folder, for both setup and run). Versions and
model revisions are pinned in the script and in `tools/voice/requirements-voice.txt`.

**Check:** step 5/5 prints `torch 2.11.0+cu128 | transformers 5.15.1 | GPU: <your card>`.

## 5. Voice prompt
No voice recordings ship with the repository. Put a 20-30 s recording of **your own voice** in `voices/default.wav` and
its exact words in `voices/default.txt` ([voices/README.md](../voices/README.md)).

**Check:**
```bash
bash tools/voice/run_voice.sh      # prints "voice service ready in ... s, voices: default=..." ; Ctrl+C to stop
```
Then `./run.sh` starts the voice service with the rest. Check everything with:
```bash
.venv/bin/python tools/check_setup.py
```

## Notes
- **Running inside WSL instead of Windows:** the Linux scripts work in WSL too, but Ollama installed on Windows is not
  reachable from WSL at `localhost`. Install Ollama inside WSL as above, or use the Windows setup.
- **GPU memory:** voice service ~3.5 GB, brain ~3 GB, each 3D head tab ~1 GB.
- **After `git pull`**, run `./setup.sh` again to rebuild the passages.
- **Troubleshooting:** the messages and fixes in [SETUP_WINDOWS.md](SETUP_WINDOWS.md#12-troubleshooting) apply,
  except the WSL-specific ones.
