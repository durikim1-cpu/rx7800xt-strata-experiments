"""A/B decode measurement for the Q6 Strata setup, made to beat the run-to-run noise.

Each round starts a fresh server for every variant (order alternates A,B / B,A), sends one warm-up and then the
same fixed prompts (thinking off, temperature 0, fixed output length), and records the engine's own decode timing.
Metric per run = total generated tokens / total decode seconds over the fixed prompts.

usage: python ab_decode.py OUTNAME --rounds 3 --variant base: --variant kvq4:--set=--kv=q4_0 ...
  variant spec: NAME:[--set=FLAG=VAL][,--add=FLAG[=VAL]][,--drop=FLAG][,--env=K=V][,--cfg=PATH]
"""
import argparse, json, os, re, statistics, subprocess, sys, time, urllib.request
from pathlib import Path

T = Path(os.environ.get("STRATA_TERMINAL", "Strata-0.2.28/terminal"))
PY = os.environ.get("STRATA_PYTHON", sys.executable)
BASE = T / "strata-qwen4-35b-a3b-ud-q6_k_xl.json"
OUT = Path(os.environ.get("AB_OUT", "ab"))
PROMPTS = [
    "반도체 노광 공정에서 오버레이 오차를 줄이는 방법을 신입 엔지니어에게 설명하듯 자세히 써 줘.",
    "Write a Python function that parses a CSV file of sensor readings, removes outliers with the IQR rule, and prints summary statistics. Explain each step.",
    "Tell a calm bedtime story about a lighthouse keeper and a curious seagull, in English, about 400 words.",
    "TCP 혼잡 제어 알고리즘(Reno, CUBIC, BBR)의 차이를 예시와 함께 비교해 줘.",
]
MAX_TOKENS = 400
# 묶음 B (--workload B 또는 AB): 코드·계산, 생각 켬, 800토큰 — 초안 적중이 글 종류에 따라 달라서 따로 잰다
PROMPTS_B = [
    "Write a Python class LRUCache with get/put in O(1) using a dict and a doubly linked list, then write 5 pytest tests for it.",
    "웨이퍼 한 장에 칩이 412개, 수율 87%, 롯트당 25장, 하루 18롯트를 생산한다. 하루 양품 칩 수와, 수율이 2%p 오르면 늘어나는 양품 수를 단계별로 계산해 줘.",
]
MAX_TOKENS_B = 800
WORKLOAD = "A"


def parse_variant(s):
    name, _, rest = s.partition(":")
    v = {"name": name, "set": [], "add": [], "drop": [], "env": [], "cfg": None}
    for part in [p for p in rest.split(",") if p]:
        k, _, val = part.partition("=")
        key = k.lstrip("-")
        if key == "cfg":
            v["cfg"] = val
        else:
            v[key].append(val)
    return v


def make_cfg(v):
    cfg = json.loads(Path(v["cfg"] or BASE).read_text(encoding="utf-8"))
    args = list(cfg["args"])
    find = lambda f: args.index(f) if f in args else -1
    hasv = lambda i: i + 1 < len(args) and not args[i + 1].startswith("--")
    for d in v["drop"]:
        i = find(d)
        if i >= 0:
            del args[i:i + (2 if hasv(i) else 1)]
    for s in v["set"]:
        f, val = s.split("=", 1)
        i = find(f)
        if i >= 0 and hasv(i):
            args[i + 1] = val
        elif i >= 0:
            args.insert(i + 1, val)
        else:
            args += [f, val]
    for s in v["add"]:
        args += s.split("=", 1) if "=" in s else [s]
    cfg["args"] = cfg["args_written"] = args
    env = dict(e.split("=", 1) for e in v["env"])
    if env:
        cfg["env"] = {**(cfg.get("env") or {}), **env}
    return cfg, env


def stop():
    subprocess.run(["powershell", "-NoProfile", "-Command",
                    "Get-CimInstance Win32_Process | Where-Object { $_.CommandLine -match 'serve.server\\.py' -or $_.Name -match '^strata(-q4-lite)?\\.exe$' } | "
                    "ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }"], capture_output=True)
    time.sleep(5)


def free_ram_gb():
    r = subprocess.run(["powershell", "-NoProfile", "-Command",
                        "[math]::Round((Get-CimInstance Win32_OperatingSystem).FreePhysicalMemory/1MB,1)"], capture_output=True, text=True)
    try:
        return float(r.stdout.strip())
    except ValueError:
        return -1.0


