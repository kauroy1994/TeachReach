# Voice prompts

No voice recordings ship with this repository. The 3D heads of Prof. Kaushik Roy and Yuqi Zhou are included with
their permission, but their voices are not: a voice clip would let anyone clone a real person's voice.

The voice service clones the voice from one short recording. Use **your own voice**, or the voice of someone who has
agreed to it in writing.

## Add the default voice
1. Record **20-30 seconds** of natural speech in a quiet room: normal sentences at your usual pace, no music, one
   speaker. A phone or headset microphone is fine; a laptop webcam microphone sounds muffled and the clone copies it.
2. Save it here as **`default.wav`** (mono or stereo WAV, 16 kHz or more).
   To convert another format: `ffmpeg -i recording.m4a -ac 1 -ar 24000 default.wav`
3. Save the **exact words** spoken in it as **`default.txt`** (one line, plain text, UTF-8).
4. Restart the voice service (`run.bat` / `run.sh`). It prints `voice service ready ... voices: default=...`.

Cut a clip from a longer video with ffmpeg, e.g. 12.5 s to 40.5 s:
`ffmpeg -i talk.mp4 -ss 12.5 -to 40.5 -vn -ac 1 -ar 24000 default.wav`
`tools/prep/transcribe.py` writes a transcript you can correct (it needs `faster-whisper`; see the script).

## More voices
Add `<name>.wav` + `<name>.txt`, list them in `config.yaml` under `voice: voices:` (for example `roy: voices/roy`)
and pick them per course with `voice: roy` under `embed: teachreach: courses:`.

`*.wav` and `*.txt` files in this folder are ignored by git, so a recording is never committed by accident.
