# Qwen4-35B-A3B decode speed on an RX 7800 XT (Windows): 46 → 95 tok/s, 2026-12-05~06

Personal experiment notes, same PC as the rest of this repository: RX 7800 XT 16 GB (gfx1101), Ryzen 5 9600X,
64 GB DDR5, NVMe, Windows 11. Strata 0.2.28 (engine 0.1.74, auto-updated to 0.1.75.1 during the run; with
`pcie_frac` pinned the two engines were within 1–3%). Not an official Strata or Qwen result.

Follow-up to [../README.md](../README.md) (llama.cpp vs Strata). This part tries to make Strata's decode faster on
the same PC without losing answer quality.

## Result

Decode tok/s, workload A (4 fixed prompts, max 400 tokens, thinking off, temperature 0). Each step was measured on
a different day or round, so the per-step effect is compared again inside one round further down.

| Step | Decode tok/s |
| --- | ---: |
| Start: Q6_K (bartowski, fixed for Strata) | 46.25 |
| 1. Windows: lock pages in memory + fixed page file + reboot | 65.06 |
| 2. q5x file (experts only → q5_K) | 68.96 |
| 3. MTP drafter on (Qwen official weights, k=3, `--spec-min-p 0.5`) | 91.51 |
| 4. `--spec-min-p 0.3` | **95.46** |

Workload B (2 code/math prompts, max 800 tokens, thinking on): 104.46 tok/s with the final setting.

**My rule for choosing:** the same setting moved 1–5% between runs, so any difference within 3% was treated as
noise and I kept the more precise option (or the default).

## Method

- Every measurement starts a fresh server. Variants alternate order (A,B / B,A), 3 rounds, one warm-up, median.
  Script: [scripts/ab_decode.py](scripts/ab_decode.py) (set `STRATA_TERMINAL`, `STRATA_PYTHON`, `AB_OUT`).
- Metric = total generated tokens / total decode seconds (time to first token and prompt reading excluded).
- Other CPU-heavy programs were stopped (a speech-to-text server using 6 CPU threads cut decode by about 41%).

## 1. Windows memory settings (+39%)

[scripts/windows-memory-settings.ps1](scripts/windows-memory-settings.ps1)

- Granting "Lock pages in memory" let the engine use 2 MB large pages: the log changed from
  `large pages refused(1314)` to `large pages(2MB)`.
- 46.25 (median of 4) → 65.06 tok/s (mean of 2), before and after the reboot on 2026-12-05.
- I did not separate how much came from large pages and how much from the extra free commit memory.
- The dense 27B model that fits in VRAM showed no clear change.
- Page file: 16 GB was fine without MTP. With MTP the server crashed (0xE06D7363) until the page file was 32 GB
  (commit limit 77.6 GB → 93.6 GB on this 64 GB PC).

## 2. q5x: experts only to q5_K (+11% in the same round)

[scripts/make_q5x.sh](scripts/make_q5x.sh), tensor types: [configs/q5x-tensor-types.txt](configs/q5x-tensor-types.txt)

q5x = the Strata-fixed Q6_K file with only the 120 routed-expert tensors (40 layers × gate/up/down) requantized to
q5_K. Everything else keeps the Q6 file's types (q8_0 shared experts and attention, f32 norms, etc.).

| | Q6_K (fixed) | q5x |
| --- | ---: | ---: |
| File | 53.99 GB | 47.5 GB |
| Routed experts | 27,308 MiB | 21,120 MiB |
| Expert slots in VRAM | 3,745 | 4,843 |
| Expert cache hit | 88% | 91% |
| Decode tok/s, same round | 62.09 | 68.96 |

## 3. MTP drafter

Earlier (2026-12-05) I left MTP off because of the report in Strata issue #7852 (drafts not accepted on AMD/Windows).
This time drafts were accepted about 77–82% of the time (k=3, `--spec-min-p 0.5`). I did not find out what changed.
With my Q6 file's own MTP layer, turning MTP off → on in one round: UD-Q5_K_XL 65.66 → 87.67, UD-Q6_K_XL
66.87 → 85.81 tok/s.

Four drafters, q5x, k=3, `--spec-min-p 0.5`, 3 alternating rounds:

| Drafter | VRAM | A tok/s | B tok/s |
| --- | ---: | ---: | ---: |
| MTP layer inside my Q6 file (blk.40, q4_0 → q8_0; includes the 580 MiB output head) | 1,959 MiB | 89.95 | 99.72 |
| Unsloth MTP sidecar Q8_0 | 929 MiB | 91.32 | 103.99 |
| Same sidecar, experts iq4_nl | 545 MiB | 93.04 | 105.68 |
| **Qwen official BF16 MTP weights → q8_0** ([script](scripts/make_official_mtp_drafter.sh)) | 930 MiB | 91.72 | 104.58 |

The iq4_nl sidecar was only 1.4% faster, so I kept the official q8_0 drafter (more precise).

