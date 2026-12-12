# Teacher twin on Windows 11: step-by-step setup

This guide sets up the full TeachReach teacher twin on one Windows PC: the TeachReach site, the 3D heads in office
hours, the local brain and the cloned voice with face motion. Every step ends with a **Check**. Run
`tools\check_setup.py` (step 10) at any time to see what is ready. Linux: [SETUP_LINUX.md](SETUP_LINUX.md).

## Contents
1. [What you need](#1-what-you-need)
2. [How to type commands](#2-how-to-type-commands)
3. [Install the Windows programs](#3-install-the-windows-programs)
4. [Get the code](#4-get-the-code)
5. [Set up the twin server](#5-set-up-the-twin-server)
6. [Install the brain (Ollama)](#6-install-the-brain-ollama)
7. [Install WSL](#7-install-wsl)
8. [Install the voice service](#8-install-the-voice-service)
9. [Add a voice prompt](#9-add-a-voice-prompt)
10. [Run everything](#10-run-everything)
11. [Daily use](#11-daily-use)
12. [Troubleshooting](#12-troubleshooting)

You can stop after step 6 (level 2: 3D head + brain, browser voice) and add steps 7-9 later.

---

## 1. What you need

- **Windows 11** (Windows 10 22H2 also works) with an **administrator account** (installing WSL needs it).
- **An NVIDIA graphics card with at least 12 GB of memory** for the cloned voice (step 8). Tested on RTX 5070 12 GB
  and RTX 5090; RTX 3060 12 GB, 4070 or better should also work. To check yours: press **Ctrl+Shift+Esc**, click
  **Performance**, click **GPU**. The name is at the top right; "Dedicated GPU memory" must be 12 GB or more.
- **40 GB of free disk space** on drive C:.
- **An internet connection** for the setup. Afterwards everything runs offline, except the "Register a new question"
  form (Google Forms).
- **Chrome or Edge.**

---

## 2. How to type commands

**PowerShell (Windows).** Click Start, type `PowerShell`, click **Windows PowerShell**. To run a command, copy it from
this guide, right-click in the PowerShell window to paste, and press **Enter**. Wait until the line ending in `>`
comes back before the next command.

**Ubuntu (Linux inside Windows).** Set up in step 7. Most Linux commands here are started from PowerShell with
`wsl -d Ubuntu-24.04 ...`, so you rarely open Ubuntu yourself.

Tips: a line starting with `#` is a comment. If Ubuntu asks for a **password**, type your Linux password (nothing
appears while you type) and press Enter. Long downloads can show no progress for minutes: do not close the window.

---

## 3. Install the Windows programs

### 3.1 NVIDIA driver
Install the newest **Game Ready** or **Studio** driver (version **570 or newer**) from
https://www.nvidia.com/Download/index.aspx or the NVIDIA App, then restart.

**Check:** `nvidia-smi` in PowerShell shows a table with your card and "CUDA Version: 12.8" or higher.

### 3.2 Python
Download **Python 3.12 (Windows installer, 64-bit)** from https://www.python.org/downloads/windows/. On the first
screen **tick "Add python.exe to PATH"**, then click **Install Now**. (3.10 to 3.14 work.)

**Check:** reopen PowerShell; `py -3 --version` shows `Python 3.x`.

### 3.3 Git
Download **64-bit Git for Windows Setup** from https://git-scm.com/download/win and click **Next** on every screen.

**Check:** reopen PowerShell; `git --version` shows `git version 2.x`.

---

## 4. Get the code

```powershell
cd C:\
git clone https://github.com/kauroy1994/TeachReach.git
```
This creates **`C:\TeachReach`**. Every command below uses that path. If you clone somewhere else, **use a path
without spaces** and replace `C:\TeachReach` with yours.

**Check:** `C:\TeachReach\twin\setup.bat` exists.

---

## 5. Set up the twin server

1. Open `C:\TeachReach\twin` in File Explorer.
2. Double-click **`setup.bat`**. It installs the Python packages (1-3 minutes) and builds the TeachReach passages the
   brain answers from (about 1 minute). If Windows says "Windows protected your PC", click **More info**, then
   **Run anyway**.
3. When it says **"Setup finished"**, press any key.

**Check:** `C:\TeachReach\twin\.venv` and `C:\TeachReach\tutor-worker\generated\sources.json` exist, and setup printed
`1406 verified public source passages` (the number grows when the courses grow).

---

## 6. Install the brain (Ollama)

The brain writes answers to new questions. By default it is a small local model (Qwen3 4B, 2.5 GB) run by Ollama: no
account or internet needed after the download.

1. Download and install **OllamaSetup.exe** from https://ollama.com/download/windows. Ollama runs in the background
   (a llama icon near the clock) and starts with Windows.
2. In PowerShell:
   ```powershell
   ollama pull qwen3:4b-instruct
   ```

**Check:** `ollama list` shows `qwen3:4b-instruct`.

Use exactly `qwen3:4b-instruct`: the plain `qwen3:4b` "thinks" for up to a minute before every answer. To use the
Claude or Gemini API instead, see [CONFIGURATION.md](CONFIGURATION.md#the-brain).

**Level 2 is ready now.** You can skip to [step 10](#10-run-everything): you get the 3D heads and the brain, spoken
with the browser's voice.

---

## 7. Install WSL

WSL runs Linux inside Windows. The voice service needs Linux to use the graphics card.

1. Open **PowerShell as administrator** (Start, type `PowerShell`, right-click **Windows PowerShell**, **Run as
   administrator**) and run:
   ```powershell
   wsl --install -d Ubuntu-24.04
   ```
2. **Restart the PC** when asked.
3. An **Ubuntu** window opens after the restart (or open "Ubuntu 24.04" from Start). Create a Linux user: any
   **username** (lower case) and a **password** you remember. Close the window when you see a prompt ending in `$`.

**Check:** in a normal PowerShell, `wsl -d Ubuntu-24.04 -- nvidia-smi` shows the same table as in 3.1. (Linux uses the
Windows driver: **never install an NVIDIA driver inside Ubuntu**.)

If `wsl --install` says virtualization is disabled, turn on **Intel VT-x / AMD-V (SVM)** in the PC's BIOS/UEFI
settings, then repeat. If you already had WSL with Ubuntu 24.04 under another name, see
[Troubleshooting](#12-troubleshooting).

---

## 8. Install the voice service

The voice service makes the cloned voice (Qwen3-TTS) and the face motion (LAM Audio2Expression) on the graphics card.
Run the blocks below **in a normal PowerShell (not administrator)**, one after another.

### 8.1 Tell PowerShell where the twin folder is in Linux
Run this first, and again in every new PowerShell window before 8.2-8.3:
```powershell
$d = wsl -d Ubuntu-24.04 wslpath -a 'C:\TeachReach\twin'
$d
```
**Check:** it prints `/mnt/c/TeachReach/twin`.

### 8.2 System packages (2-5 minutes)
```powershell
wsl -d Ubuntu-24.04 -u root -- bash "$d/tools/voice/setup_voice_system.sh"
```
**Check:** it ends with your graphics card's name and `System packages installed.`

### 8.3 Voice and face-motion models (15-40 minutes, about 9 GB)
```powershell
wsl -d Ubuntu-24.04 -- bash "$d/tools/voice/setup_voice.sh"
```
It installs a Python environment, the voice model (2.4 GB) and the face-motion model (400 MB) into
`~/teachreach-twin` inside Ubuntu, at pinned versions. Running it again skips what is done.

**Check:** step 5/5 prints `torch 2.11.0+cu128 | transformers 5.15.1 | GPU: <your card>` and the script ends with
`Voice service installed`. If it shows `GPU: NOT AVAILABLE`, see [Troubleshooting](#12-troubleshooting).

---

## 9. Add a voice prompt

No voice recordings come with the repository. Record **20-30 seconds of your own voice** (normal sentences, quiet
room, phone or headset microphone), then put two files in `C:\TeachReach\twin\voices\`:
- `default.wav`: the recording,
- `default.txt`: the exact words spoken in it, on one line.

Details, converting other formats and cutting a clip from a video: [voices/README.md](../voices/README.md).

**Check:** test the voice service by hand:
```powershell
wsl -d Ubuntu-24.04 -- bash "$d/tools/voice/run_voice.sh"
```
After 10-30 s it prints `voice service ready in ... s, voices: default=...`. Open http://127.0.0.1:8100/health: it
shows `"ok":true`. Press **Ctrl+C** to stop it; `run.bat` starts it from now on.

---

## 10. Run everything

1. **Ollama is running** (llama icon near the clock; else start "Ollama" from Start).
2. Double-click **`run.bat`** in `C:\TeachReach\twin`:
   - a window **"teacher voice (WSL)"** opens; wait for `voice service ready` (10-30 s),
   - the server starts and the browser opens **http://127.0.0.1:8000**, the stand-alone twin page.
3. Double-click **`run_teachreach.bat`**. The browser opens CS 483/583 Module 01 office hours at
   http://localhost:8080 with Prof. Roy's 3D head.
4. **Click once on the page**: browsers play sound only after a click.
5. Try it:
   - in the FAQ library, pick a question and click **Listen to answer**: the head speaks it;
   - type a question in **"Ask the TeachReach tutor"** and click **Ask question**: the first answer takes 5-20 s
     (the brain loads), later ones 1-3 s. It shows references to the course passages it used.

**Check:** in PowerShell, from `C:\TeachReach\twin`:
```powershell
.venv\Scripts\python tools\check_setup.py
```
Every line shows `ok` (a `warn` on the voice service means the browser voice is used). You hear your cloned voice and
the head's lips move with it.

Other courses: in the top bar use **TeachReach Home**, pick a course, a module and **Office hours**:
- CS 691: http://localhost:8080/courses/neurosymbolic-ai/module-01/office.html (Yuqi Zhou's head)
- CS 696: http://localhost:8080/courses/research-mentoring/module-01/ (the tutor answers under Yuqi Zhou's name; its
  pages have no portrait, so no 3D head)

All heads speak with the voice in `voices\default.*` unless you add per-course voices
([CONFIGURATION.md](CONFIGURATION.md#heads-and-voices-per-course)).

---

## 11. Daily use

**Start:** Ollama running, double-click `run.bat`, wait for "voice service ready", double-click `run_teachreach.bat`.

**Stop:** close the "teacher voice (WSL)", `run.bat` and `run_teachreach.bat` windows (or press Ctrl+C in each).

**GPU memory:** voice service ~3.5 GB, brain ~3 GB, each 3D head tab ~1 GB. On a 12 GB card close games and other GPU
programs and keep one or two office-hours tabs open.

**When TeachReach's courses change** (after `git pull`), run `setup.bat` again: it rebuilds the passages.

**Settings** (names, heads, voices, brain): [CONFIGURATION.md](CONFIGURATION.md).

---

## 12. Troubleshooting

**The voice is robotic (browser voice) and the lips only flap.** The voice service is not running or not ready. Look
at the "teacher voice (WSL)" window, or run the step 9 check command to see the message:
- `Voice service not installed`: step 8.3 did not finish. Run it again.
- `Default voice prompt missing`: put `default.wav` and `default.txt` in `twin\voices` (step 9).
- `Voice model not found` or `LAM_Audio2Expression ... not found`: run step 8.3 again.
- `CUDA out of memory`: close other GPU programs and browser tabs, then start `run.bat` again.
- The window says `WSL distro "Ubuntu-24.04" not found`: see the next item.

**`There is no distribution with the supplied name`.** Your Ubuntu has another name. Run `wsl -l -v` to see it, use
that name instead of `Ubuntu-24.04` in the commands above, and run once `setx WSL_DISTRO <name>`, then reopen windows.
If you installed the voice service as a Linux user that is not the distro's default user, also run
`setx WSL_USER <user>`.

**`GPU: NOT AVAILABLE` in step 8.3.** `wsl -d Ubuntu-24.04 -- nvidia-smi` must work (step 7 check). Update the Windows
NVIDIA driver to 570+ and run `wsl --update` in PowerShell, then `wsl --shutdown` and try again.

**`$'\r': command not found` when running a `.sh` script.** The scripts got Windows line endings (for example if the
repository was downloaded as a zip and extracted by a tool that converts them). Clone with git as in step 4, or in
Ubuntu run `sudo apt-get install -y dos2unix && dos2unix /mnt/c/TeachReach/twin/tools/*/*.sh`.

**"Ask question" gives no answer, or a hosted-tutor message.** Run `check_setup.py`. For Ollama: `ollama list` must
show `qwen3:4b-instruct`; if `ollama` is not found, start Ollama from the Start menu.

**TeachReach shows the still portrait instead of the 3D head.**
- `run.bat` is not running (the head comes from port 8000). Start it, then reload the page (F5).
- Open the site at `http://localhost:8080/...` (other addresses must be added to `embed: allowed_origins` in
  `config.yaml`). The public github.io site never loads the twin.
- Port 8000 is used by another program: the `run.bat` window shows `error while attempting to bind`. Close that
  program, or start the server on another port (edit the port in `run.bat`) and open the page with
  `?twin=http://127.0.0.1:<port>` once (it is remembered).
- The browser has no WebGL 2: use a current Chrome or Edge with "Use graphics acceleration" on.

**No sound.** Click once on the page. Check the Windows volume and output device. Reload after plugging in headphones.

**The page at http://localhost:8080 does not open.** `run_teachreach.bat` is not running.

**`run.bat` says "The server is not installed yet".** Step 5 did not finish. Run `setup.bat` again.

**Answers name the wrong teacher.** The answer text follows the course pages; the `name` in `config.yaml` only says
whose twin it is ([CONFIGURATION.md](CONFIGURATION.md#names)).

To reach Ubuntu's files from File Explorer, type `\\wsl$\Ubuntu-24.04\home` in the address bar.
