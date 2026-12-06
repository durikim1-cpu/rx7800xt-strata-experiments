#!/bin/sh
# q5x = the Strata-fixed bartowski Q6_K GGUF with only the 120 routed-expert tensors
# (40 layers x ffn_gate_exps / ffn_up_exps / ffn_down_exps) requantized to q5_K.
# Every other tensor keeps the type it had in the Q6 file (see ../configs/q5x-tensor-types.txt).
# Input: the fixed Q6_K file from ../../README.md ("Strata: making the community GGUF load").
# llama.cpp b13004 llama-quantize.
llama-quantize --allow-requantize \
  --tensor-type-file ../configs/q5x-tensor-types.txt \
  Qwen4-35B-A3B-Q6_K-strata.gguf \
  Qwen4-35B-A3B-Q6x-q5exp-strata.gguf \
  Q6_K 6
