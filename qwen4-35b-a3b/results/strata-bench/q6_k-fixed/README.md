# Community benchmark on AMD Radeon RX 7800 XT

Measured on 2026-12-05 with `tools/strata_bench.py` (suite 1, 3 runs per test, medians with ranges). Speeds are the engine's own timings; first-token times are measured by the client over HTTP. Speed only: no correctness check was run.

## Hardware and software

- GPU and VRAM: AMD Radeon RX 7800 XT, 16 GiB VRAM
- CPU: AMD Ryzen 5 9600X 6-Core Processor (6 cores, 12 threads); installed RAM: 61.6 GiB; storage: SHGP31-1000GM SSD/NVMe
- OS: Windows 11 (10.0.26300); GPU driver: 32.0.32029.2010; CUDA (driver supports up to): not read
- Strata: project 0.1.75.0, commit not a git checkout; engine 0.1.74
- Background workloads: not recorded (GPU power limit/draw read above)

## Model and configuration

- Model and quantization: qwen4-35b-a3b-ud-q6_k_xl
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
| short chat | 57 (54-62) | 0 | 100 (100-100) | 9 | not measured | 49.3 (40.8-52.6) | 0.45 (0.42-0.59) |
| 4K prompt, fresh | 4020 (4020-4020) | 0 (0-0) | 24 cap | 3 | 1949.4 (1924.9-1952.7) | not measured | 2.12 (2.10-2.12) |
| 16K prompt, fresh | 16058 (16058-16058) | 0 (0-0) | 24 cap | 3 | 1970.3 (1968.6-1971.3) | not measured | 8.19 (8.17-8.20) |
| agent session, follow-up turns | 15592 (15564-15600) at the last turn | see below | up to 64 | 3 | see below | 49.5 (39.7-59.9) | 1.91 (1.72-3.53) |

Ranges are the lowest and highest of the runs; `Runs` counts requests that returned a token.

### Agent session (conversation cache)

Cache hit over the follow-up turns: 71.3 % (71.2-71.3); earlier-turn tokens read again per session: 5 (5-5) (earlier turns that the cache did not hold; the 14819 (14819-14819) new tokens of the files are read once); first turn (nothing cached) first token: 1.69 s (1.69-1.70). Corpus: `repo_docs` (af07add01e94) [README.md, docs/HOW_IT_WORKS.md, docs/DETAILS.md, docs/INSTALL.md, docs/MODELS.md].

| Turn (run 1) | Prompt tokens | Reused | Read | Prompt tok/s | First token (s) | Decode tok/s |
| ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 0 | 546 | 0 | 546 | 328.1 | 1.701 | 56.4 |
| 1 | 5692 | 563 | 5129 | 1462.2 | 3.534 | 39.7 |
| 2 | 7205 | 5735 | 1470 | 852.1 | 1.763 | 45.0 |
| 3 | 10486 | 7255 | 3231 | 1542.9 | 2.154 | 49.5 |
| 4 | 12604 | 10536 | 2068 | 1059.4 | 2.026 | 58.5 |
| 5 | 15564 | 12638 | 2926 | 1545.7 | 1.918 | 43.6 |

### Skipped and failed

- skipped 32K: the context is 32768 tokens

Per-request data: `results.json`. Engine log lines from the start: `engine-log-excerpt.txt` (when this run started the server).

## Correctness and limitations

Not measured: this is a speed suite. The conversation uses the model's own replies, so token counts differ a little between runs. Machine details come from the server, `nvidia-smi`/`rocm-smi` and the OS; background load is not recorded. Total time of the suite: 120 s.
