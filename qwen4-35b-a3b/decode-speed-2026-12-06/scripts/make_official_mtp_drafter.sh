#!/bin/sh
# Builds the MTP drafter from Qwen's own BF16 MTP weights with Strata 0.2.28's tools (run in Strata/terminal).
# The experts are stored as q8_0; the result is about 930 MiB.
REPO="https://huggingface.co/Qwen/Qwen4-35B-A3B/resolve/849378c8db0d4537b7c6731738147378729d8920/"
W=mtp-official-work
RT=mtp-rt-official
python tools/mtp_fetch.py fetch  --out "$W" --repo "$REPO"
python tools/mtp_fetch.py verify --out "$W" --repo "$REPO"
python tools/mtp_pack.py --src "$W" --experts q8_0 --out "$W/mtp-q8_0.gguf"
python tools/mtp_rt.py   --gguf "$W/mtp-q8_0.gguf" --out "$RT"
# Then point the Strata config at it: "qwen4_mtp": "<path to $RT>", "qwen4_mtp_mode": "on", "qwen4_mtp_spec": 3
