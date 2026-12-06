# Qwen4-35B-A3B on an RX 7800 XT (Windows): llama.cpp vs Strata, 2026-12-05

Personal experiment notes, same PC as the rest of this repository: RX 7800 XT 16 GB (gfx1101), Ryzen 5 9600X,
64 GB DDR5, NVMe, Windows 11, AMD driver 32.0.32029.2010. Not an official Strata or Qwen result, and no accuracy
claim beyond the six prompts shown here.

**Follow-up (2026-12-06):** decode tuning to 95 tok/s (Windows memory settings, expert-only q5_K file, MTP drafter): [decode-speed-2026-12-06](decode-speed-2026-12-06/README.md).

**Short version:** the same quantized file ran about **twice as fast in Strata as in llama.cpp** on this PC, but the
community GGUF first had to be fixed in 10–11 tensors before Strata would load it.

| Same file, measured on this PC | llama.cpp b13004 (Vulkan) | Strata 0.2.28 (HIP) |
| --- | ---: | ---: |
| Q4_K_M, decode tok/s, my six prompts (greedy, thinking on) | 31.4–33.7 | 67.0–75.6 |
| Q6_K, decode tok/s, my six prompts | 20.1–26.0 | 46.0–56.9 |
| Q4_K_M, prompt tok/s | 553 (llama-bench pp512) | 1,770 (4K) / 1,869 (16K) |
| Q6_K, prompt tok/s | 288 (llama-bench pp512) | 1,949 (4K) / 1,970 (16K) |

For reference, the dense Qwen3.8-27B (IQ4_XS, llama.cpp ROCm with MTP drafting) that normally runs on this PC gave
43.7–54.5 tok/s on the same six prompts.

## The model and the files