Draft length (k): 2 → 90.57 / 99.05 (accept 90%), 3 → 91.51 / 105.01 (81%), 4 → 92.01 / 103.72 (73%). Kept the
default 3.

## 4. `--spec-min-p`

The minimum draft-token probability for the drafter to keep proposing. Patch:
[patches/qwen4_family-spec-min-p-0.3.diff](patches/qwen4_family-spec-min-p-0.3.diff) (Strata 0.2.28 passes 0.5).

| `--spec-min-p` | A tok/s | B tok/s | Accepted |
| --- | ---: | ---: | ---: |
| 0.3 | 95.55 | 103.71 | 71% |
| 0.5 (default) | 91.28 | 104.73 | 80% |
| 0.7 | 88.27 | 101.46 | 83% |

0.1 (92.40) and 0.2 (91.68) were slower in a follow-up round. 0.3 was the only change above 3%. The main model still
verifies every token, but with MTP the text can differ slightly even at temperature 0 (verification order changes the
arithmetic).

## Within noise (not adopted)

- KV cache q4_0: +1.6%, but 16K prompt reading was about 30% slower → kept int8.
- `pcie_frac` pinned at 0.25: +1.4% → kept auto.
- Suffix drafting off: −0.4%.
- Also no effect: pool workers, prefill size, adapt swaps, smaller VRAM reserve, PLE in RAM.

## Four files, same MTP setting

Official drafter, k=3, `--spec-min-p 0.3`, 3 alternating rounds ([results/mtp-final-rows.jsonl](results/mtp-final-rows.jsonl)).

| File | Size | Routed experts | A tok/s | B tok/s | VRAM slots |
| --- | ---: | --- | ---: | ---: | ---: |
| q5x | 47.5 GB | all q5_K | **95.46** | **104.46** | 4,384 |
| Unsloth UD-Q5_K_XL | 43.2 GB | down q6_K, gate/up mostly q5_K | 90.94 | 100.83 | 3,960 |
| Unsloth UD-Q6_K_XL | 52.2 GB | all q6_K | 87.49 | 97.54 | 3,618 |
| bartowski Q6_K (fixed) | 53.99 GB | q6_K + q8_0 | 86.17 | 97.07 | 3,390 |

Smaller routed experts → more slots in VRAM → faster, regardless of total file size.

## Answer quality (24 of my own prompts, 1 run each)

Thinking off, temperature 0, max 900 tokens (no truncation).

- Calculation (4) and logic (2): every setting gave the same answers, except q5x+MTP (final) on
  "412 chips, 87% yield, 25 wafers, drop the decimals": it floored per wafer (358 × 25 = 8,950) while the others
  multiplied first (8,961). The prompt allows both readings, so I did not call it wrong.
- Chinese/Japanese characters mixed into Korean answers (count): Q6 6, Q6+MTP 7, UD-Q6 7, q5x 12, q5x+MTP 12,
  UD-Q6+MTP 15. One run each, so not a quality ranking.

## Long prompts

300 tokens generated after long prompts, thinking off, 1 run each, final MTP setting.

| Prompt tokens | 38 | 15,099 | 32,151 |
| --- | ---: | ---: | ---: |
| q5x + MTP | 86.3 | 79.5 | 80.2 |
| Q6 + MTP | 81.9 | 76.9 | 76.7 |

The large drop near 30K that I saw with MTP off on 2026-12-05 (q5x 47.1, Q6 36.3) did not appear; conditions differ,
so the cause is not confirmed.

## Final config

[configs/strata-qwen4-q5x-mtp.json](configs/strata-qwen4-q5x-mtp.json) (local paths replaced with `<...>`). Key parts:

```json
"mtp": true,
"drafting": "on",
"qwen4_mtp": "<MTP_DRAFTER_DIR>",
"qwen4_mtp_mode": "on",
"qwen4_mtp_spec": 3,
"hip_ordinal": 1
```

- `hip_ordinal: 1` because the integrated GPU is device 0 on this PC.
- The pack and config names still say `ud-q6_k_xl` only because I reused that config slot; the GGUF is the q5x file
  in `own_gguf_files`.
- More precise alternative: the fixed Q6_K file + the same MTP setting, 86.17 / 97.07 tok/s.

## Credits

- [Strata](https://github.com/Niko1221/Strata) (engine, MTP tools)
- [Qwen/Qwen4-35B-A3B](https://huggingface.co/Qwen/Qwen4-35B-A3B) (model and official MTP weights)
- [unsloth/Qwen4-35B-A3B-GGUF](https://huggingface.co/unsloth/Qwen4-35B-A3B-GGUF) (UD-Q5_K_XL, UD-Q6_K_XL, MTP sidecar)
- [bartowski/Qwen4-35B-A3B-GGUF](https://huggingface.co/bartowski/Qwen4-35B-A3B-GGUF) (Q6_K)
