# Configuration (`twin/config.yaml`)

All settings are in `twin/config.yaml`. Paths in it are relative to the `twin/` folder. Keep the indentation (spaces
at the start of lines): it is part of the format. **Restart `run.bat` / `run.sh` after a change**; the voice service
loads voices at start.

## Names
Under `embed: teachreach: courses:`, each TeachReach course (key = its folder under `courses/`) can have a
`teacher:` block:
```yaml
      neurosymbolic-ai:          # CS 691
        teacher:
          name: "Yuqi Zhou"
          course: "CS 691 Neurosymbolic Artificial Intelligence"
```
`name` is the person the twin represents ("I am the AI twin of ..."). Courses without a block use
`embed: teachreach: teacher:`. The answers themselves follow the course pages, so "who teaches the course" is
answered from the syllabus. The stand-alone page (port 8000) uses the `teacher:` block at the top of the file and the
sample notes in `twin/course/` (replace them with your own course files: `.md`, `.txt`, `.pdf`, `.pptx`).

`handoff_topics` lists what the twin passes to the real teacher instead of answering.

## Heads and voices per course
- `avatar: asset:` is the default head (`assets/closeup_t03_j3.zip`, Yuqi Zhou). `""` shows a 2D placeholder face.
- Under a course, `avatar: assets/cs483_t20.zip` switches that course to another head (Prof. Roy for CS 483/583).
- `voice: voices:` names the voice prompts. Each is `<path>.wav` (20-30 s of clear speech) + `<path>.txt` (its exact
  words). `default` is required for the cloned voice; others are optional:
  ```yaml
  voice:
    voices:
      default: voices/default
      roy: voices/roy
  ```
  and under a course: `voice: roy`. A course whose voice is missing uses `default`.
- `voice: enabled: false` turns the voice service off (browser voice everywhere).

Preview another head on the stand-alone page without editing the file: `http://127.0.0.1:8000/?head=cs483_t20`.
Another voice: `?voice=<name>`.

## The brain
`brain: provider:`
- `ollama` (default): local model `brain: ollama: model:` (`qwen3:4b-instruct`, ~2.5 GB). Free and offline. A larger
  model answers better if it fits next to the voice service in GPU memory (an 8B model does not fit on 12 GB).
- `claude_api`: Anthropic Claude (`model` for most questions, `strong_model` for "why / compare / derive"). Needs the
  environment variable `ANTHROPIC_API_KEY`.
- `gemini`: Google Gemini. Needs `GEMINI_API_KEY`.
- `file_bridge`: a person answers by hand by writing JSON files into `twin/bridge/` (for tests without any model).

Set a key once (Windows PowerShell: `setx ANTHROPIC_API_KEY "your-key"`, then reopen windows; Linux: `export` it in
your shell profile). **Never put a key in `config.yaml`** or commit it. With an API brain, questions and course
passages are sent to that provider.

The local 4B model answers from the passages and declines off-course questions, but it is weaker than an API model: it
sometimes names the wrong source or adds a detail of its own.

## Retrieval
`retrieval: top_k` passages per answer (4), `chunk_words` / `overlap_words` for the stand-alone page's course files.
`embed: teachreach: module_boost` (1.5) prefers passages from the student's current module. The passages come from
`embed: teachreach: sources` (`../tutor-worker/generated/sources.json`, built by `setup.bat` / `setup.sh`).

## Which pages may use the head
`embed: allowed_origins` lists the page addresses allowed to load the head and talk to `/embed/ws`. The default allows
`http://localhost:8080` and `http://127.0.0.1:8080` (`run_teachreach.bat` / `run.sh`). If you serve the site on
another port, add it here.

## Server
`server: host / port` document the defaults; the launchers pass `--host 127.0.0.1 --port 8000` to uvicorn. Keep the
host at `127.0.0.1`: the server has no login and is meant for this computer only. If you change the port, open the
site once with `?twin=http://127.0.0.1:<port>`.

## Page options (stand-alone twin page)
`?head=<name>` another head from `web/assets`, `?voice=<name>`, `?teeth=0` hides the teeth layer, `?bodyfade=0`
turns off the shoulder fade, `?gaze=1` enables eye-direction blendshapes, `?closeup=1&jawtest=-0.3` holds the jaw
open for inspection.
