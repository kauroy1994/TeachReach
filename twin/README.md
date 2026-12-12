# TeachReach teacher twin (run it on your own computer)

The public TeachReach site (https://kauroy1994.github.io/TeachReach/) is static: its Digital Professor is a portrait
with recorded or synthesized speech. This folder adds the full **teacher twin** for people who run TeachReach on
their own computer:

- **3D head** of the instructor in the office-hours pages, rendered in the browser (LAM Gaussian-splat head, WebGL2),
  with lip-sync, blinks, eye contact and head motion.
- **Cloned voice** that speaks every tutor answer and "Listen" explanation (Qwen3-TTS), with **face motion** driven by
  that audio (LAM Audio2Expression).
- **A local brain** that answers new questions from TeachReach's 1,406 published course passages (Qwen3 4B through
  Ollama by default; Claude or Gemini APIs optional), with references to the passages it used.

Everything runs locally: the GPU voice service, the brain, the twin server and the site.

| Head | Person | Used for |
|---|---|---|
| `web/assets/cs483_t20.zip` | Prof. Kaushik Roy | CS 483/583 office hours |
| `web/assets/closeup_t03_j3.zip` | Yuqi Zhou | CS 691, CS 696 office hours and the stand-alone twin page |

The heads are included with both people's permission, for use with TeachReach only. **No voice recordings are
included**: you record your own 20-30 s voice prompt (or use someone's with their written consent). See
[voices/README.md](voices/README.md) and [docs/LICENSES.md](docs/LICENSES.md).

## Pick how much to set up

| Level | What you get | Needs |
|---|---|---|
| **1. Site** | The TeachReach site exactly as on GitHub Pages, served locally | Python 3.10+ (any OS) |
| **2. Site + head + brain** | The 3D head in office hours, answers from the local brain, spoken with the browser's voice and a simple mouth movement | Level 1, a WebGL2 browser (Chrome/Edge), Ollama (fast on a GPU, slower on the CPU) or a Claude/Gemini API key |
| **3. Full twin** | Cloned voice with lip-synced face motion | Level 2, an **NVIDIA GPU with 12 GB+**, Windows 11 with WSL2 or Ubuntu 24.04, ~40 GB disk |

Tested: Windows 11 + WSL2 Ubuntu 24.04 on an RTX 5070 (12 GB) and an RTX 5090 (32 GB); the Linux scripts on Ubuntu
24.04. Other NVIDIA cards with 12 GB+ and driver 570+ (RTX 3060 12 GB, 4070, 4080, 4090, ...) should work but were not
tested. macOS can run levels 1-2 with an API brain, not level 3.

## Quick start

Level 1 (any OS), from the repository root:
```
python -m http.server 8080
```
then open http://localhost:8080/.

Levels 2-3: follow the guide for your system. Each step has a check, and `tools/check_setup.py` reports what is ready.
- **Windows 11:** [docs/SETUP_WINDOWS.md](docs/SETUP_WINDOWS.md) (beginner-friendly, about 1-2 hours mostly downloads)
- **Ubuntu 24.04:** [docs/SETUP_LINUX.md](docs/SETUP_LINUX.md)

Short version for experienced users (Linux; Windows uses `setup.bat` / `run.bat` and the same voice scripts in WSL):
```
cd twin
./setup.sh                                        # server venv + TeachReach passages
sudo bash tools/voice/setup_voice_system.sh       # level 3: system packages
bash tools/voice/setup_voice.sh                   # level 3: voice + face-motion models (~9 GB, pinned)
cp ~/my_voice.wav voices/default.wav; echo "exact words of the clip" > voices/default.txt
ollama pull qwen3:4b-instruct                     # level 2: the brain
.venv/bin/python tools/check_setup.py
./run.sh                                          # then open the address it prints
```

## Documentation
| Page | Contents |
|---|---|
| [docs/SETUP_WINDOWS.md](docs/SETUP_WINDOWS.md) | Step-by-step setup on Windows 11 (WSL2 for the voice service) |
| [docs/SETUP_LINUX.md](docs/SETUP_LINUX.md) | Setup on Ubuntu 24.04 |
| [docs/CONFIGURATION.md](docs/CONFIGURATION.md) | Every setting in `config.yaml`: names, heads and voices per course, brain |
| [docs/ADD_A_TEACHER.md](docs/ADD_A_TEACHER.md) | Your own voice, and building a new 3D head from a photo (advanced) |
| [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) | What runs where, ports, protocols, how the head is driven |
| [docs/LICENSES.md](docs/LICENSES.md) | Licences of every model and component, likeness and voice terms |
| [research/README.md](research/README.md) | Measurements, the NAACL screencast scripts and earlier experiments |

## Folder
| Path | Contents |
|---|---|
| `server/` | FastAPI twin server: retrieval (BM25), persona, brain, voice relay, `/embed/ws` for TeachReach |
| `web/` | Stand-alone twin page, avatar driver (`avatar_lam.js`, `mouth_layer.js`), vendored patched LAM renderer, heads, TeachReach embed |
| `tools/voice/` | GPU voice + face-motion service and its setup scripts |
| `tools/lam/`, `tools/motion/`, `tools/prep/`, `tools/web/` | Building new heads, head-motion clips, preparing photos/voice clips, renderer patch |
| `tools/check_setup.py` | Reports which parts are ready |
| `voices/` | Your voice prompts (ignored by git) |
| `course/` | Sample course notes for the stand-alone twin page |
| `config.yaml` | All settings |
| `models/manifest.json` | Every model and component with source, version and licence |

The twin is a research demo, not a replacement for the instructor: it says it is an AI, answers only from course
material, hands sensitive topics (grades, extensions, accommodations, personal issues, integrity cases) to the real
teacher, and every page with a head shows "AI likeness and voice".
