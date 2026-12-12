"""Check which parts of the teacher twin are ready, and say what to do for the rest.

Usage (from the twin/ folder):  .venv\\Scripts\\python tools\\check_setup.py     (Linux: .venv/bin/python tools/check_setup.py)
It only reads files and asks the local services for their status; it changes nothing.
"""
import json
import pathlib
import sys
import urllib.request

TWIN = pathlib.Path(__file__).resolve().parents[1]
REPO = TWIN.parent
OK, WARN, FAIL = "ok  ", "warn", "FAIL"
results = []


def report(level, part, message, fix=""):
    results.append(level)
    print(f"[{level}] {part}: {message}")
    if fix and level != OK:
        print(f"       -> {fix}")


def get_json(url, timeout=2):
    with urllib.request.urlopen(url, timeout=timeout) as r:
        return json.loads(r.read().decode("utf-8"))


def main():
    setup = "setup.bat" if sys.platform == "win32" else "./setup.sh"
    run = "run.bat" if sys.platform == "win32" else "./run.sh"

    # 1. Python packages of the server
    try:
        import fastapi, uvicorn, websockets, yaml, httpx  # noqa: F401
        report(OK, "server packages", f"Python {sys.version.split()[0]}")
    except ImportError as e:
        report(FAIL, "server packages", f"missing ({e.name})", f"run {setup} and use the twin/.venv Python")
        return
    cfg = yaml.safe_load((TWIN / "config.yaml").read_text(encoding="utf-8"))

    # 2. TeachReach passages (the brain answers from them)
    src = (TWIN / cfg["embed"]["teachreach"]["sources"]).resolve()
    if src.is_file():
        count = len(json.loads(src.read_text(encoding="utf-8")))
        report(OK, "TeachReach passages", f"{count} passages in {src.relative_to(REPO.resolve())}")
    else:
        report(FAIL, "TeachReach passages", f"{src} not found", f"run {setup} (it builds them)")

    # 3. 3D heads
    heads = {"default": cfg.get("avatar", {}).get("asset", "")}
    heads.update({c: v["avatar"] for c, v in cfg["embed"]["teachreach"].get("courses", {}).items() if v.get("avatar")})
    for name, asset in heads.items():
        if not asset:
            report(WARN, f"3D head ({name})", "none set: the 2D placeholder face is used")
        elif (TWIN / "web" / asset).is_file():
            report(OK, f"3D head ({name})", asset)
        else:
            report(FAIL, f"3D head ({name})", f"web/{asset} not found", "fix avatar paths in config.yaml")

    # 4. Brain
    brain = cfg["brain"]["provider"]
    if brain == "ollama":
        o = cfg["brain"]["ollama"]
        try:
            models = [m["name"] for m in get_json(o["url"] + "/api/tags")["models"]]
            if o["model"] in models or o["model"] + ":latest" in models:
                report(OK, "brain (Ollama)", f"{o['model']} available")
            else:
                report(FAIL, "brain (Ollama)", f"model {o['model']} not downloaded", f"run: ollama pull {o['model']}")
        except OSError:
            report(FAIL, "brain (Ollama)", f"Ollama not reachable at {o['url']}",
                   "install Ollama (https://ollama.com/download) and start it, or set brain.provider to an API")
    elif brain in ("claude_api", "gemini"):
        import os
        key = "ANTHROPIC_API_KEY" if brain == "claude_api" else "GEMINI_API_KEY"
        if os.environ.get(key):
            report(OK, f"brain ({brain})", f"{key} is set")
        else:
            report(FAIL, f"brain ({brain})", f"{key} is not set", f"set the {key} environment variable")
    else:
        report(WARN, f"brain ({brain})", "answers come from the bridge/ folder by hand")

    # 5. Voice prompts (no recordings ship with the repo)
    voices = (cfg.get("voice") or {}).get("voices") or {}
    for name, base in voices.items():
        wav, txt = TWIN / f"{base}.wav", TWIN / f"{base}.txt"
        if wav.is_file() and txt.is_file():
            report(OK, f"voice prompt ({name})", f"{base}.wav + .txt")
        else:
            level = FAIL if name == "default" else WARN
            report(level, f"voice prompt ({name})", f"{base}.wav / .txt missing",
                   "record your own 20-30 s clip: see voices/README.md")

    # 6. Voice service (GPU)
    if not (cfg.get("voice") or {}).get("enabled"):
        report(WARN, "voice service", "disabled in config.yaml: pages use the browser voice")
    else:
        url = cfg["voice"]["url"].replace("ws://", "http://").rsplit("/", 1)[0] + "/health"
        try:
            h = get_json(url)
            if h.get("ok"):
                report(OK, "voice service", f"ready (voices: {', '.join(h.get('voices', {}))})")
            else:
                report(WARN, "voice service", "running but still warming up (15-30 s)")
        except OSError:
            report(WARN, "voice service", f"not running at {url}: pages use the browser voice",
                   f"install it (tools/voice/setup_voice.sh, see the setup guide) and start {run}")

    # 7. Twin server
    try:
        s = get_json(f"http://{cfg['server']['host']}:{cfg['server']['port']}/api/status")
        report(OK, "twin server", f"running, brain: {s['provider']}")
    except OSError:
        report(WARN, "twin server", "not running", f"start {run}")

    print()
    if FAIL in results:
        print("Some parts are missing (FAIL). The site still works without them, but not the full twin.")
    elif WARN in results:
        print("Ready, with the notes above.")
    else:
        print("Everything is ready. Open http://localhost:8080/courses/ml-foundations/module-01/office.html")


if __name__ == "__main__":
    main()
