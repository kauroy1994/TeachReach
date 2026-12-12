# Measurements (phase 2 step 7, 4 Dec 2026)

How many students one GPU serves, how fast the teacher answers, and how many LLM tokens a turn costs. The numbers feed
`docs\Teacher Twin Cost Model.xlsx`: its new **Measured** sheet holds them with sources and formulas, and Assumptions
B13 / B24 / B25 / B27 link there. Raw results are in `results/`.

## Tools

| Script | Runs in | What it measures |
|---|---|---|
| `gpu_load_test.py` | WSL, `~/teachreach-twin/.venv` (stop the voice service first) | K worker processes on one GPU, each streaming real tutor answers through TTS + A2E like `voice_service.synth`. Throughput, first audio, late chunks against playback, VRAM. |
| `latency_probe.py` | Windows `.venv`, server + voice service running, brain `file_bridge` | Connects like the page and answers each bridge request at once with a recorded answer (an instant LLM). Times retrieval, reply text, and first audio after the reply text. Removes its own records from bridge/done. |
| `runaway_test.py` | WSL, `~/teachreach-twin/.venv` | How often the sampled TTS fails to stop, uncapped, as one text against sentence by sentence. |

```
~/teachreach-twin/.venv/bin/python research/measure/gpu_load_test.py --workers 1 2 3 --utterances 6
.venv\Scripts\python research\measure\latency_probe.py
~/teachreach-twin/.venv/bin/python research/measure/runaway_test.py --reps 2
```

## Results (RTX 5070 12 GB, WSL2)

**GPU throughput (voice + face motion):**

| Streams | Combined real-time factor | Per stream | First audio (median) | Playback gaps |
|---|---|---|---|---|
| 1 | 2.83x | 2.83x | 0.53 s | none |
| 2 | 3.01x | ~1.45x | ~1.2 s | none |
| 3 | collapses | - | - | VRAM full: 3 x 3.45 GiB + ~2.2 GiB used by Windows > 12 GB |

The GPU is compute-saturated at two streams: a second stream adds almost no throughput, it only shares it.

**Sessions per GPU.** The GPU works only while the teacher speaks. A turn takes about 41.6 s: answer audio 24.6 s
(measured), student 15 s (assumed), LLM 1.5 s (assumed) and first audio 0.5 s. That is ~1.4 turns per minute, and the
teacher speaks ~59% of the session.
- **RTX 5070:** 3.0 x 0.7 target load / 0.59 = **~3.6 sessions** (~5 at 100%).
- **L4 estimate:** TTS decoding is memory-bandwidth-bound (300 vs 672 GB/s), so ~1.6 sessions. This is an estimate:
  confirm it with one `gpu_load_test.py` run on a rented L4. The L4's 24 GB fits more model copies, but not more compute.

**Latency:**
- Retrieval takes 0.02 ms.
- First teacher audio arrives a median **0.51 s** after the reply text (max 0.61 s, 3 runs x 6 questions). Add the LLM's
  own time. The bridge round trip (~1.3 s) is mostly the bridge's 1 s polling, which an API brain would not have.

**Tokens per turn (chars / 4):**
- Input: system prompt ~224 + retrieved context ~1,050 + question = **~1,340 tokens** on the first turn, and **~1,880**
  with the full 12-message history.
- Output: **~90 tokens** (mean answer 366 chars).
- The cost model had assumed 4,000 in / 200 out and 3 turns per minute. The measured numbers cut LLM cost about 4.5x.

**TTS runaway:**
- Before the fix, 2 of 42 answers did not stop. One 498-char answer produced 134 s of audio.
- Fix: `voice_service.py` caps generation at 1.7x the expected length + 2 s (`max_tokens()`). Normal answers come out at
  1.03-1.53x of len/17 s.
- No runaways in the reruns. Splitting answers into sentences was tested in `runaway_test.py`: no gain in length control,
  and slower (2.5x vs 2.9x real time; 0 runaways in 24 uncapped runs either way, results/runaway.json),
  so it was not adopted. Runaways are rare (~1 in 20) but long, which is why the cap stays.

## Effect on the cost model

GPU is now the largest running cost, because the voice is the bottleneck (~1.6 sessions per L4, not the placeholder 4):

| | Pilot | Department | University |
|---|---|---|---|
| Before ($/month, excl. engineering) | 857 | 1,431 | 7,852 |
| After | 778 | 2,045 | 11,539 |
| LLM part | 102 -> 23 | 510 -> 113 | 3,060 -> 681 |

Self-hosted is still ~7x cheaper than the cheapest managed avatar API at university scale.

## What would change the numbers most

- **Batched TTS decoding:** one model serving several students in one batch instead of one process per student. This is
  the main lever, because the GPU is compute-bound at batch size 1.
- **A cheaper GPU per session:** a consumer-class card (RTX 4090/5090 on RunPod-style hosts) has 2-3x the L4's bandwidth.
- **Measure the two assumed parts:** student turn time and LLM time, with real students and the chosen API model.
- **Confirm the L4 estimate** with one rented-L4 run.
- **Concurrency:** the voice service holds one GPU lock per utterance, so a second student queues until the first answer
  is fully generated (~8 s for a 25 s answer). Multi-session serving needs batching or chunk interleaving.
