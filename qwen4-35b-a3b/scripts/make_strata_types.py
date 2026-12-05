"""Write a llama-quantize --tensor-type-file that makes a GGUF pass Strata's Qwen4 intake.

Strata refuses an expert block whose ffn_gate_exps and ffn_up_exps use different quant types.
Some community GGUFs (bartowski Q4_K_M and Q6_K on 2026-12-05) mix them in a few layers.
This script lists EVERY tensor with its current type (so llama-quantize leaves it alone) and
raises only the mismatched gate to the type of its up tensor.

    python make_strata_types.py model.gguf types.txt
    llama-quantize --allow-requantize --tensor-type-file types.txt model.gguf fixed.gguf Q4_K_M 6

Listing every tensor matters: a tensor left out falls back to the target type, so leaving out
the f32 tensors turned 30 ssm_beta_alpha tensors into Q4_K in my first try.
"""
import re
import struct
import sys

# ggml type ids -> llama-quantize names (only the ones these files use need to be right)
GGML = {0: "f32", 1: "f16", 2: "q4_0", 3: "q4_1", 6: "q5_0", 7: "q5_1", 8: "q8_0", 10: "q2_K", 11: "q3_K",
        12: "q4_K", 13: "q5_K", 14: "q6_K", 16: "iq2_xxs", 17: "iq2_xs", 18: "iq3_xxs", 19: "iq1_s",
        20: "iq4_nl", 21: "iq3_s", 22: "iq2_s", 23: "iq4_xs", 29: "iq1_m", 30: "bf16"}


def read_header(path):
    """Read tensor names/types and integer metadata from a GGUF v3 header (no dependencies)."""
    f = open(path, "rb")
    rd = lambda fmt: struct.unpack("<" + fmt, f.read(struct.calcsize("<" + fmt)))[0]
    rs = lambda: f.read(rd("Q")).decode("utf-8")
    assert f.read(4) == b"GGUF", "not a GGUF file"
    rd("I")
    n_t, n_kv = rd("Q"), rd("Q")
    scalar = {0: "B", 1: "b", 2: "H", 3: "h", 4: "I", 5: "i", 6: "f", 7: "?", 10: "Q", 11: "q", 12: "d"}

    def val(t):
        if t in scalar:
            return rd(scalar[t])
        if t == 8:
            return rs()
        if t == 9:
            et, n = rd("I"), rd("Q")
            return [val(et) for _ in range(n)]
        raise ValueError(f"unknown GGUF value type {t}")

    meta = {}
    for _ in range(n_kv):
        k = rs()
        meta[k] = val(rd("I"))
    tensors = {}
    for _ in range(n_t):
        name = rs()
        nd = rd("I")
        [rd("Q") for _ in range(nd)]
        t = rd("I")
        rd("Q")
        tensors[name] = GGML.get(t, f"type{t}")
    return meta, tensors


src, out = sys.argv[1], sys.argv[2]
meta, types = read_header(src)
n_trunk = meta.get("qwen4exp.block_count")

changed = []
for name, t in types.items():
    m = re.fullmatch(r"blk\.(\d+)\.ffn_gate_exps\.weight", name)
    if not m:
        continue
    up = types.get(f"blk.{m.group(1)}.ffn_up_exps.weight")
    # the last block of the file is the MTP block; Strata does not load it
    if n_trunk is not None and int(m.group(1)) >= int(n_trunk) - 1:
        continue
    if up and up != t:
        types[name] = up
        changed.append(f"{name}: {t} -> {up}")

with open(out, "w", encoding="utf-8", newline="\n") as f:
    for name, t in types.items():
        f.write(f"^{re.escape(name)}$={t}\n")
print(f"{len(types)} tensors listed, {len(changed)} changed")
print("\n".join(changed))
