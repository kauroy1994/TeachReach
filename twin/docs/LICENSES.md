# Licences, likeness and voice

Checked December 2026. Re-check before any commercial use. Machine-readable list with sources and versions:
[models/manifest.json](../models/manifest.json).

## Faces and voices of real people
- **3D heads** `web/assets/cs483_t20.*` (Prof. Kaushik Roy) and `web/assets/closeup_t03_j3.*` (Yuqi Zhou) are included
  with their permission **for use with TeachReach only**: running the TeachReach office hours locally, and research on
  this system. Do not use them for other purposes, do not pass them on separately, and do not publish recordings in
  which they say things without asking the person.
- **No voice recordings are included.** Use your own voice or a voice whose owner agreed in writing.
- Keep the **"AI likeness and voice"** label that every page with a head shows, and the twin's statement that it is an
  AI. Synthetic voice and face can say things the person never said.

## This repository
The repository has no licence file: public access permits inspection; reuse and redistribution need the owner's
permission unless a component below says otherwise.

## Components used at run time
| Component | Role | Licence |
|---|---|---|
| Qwen3-TTS 12Hz 0.6B Base | Voice cloning TTS | Apache-2.0 (code and weights) |
| faster-qwen3-tts 0.5.4 | Streaming runtime for Qwen3-TTS | MIT |
| LAM Audio2Expression (code + streaming weights) | Audio -> face blendshapes | Apache-2.0 |
| gaussian-splat-renderer-for-lam 0.0.9-alpha.2 (vendored, patched) | Browser head renderer | MIT (`web/vendor/lam-renderer/LICENSE`) |
| Qwen3 4B Instruct (through Ollama) | Default brain | Apache-2.0 |
| Ollama | Local model runtime | MIT |
| FastAPI, uvicorn, PyYAML, httpx, pypdf, python-pptx | Twin server | MIT / BSD / Apache-2.0 |
| Claude API / Gemini API (optional) | Brain | Provider terms; questions and passages are sent to the provider |

## Components used to build heads (not needed to run)
| Component | Licence |
|---|---|
| LAM code | Apache-2.0 |
| **LAM-20K weights** | **CC BY-NC 4.0** per the GitHub LICENSE_WEIGHT file (the Hugging Face card says Apache-2.0); treated as **non-commercial** |
| **FLAME 2023** (bundled in LAM-assets; its topology underlies the shipped heads) | **Non-commercial research only.** FLAME 2023 Open (CC-BY-4.0) exists and would be needed for commercial use |
| Blender 4.2 LTS | GPL-3.0 (a tool, not shipped) |
| MediaPipe, OpenCV, faster-whisper (prep tools) | Apache-2.0 / Apache-2.0 / MIT |

Because of FLAME 2023 and the LAM-20K weights, the shipped heads and any head built with these tools are for
**non-commercial research use**.

## Compliance notes
AI and synthetic-media disclosure (e.g. EU AI Act Art. 50), student privacy (FERPA: keep personal information out of
questions; the local setup sends nothing out unless an API brain is configured), consent and ownership of a teacher's
likeness and voice, and answering only from course material.
