"""Assemble the NAACL TeachReach screencast from the recorded scenes, cards and narration (ffmpeg in WSL).

Usage: .venv\\Scripts\\python.exe tools\\video\\build_naacl.py [--no-narration]
Inputs (video/naacl): rec/<scene>/clip.mp4 (record_scene.py + clip.sh), cards/*.jpg, sent/<id>_t.wav (narrate.py +
trim_narr.sh). Output: video/naacl/TeachReach_NAACL_screencast.mp4 (+ _no_narration.mp4 with --no-narration),
captions.srt, timeline.json.
Each segment: one clip window (start, end, speed) or a still card, padded to `dur`; narration sentences at `at` seconds.
"""
import argparse
import json
import os
import subprocess
import wave

ROOT = os.path.normpath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "video", "naacl"))
WSL_DISTRO = os.environ.get("WSL_DISTRO", "Ubuntu-24.04")
WSL_USER = os.environ.get("WSL_USER", "lam")
WROOT = subprocess.run(["wsl.exe", "-d", WSL_DISTRO, "wslpath", "-a", ROOT.replace("\\", "/")],
                       capture_output=True, text=True).stdout.strip()

# Script sections (demo/screencast.md): each group must add up to its slot exactly.
SCRIPT_SLOTS = [("0:00-0:17", 17), ("0:17-0:43", 26), ("0:43-0:58", 15), ("0:58-1:15", 17),
                ("1:15-1:30", 15), ("1:30-1:49", 19), ("1:49-2:09", 20), ("2:09-2:25", 16)]

SEGMENTS = [
    {"slot": 0, "name": "s1 office hours -> course directory", "clip": "s1", "ss": 2.0, "to": 17.589, "dur": 17.0,
     "say": [("n1a", 3.0), ("n1b", 11.4)]},
    {"slot": 1, "name": "s2 ML office hours: listen, stop, follow-up, course material", "clip": "s2", "ss": 0,
     "to": 23.593, "lead": 1.2, "dur": 26.0, "clip_audio": True, "say": [("n2a", 1.6), ("n2b", 14.8)]},
    {"slot": 2, "name": "s3 faculty recording studio", "clip": "s3", "ss": 0.3, "to": 8.6, "dur": 7.0,
     "say": [("n3a", 0.6)]},
    {"slot": 2, "name": "s3b Appendix B pilot screenshot", "card": "appendix", "dur": 8.0, "say": [("n3b", 0.3)]},
    {"slot": 3, "name": "s4 score threshold lab", "clip": "s4", "ss": 1.0, "to": 22.2, "speed": 1.25, "dur": 17.0,
     "say": [("n4a", 0.3), ("n4b", 4.2), ("n4c", 8.6)]},
    {"slot": 4, "name": "s5 neurosymbolic check", "clip": "s5", "ss": 0, "to": 15.38, "dur": 15.0,
     "say": [("n5a", 0.5), ("n5b", 4.0), ("n5c", 7.4)]},
    {"slot": 5, "name": "s6 research mentoring", "clip": "s6", "ss": 0, "to": 19.88, "speed": 1.1, "dur": 19.0,
     "say": [("n6a", 0.8), ("n6b", 10.0), ("n6c", 15.6)]},
    {"slot": 6, "name": "s7 pilot results", "card": "pilot", "dur": 20.0,
     "say": [("n7a", 1.0), ("n7b", 4.6), ("n7c", 13.0)]},
    {"slot": 7, "name": "s8 register a new question", "clip": "s8", "ss": 0, "to": 9.6, "dur": 9.6,
     "say": [("n8a", 2.0)]},
    {"slot": 7, "name": "s8b public demo URL + cost", "card": "end", "dur": 6.4, "say": [("n8b", 0.6)]},
]


def wav_dur(path):
    with wave.open(path) as w:
        return w.getnframes() / w.getframerate()