def ask(prompt, max_tokens, think=False):
    body = {"model": "x", "messages": [{"role": "user", "content": prompt}], "max_tokens": max_tokens,
            "temperature": 0, "stream": False, "chat_template_kwargs": {"enable_thinking": think}}
    req = urllib.request.Request("http://127.0.0.1:8080/v1/chat/completions", json.dumps(body).encode(),
                                 {"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=900) as r:
        j = json.loads(r.read())
    t = j.get("timings") or {}
    u = j.get("usage") or {}
    return {"n": t.get("predicted_n") or u.get("completion_tokens"), "ms": t.get("predicted_ms"),
            "tps": t.get("predicted_per_second"), "text": j["choices"][0]["message"].get("content", "")}


def run_once(v, outdir, tag):
    cfg, env = make_cfg(v)
    d = outdir / tag
    d.mkdir(parents=True, exist_ok=True)
    cfg["log"] = str(d / "engine.log")
    cp = T / f"strata-ab-{v['name']}.json"
    cp.write_text(json.dumps(cfg, indent=1), encoding="utf-8")
    stop()
    srv = open(d / "server.log", "w", encoding="utf-8")
    proc = subprocess.Popen([PY, "serve/server.py", "--engine", "strata", "--config", str(cp), "--port", "8080"],
                            cwd=str(T), stdout=srv, stderr=subprocess.STDOUT, env=dict(os.environ, **env))
    row = {"variant": v["name"], "tag": tag, "at": time.strftime("%H:%M:%S")}
    try:
        ready = False
        for _ in range(200):
            time.sleep(4)
            if proc.poll() is not None:
                break
            try:
                with urllib.request.urlopen("http://127.0.0.1:8080/health", timeout=2) as r:
                    if json.loads(r.read()).get("loaded"):
                        ready = True
                        break
            except Exception:
                pass
        row["free_ram_gb"] = free_ram_gb()
        if not ready:
            row["error"] = "not ready"
            return row
        ask("안녕하세요. 한 문장으로 자기소개 해 주세요.", 32)  # warm-up, discarded
        res = []
        if "A" in WORKLOAD:
            res = [ask(p, MAX_TOKENS) for p in PROMPTS]
            tok = sum(r["n"] for r in res)
            sec = sum(r["ms"] for r in res) / 1000
            row.update(decode_tps=round(tok / sec, 2), per_prompt=[round(r["tps"], 1) for r in res], tokens=tok)
        if "B" in WORKLOAD:
            rb = [ask(p, MAX_TOKENS_B, think=True) for p in PROMPTS_B]
            tb = sum(r["n"] for r in rb); sb = sum(r["ms"] for r in rb) / 1000
            row.update(decode_tps_b=round(tb / sb, 2), per_prompt_b=[round(r["tps"], 1) for r in rb], tokens_b=tb)
            if "A" not in WORKLOAD:
                row["decode_tps"] = row["decode_tps_b"]
            res += rb
        (d / "answers.json").write_text(json.dumps([r["text"] for r in res], ensure_ascii=False, indent=1), encoding="utf-8")
    finally:
        stop()
        lg = (d / "engine.log").read_text(encoding="utf-8", errors="replace") if (d / "engine.log").exists() else ""
        hits = re.findall(r"decode expert cache hit rate: ([\d.]+)% \((\d+) hits / (\d+) lookups\)", lg)
        if hits:
            h = sum(int(x[1]) for x in hits[1:]); n = sum(int(x[2]) for x in hits[1:])
            row["hit_rate"] = round(100 * h / n, 1) if n else None
        acc = re.findall(r"\d+ generated in .*?drafts accepted (\d+) of (\d+)", lg)
        if len(acc) > 1:
            a_ = sum(int(x[0]) for x in acc[1:]); n_ = sum(int(x[1]) for x in acc[1:])
            row["draft_accept"] = round(100 * a_ / n_, 1) if n_ else None
        pf = re.findall(r"pcie_frac ([\d.]+) \(was", lg)
        if pf:
            row["pcie_frac_max"] = max(float(x) for x in pf)
        mm = re.search(r"draft layer loaded .*?, (\d+) MiB of VRAM", lg)
        if mm:
            row["mtp_mib"] = int(mm.group(1))
        m = re.search(r"expert cache (\d+) slots", lg)
        row["slots"] = int(m.group(1)) if m else None
    return row


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("outname")
    ap.add_argument("--rounds", type=int, default=3)
    ap.add_argument("--variant", action="append", required=True)
    ap.add_argument("--workload", default="A", choices=("A", "B", "AB"), help="A: 4문항 생각 끔 400토큰, B: 코드·계산 2문항 생각 켬 800토큰")
    a = ap.parse_args()
    global WORKLOAD
    WORKLOAD = a.workload
    vs = [parse_variant(s) for s in a.variant]
    outdir = OUT / a.outname
    outdir.mkdir(parents=True, exist_ok=True)
    rows = []
    for r in range(a.rounds):
        order = vs if r % 2 == 0 else list(reversed(vs))
        for v in order:
            row = run_once(v, outdir, f"r{r + 1}-{v['name']}")
            rows.append(row)
            print(json.dumps(row, ensure_ascii=False), flush=True)
            with open(outdir / "rows.jsonl", "a", encoding="utf-8") as f:
                f.write(json.dumps(row, ensure_ascii=False) + "\n")
    print("\nSUMMARY (decode tok/s over the fixed prompts)")
    for v in vs:
        xs = [x["decode_tps"] for x in rows if x["variant"] == v["name"] and "decode_tps" in x]
        hr = [x.get("hit_rate") for x in rows if x["variant"] == v["name"] and x.get("hit_rate")]
        xb = [x["decode_tps_b"] for x in rows if x["variant"] == v["name"] and "decode_tps_b" in x]
        ac = [x.get("draft_accept") for x in rows if x["variant"] == v["name"] and x.get("draft_accept") is not None]
        if xs:
            extra = f"  B median {statistics.median(xb):6.2f} runs {xb}" if xb else ""
            print(f"  {v['name']:<14} median {statistics.median(xs):6.2f}  runs {xs}  hit {hr}  accept {ac}{extra}")


if __name__ == "__main__":
    main()
