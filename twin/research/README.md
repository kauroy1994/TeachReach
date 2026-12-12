# Research material

Not needed to run the twin. Kept for reference and reproducibility of the numbers in the paper and docs.

| Folder | Contents |
|---|---|
| `measure/` | Latency, GPU-load and TTS-runaway measurements (scripts + `results/`, RTX 5070, December 2026). See `measure/README.md`. The scripts expect a voice prompt at `voices/default` and earlier answer texts; adjust paths before re-running. |
| `cost_model.xlsx` | Cost model for hosting twins at pilot / department / university scale, with a "Measured" sheet |
| `video/` | Scripts and scene definitions that recorded the NAACL demo screencast (`video/tools/`, `video/naacl/`). The narration used Prof. Roy's cloned voice, which is not in the repository; with your own voice prompt use `narrate.py --voice default`. The scripts use Microsoft Edge and WSL (`WSL_DISTRO`). |
| `tts/` | Earlier voice-cloning tests (official qwen-tts runtime vs faster-qwen3-tts, reference clip comparison) |
| `finetune/` | A video fine-tune of the one-photo head. It overfit to the video camera and smeared in the web renderer, so it is not used. |
| `prep/cut_voice.py` | How the original voice clips were cut from the first teacher's recording (timestamps specific to that video) |