- [Qwen/Qwen4-35B-A3B](https://huggingface.co/Qwen/Qwen4-35B-A3B): the model card lists 35B parameters with 3B active,
  **plus a 20B n-gram embedding and a 2B MTP layer**. That is why llama-bench prints `56.38 B`: it counts the
  n-gram table (`per_layer_token_embd`, 128 × 160,003,584) as well.
- GGUF: [bartowski/Qwen4-35B-A3B-GGUF](https://huggingface.co/bartowski/Qwen4-35B-A3B-GGUF) Q4_K_M (34.74 GiB) and
  Q6_K (49.67 GiB). After the fix below they are 38.07 GB and 53.99 GB.
- For comparison I also ran the Compact model that Strata's own setup offers for Qwen4.

## llama.cpp: how many experts to keep on the CPU

`llama-bench -ngl 99 -fa 1 -dev Vulkan1 -ncmoe N` (Vulkan0 is the integrated GPU). 16 GB is not enough for all
experts, so `-ncmoe` moves the experts of the first N layers to system RAM.

| -ncmoe | Q4_K_M pp512 | Q4_K_M tg128 | Q6_K pp512 | Q6_K tg128 |
| ---: | ---: | ---: | ---: | ---: |
| 11 | 237.0 | 33.5 (VRAM overflow) | | |
| 14 | **552.7** | **42.3** | | |
| 17 | 467.0 | 38.3 | | |
| 18 | | | 167.5 | 20.9 |
| 20 | 439.3 | 35.7 | | |
| 21 | | | **288.3** | **26.3** |
| 24 | 343.5 | 26.3 | 298.3 | 24.7 |
| 30 | 305.5 | 23.6 | 262.9 | 20.9 |
| 40 | 248.2 | 19.2 | | |

With a real server and a 16K context the best settings gave 31–34 tok/s (Q4) and 20–26 tok/s (Q6) on my prompts.

## Strata: making the community GGUF load

Strata's `qwen4_intake.py` rejected both bartowski files (case C): Strata needs `ffn_gate_exps` and `ffn_up_exps`
of one layer to use the same quant type, and these files mix them.

| File | Mismatched layers | Fix |
| --- | --- | --- |
| Q4_K_M | blk 0–9 (gate q4_K, up q6_K), blk 39 (gate q6_K, up q8_0) | 11 gate tensors raised to their up type |
| Q6_K | blk 0–9 (gate q6_K, up q8_0) | 10 gate tensors raised to q8_0 |

Only those tensors were requantized; everything else is byte-for-byte the original type.

```sh
python scripts/make_strata_types.py Qwen4-35B-A3B-Q4_K_M.gguf types.txt
llama-quantize --allow-requantize --tensor-type-file types.txt \
    Qwen4-35B-A3B-Q4_K_M.gguf Qwen4-35B-A3B-Q4_K_M-strata.gguf Q4_K_M 6
```

Two traps: the type file must list **every** tensor (left-out tensors fall back to the target type; leaving out the
f32 tensors turned 30 `ssm_beta_alpha` tensors into Q4_K in my first try), and `--allow-requantize` is needed. After
the fix the intake said case B and `setup.py --gguf-file shard1=... shard2=...` (the same single file for both)
prepared the trunk and pack.

On this PC the engine also picked the integrated GPU (HIP device 0) until I added `"hip_ordinal": 1` to the config.
MTP drafting stays off: on HIP gfx1101 the drafts are never accepted
([Strata #7852](https://github.com/Niko1221/Strata/issues/7852)). Configs: [`configs/`](configs/).

## Strata results (tools/strata_bench.py --runs 3 --long, medians and ranges)

| Configuration | Short chat decode | 4K prompt | 16K prompt | First token (short) | Agent session decode |
| --- | ---: | ---: | ---: | ---: | ---: |
| Q4_K_M, fixed | 62.5 (60.9–64.5) | 1,770.5 | 1,869.2 | 0.40 s | 62.3 (54.6–66.1) |
| Q6_K, fixed | 49.3 (40.8–52.6) | 1,949.4 | 1,970.3 | 0.45 s | 49.5 (39.7–59.9) |
| Strata Compact | 45.4 (36.7–60.1) | 818.5 | 784.0 | 0.21 s | 64.1 (46.0–65.8) |

Full reports: [`results/strata-bench/`](results/strata-bench/). Thinking off for the suite, temperature 0, 32K context,
int8 KV, cache hit 71.3% in the agent session for all three.

## My six prompts (quality, not a benchmark)

[`results/answers/`](results/answers/) has the prompts and every answer (Korean). Greedy decoding, thinking on, up to
6,000 tokens. What I saw, without running the generated code:

- The math prompt had no whole-number answer (my mistake when writing it). Every Qwen4 run found the fractional answer
  and pointed out the likely typo; the 27B gave the fraction too.
- Logic puzzle: all runs answered B.
- Instruction prompt: llama.cpp Q4, Strata Q4 and Strata Q6 all wrote "keep indoor humidity at 50 degrees" (wrong unit).
- Mixed-in Chinese and English (counted 2026-12-05):

  | Run | Chinese fragments (all 6 answers) | English words (math, logic, writing, instruction answers) |
  | --- | ---: | ---: |
  | llama.cpp Q4 | 1 | 1 |
  | llama.cpp Q6 | 1 | 0 |
  | Strata Q4 | 1 | 1 |
  | Strata Q6 | 5 (2 writing, 3 code) | 5 |
  | Strata Compact | 29 | 32 |

  A Chinese fragment is one run of Han characters. English words exclude code blocks, the unit `nm` and `overlay`
  (the prompt itself uses that word); the code and knowledge answers are left out of the English count because
  English terms are expected there.
- Code prompt: the 27B used all 6,000 tokens thinking and gave no answer; all Qwen4 runs answered.

## Credits

- [Strata](https://github.com/Niko1221/Strata) by Niko1221 and contributors (MIT), including the Qwen4 intake, split and
  setup tools used here.
- [llama.cpp](https://github.com/ggml-org/llama.cpp) b13004 for llama-bench and llama-quantize.
- GGUF quantization by bartowski; model by the Qwen team (Apache-2.0).
- Another RX 7800 XT Windows report for Qwen4 (IQ3_XXS): [Strata #7863](https://github.com/Niko1221/Strata/issues/7863).
