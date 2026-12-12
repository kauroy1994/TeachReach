# Architecture

```
Browser (Chrome / Edge)
  |  http://localhost:8080   TeachReach site = this repository (run_teachreach.bat / run.sh)
  |     office.html -> assets/tutor/twin.js -> imports http://127.0.0.1:8000/embed/teachreach-twin.js
  |  http://127.0.0.1:8000   stand-alone twin page (web/index.html)
  v
Twin server, port 8000 (server/app.py; Windows or Linux, twin/.venv)
  |-- static files: web/ (page, avatar driver, patched LAM renderer, heads)
  |-- /ws         stand-alone page: question -> BM25 over twin/course -> brain -> reply + voice
  |-- /embed/ws   TeachReach: "ask" (BM25 over TeachReach's passages, module boost) and "speak" (text -> voice)
  |-- ws://127.0.0.1:8100/speak   voice + face-motion service (tools/voice; Linux/WSL, GPU)
  |                               Qwen3-TTS voice clone -> LAM Audio2Expression (ARKit-52 frames)
  |-- http://localhost:11434      Ollama brain (qwen3:4b-instruct), or the Claude / Gemini API
```

| Where | What |
|---|---|
| `twin/.venv` | Twin server environment (`setup.bat` / `setup.sh`) |
| `~/teachreach-twin` (Linux/WSL) | Voice service environment and models (`tools/voice/setup_voice.sh`) |
| `tutor-worker/generated/sources.json` | TeachReach's published passages, built by `scripts/build_tutor_index.py` |
| `twin/web/assets/*.zip` + `.json` | 3D heads and their photo-gaze calibration |
| `twin/voices/` | Voice prompts (yours; ignored by git) |

## One answer, step by step
1. The student asks in the TeachReach tutor box. `chat.js` first tries prepared answers (no model); for a new
   question with the twin active it calls `TeachReachTwin.ask(module, question)`.
2. `/embed/ws` retrieves the 4 best passages (BM25, x1.5 for the open module), builds the persona prompt (the course's
   teacher name, "answer only from the course material", hand-off topics, "say you are an AI", emotion tag) and calls
   the brain. The reply comes back with its emotion tag, a hand-off flag and the passages as references.
3. `chat.js` shows the answer and references, then calls `TeachReachTwin.speak(text)`.
4. The server relays the text to the voice service, which streams ~1 s chunks: cloned-voice audio plus 30 fps ARKit
   blendshapes made from that audio. First audio arrives ~0.4-0.6 s after the text.
5. In the browser `avatar_lam.js` schedules the audio gap-free on a WebAudio clock and, every frame, picks the face
   frame for the current audio time: mouth and jaw from Audio2Expression, smile and brows from the emotion tag, blinks
   at human rates from its own controller, eye contact by placing the camera on the photo's gaze line, head motion
   from the head's `animation.glb` clips per state (idle, listening, thinking, speaking). `mouth_layer.js` draws teeth
   and the mouth cavity, which the LAM head does not have.
6. If the voice service is down, the server answers `voice_fallback` and the page uses the browser's speech
   synthesis with a simple jaw movement.

The stand-alone page (`/ws`) does the same with the files in `twin/course` and the top-level `teacher:` persona.

## The vendored renderer
`web/vendor/lam-renderer/` is `gaussian-splat-renderer-for-lam` 0.0.9-alpha.2 (npm, MIT), patched by
`tools/web/patch_lam_renderer.py`: the head turns on the neck instead of turning the whole bust, a listening clip slot,
an overlay scene for the teeth layer, and a body fade (see `VERSION.txt`).

## Security model
Everything listens on `127.0.0.1` only and has no login: it is meant for one person on their own computer.
- `/embed/ws` accepts only page origins in `embed: allowed_origins`; `/ws` accepts the twin's own page.
- Questions are capped at 2,000 characters and spoken text at 6,000.
- `assets/tutor/twin.js` loads the twin only on `localhost` / `127.0.0.1` pages and only from a `localhost` /
  `127.0.0.1` server, so a link cannot make the public site load code from elsewhere.
- Do not expose ports 8000 or 8100 to a network: anyone who can reach them could make the voice service speak any text
  in the configured voice.

## Capacity
On an RTX 5070 (12 GB) the voice service runs at ~2.8x real time for one stream; two simultaneous speakers fit, three
do not. Measurements and the cost model: `research/measure/` and `research/cost_model.xlsx`.
