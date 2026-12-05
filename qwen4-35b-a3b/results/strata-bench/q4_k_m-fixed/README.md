# Community benchmark on AMD Radeon RX 7800 XT

Measured on 2026-12-05 with `tools/strata_bench.py` (suite 1, 3 runs per test, medians with ranges). Speeds are the engine's own timings; first-token times are measured by the client over HTTP. Speed only: no correctness check was run.

## Hardware and software

- GPU and VRAM: AMD Radeon RX 7800 XT, 16 GiB VRAM
- CPU: AMD Ryzen 5 9600X 6-Core Processor (6 cores, 12 threads); installed RAM: 61.6 GiB; storage: SHGP31-1000GM SSD/NVMe
- OS: Windows 11 (10.0.26300); GPU driver: 32.0.32029.2010; CUDA (driver supports up to): not read
- Strata: project 0.1.75.0, commit not a git checkout; engine 0.1.74
- Background workloads: not recorded (GPU power limit/draw read above)

## Model and configuration

- Model and quantization: qwen4-35b-a3b-ud-q4_k_xl
- Context: 32768 tokens; parallel slots: 1
- Settings: the install's own configuration, unchanged; thinking off for the suite; temperature 0

## Method

Run by `python tools/strata_bench.py --long` against the HTTP API of a Strata server (already running); model loading is not timed. One warm-up chat and a 1K prompt are discarded first. Every prompt starts with a unique tag, so the conversation cache cannot help the fresh-prompt tests.

- short chat: the three questions of `tools/ab_engine.py`, up to 100 new tokens, 3 runs
- 4K / 16K prompts: generated word lists sized by a calibration request, 24 new tokens, 3 fresh prompts each
- agent session: system prompt and four tools, then 5 turns that each add about 1500 words of a project file and continue from the model's own earlier answers (the way agent clients resend a conversation), 64 new tokens per turn, 3 sessions; the cache numbers come from the answer's usage (`cached_tokens`) and timings (`prompt_n`)
- concurrency (when run): N requests sent at the same moment, total tokens over the wall time of the burst, latency over all requests

## Results

| Configuration | Actual prompt tokens | Reused tokens | Generated tokens | Runs | Prompt tok/s median and range | Decode tok/s median and range | TTFT seconds median and range |
| --- | ---: | ---: | ---: | ---: | --- | --- | --- |
| short chat | 57 (54-62) | 0 | 100 (100-100) | 9 | not measured | 62.5 (60.9-64.5) | 0.40 (0.34-0.51) |
| 4K prompt, fresh | 4020 (4020-4020) | 0 (0-0) | 24 cap | 3 | 1770.5 (1738.2-1800.7) | not measured | 2.29 (2.26-2.36) |
| 16K prompt, fresh | 16058 (16058-16058) | 0 (0-0) | 24 cap | 3 | 1869.2 (1854.6-1902.4) | not measured | 8.64 (8.48-8.69) |
| agent session, follow-up turns | 15590 (15572-15612) at the last turn | see below | up to 64 | 3 | see below | 62.3 (54.6-66.1) | 2.32 (1.77-4.21) |

Ranges are the lowest and highest of the runs; `Runs` counts requests that returned a token.

### Agent session (conversation cache)

Cache hit over the follow-up turns: 71.3 % (71.3-71.3); earlier-turn tokens read again per session: 5 (5-5) (earlier turns that the cache did not hold; the 14819 (14819-14819) new tokens of the files are read once); first turn (nothing cached) first token: 3.46 s (3.40-3.51). Corpus: `repo_docs` (af07add01e94) [README.md, docs/HOW_IT_WORKS.md, docs/DETAILS.md, docs/INSTALL.md, docs/MODELS.md].

| Turn (run 1) | Prompt tokens | Reused | Read | Prompt tok/s | First token (s) | Decode tok/s |
| ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 0 | 546 | 0 | 546 | 162.7 | 3.398 | 60.8 |
| 1 | 5686 | 557 | 5129 | 1240.3 | 4.174 | 59.0 |
| 2 | 7209 | 5739 | 1470 | 844.2 | 1.775 | 54.6 |
| 3 | 10499 | 7268 | 3231 | 1373.7 | 2.384 | 66.1 |
| 4 | 12612 | 10544 | 2068 | 1070.6 | 1.97 | 59.7 |
| 5 | 15572 | 12646 | 2926 | 1280.0 | 2.349 | 64.1 |

### Skipped and failed

- skipped 32K: the context is 32768 tokens

Per-request data: `results.json`. Engine log lines from the start: `engine-log-excerpt.txt` (when this run started the server).

## Correctness and limitations

Not measured: this is a speed suite. The conversation uses the model's own replies, so token counts differ a little between runs. Machine details come from the server, `nvidia-smi`/`rocm-smi` and the OS; background load is not recorded. Total time of the suite: 128 s.