def srt_time(t):
    ms = int(round(t * 1000))
    return f"{ms // 3600000:02d}:{ms // 60000 % 60:02d}:{ms // 1000 % 60:02d},{ms % 1000:03d}"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--no-narration", action="store_true")
    a = ap.parse_args()
    texts = json.load(open(os.path.join(ROOT, "sentences.json"), encoding="utf-8"))
    cap = os.path.join(ROOT, "captions_text.json")      # caption text where the spoken text is respelled
    if os.path.exists(cap):
        texts.update(json.load(open(cap, encoding="utf-8")))
    for k, (label, secs) in enumerate(SCRIPT_SLOTS):
        got = sum(x["dur"] for x in SEGMENTS if x["slot"] == k)
        if abs(got - secs) > 0.005:
            raise SystemExit(f"script section {label} is {got:.2f} s, must be {secs} s")
    os.makedirs(os.path.join(ROOT, "seg"), exist_ok=True)
    sh = ["set -e", f"cd {WROOT}"]
    t, timeline, subs = 0.0, [], []
    for i, s in enumerate(SEGMENTS):
        out = f"seg/{i:02d}.mp4"
        ins, vf = [], []
        if "clip" in s:
            ins += ["-ss", str(s["ss"]), "-to", str(s["to"]), "-i", f"rec/{s['clip']}/clip.mp4"]
            sp = s.get("speed", 1.0)
            lead = s.get("lead", 0)
            vf.append(f"[0:v]setpts=(PTS-STARTPTS)/{sp},fps=30,tpad=start_mode=clone:start_duration={lead}:stop_mode=clone:stop_duration=5,"
                      f"trim=duration={s['dur']},setpts=PTS-STARTPTS[v]")
        else:
            ins += ["-loop", "1", "-framerate", "30", "-t", str(s["dur"]), "-i", f"cards/{s['card']}.jpg"]
            vf.append(f"[0:v]scale=1920:1080,format=yuv420p,trim=duration={s['dur']}[v]")
        mix = []
        if s.get("clip_audio"):
            mix.append(f"[0:a]aresample=48000,asetpts=PTS-STARTPTS,adelay={int(s.get('lead', 0) * 1000)}:all=1,"
                       f"atrim=duration={s['dur']}[ca]")
        n_in, prev_end = 1, 0.0
        for sid, at in ([] if a.no_narration else s["say"]):
            p = os.path.join(ROOT, "sent", sid + "_t.wav")
            d = wav_dur(p)
            if at < prev_end + 0.15:
                raise SystemExit(f"{sid} at {at}s overlaps the sentence before it (ends {prev_end:.2f}s)")
            prev_end = at + d
            if at + d > s["dur"] + 0.01:
                raise SystemExit(f"{sid} ({d:.2f}s at {at}) runs past segment {s['name']} ({s['dur']}s)")
            ins += ["-i", f"sent/{sid}_t.wav"]
            mix.append(f"[{n_in}:a]aresample=48000,adelay={int(at * 1000)}:all=1[a{n_in}]")
            subs.append((t + at, t + at + d, texts[sid]))
            n_in += 1
        labels = (["[ca]"] if s.get("clip_audio") else []) + [f"[a{k}]" for k in range(1, n_in)]
        # a silent bed sets the segment length; everything else is mixed on top at full level
        mix.append(f"anullsrc=r=48000:cl=mono,atrim=duration={s['dur']}[bed]")
        mix.append(f"[bed]{''.join(labels)}amix=inputs={len(labels) + 1}:normalize=0:duration=first[a]")
        fc = ";".join(vf + mix)
        sh.append("ffmpeg -y -v error " + " ".join(ins) + f" -filter_complex \"{fc}\" -map [v] -map [a] "
                  f"-c:v libx264 -preset medium -crf 18 -pix_fmt yuv420p -r 30 -c:a pcm_s16le -ar 48000 -ac 1 {out}")
        timeline.append({"script": SCRIPT_SLOTS[s["slot"]][0], "segment": s["name"], "start": round(t, 2), "end": round(t + s["dur"], 2)})
        t += s["dur"]
    name = "TeachReach_NAACL_screencast" + ("_no_narration" if a.no_narration else "")
    sh.append("printf \"file '%s'\\n\" " + " ".join(f"{i:02d}.mp4" for i in range(len(SEGMENTS))) + " > seg/list.txt")
    sh.append(f"ffmpeg -y -v error -f concat -safe 0 -i seg/list.txt -c:v copy "
              f"-af \"afade=t=in:d=0.3,afade=t=out:st={t - 1.0:.2f}:d=1.0,loudnorm=I=-16:TP=-1.5:LRA=11\" "
              f"-c:a aac -b:a 192k -ar 48000 -ac 2 -movflags +faststart {name}.mp4")
    sh.append(f"ffprobe -v error -show_entries format=duration -of csv=p=0 {name}.mp4")
    open(os.path.join(ROOT, "build.sh"), "w", newline="\n").write("\n".join(sh) + "\n")
    if not a.no_narration:
        with open(os.path.join(ROOT, "captions.srt"), "w", encoding="utf-8") as f:
            for k, (b, e, txt) in enumerate(subs, 1):
                f.write(f"{k}\n{srt_time(b)} --> {srt_time(e)}\n{txt}\n\n")
        json.dump({"total_s": round(t, 2), "segments": timeline}, open(os.path.join(ROOT, "timeline.json"), "w"), indent=1)
    print(f"timeline {t:.1f} s ({int(t // 60)}:{t % 60:04.1f})")
    subprocess.run(["wsl.exe", "-d", WSL_DISTRO, "-u", WSL_USER, "--", "bash", f"{WROOT}/build.sh"], check=True)


if __name__ == "__main__":
    main()
