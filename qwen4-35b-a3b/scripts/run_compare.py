"""Start llama-server for one model, ask each prompt (greedy), save answers + speed.

usage: python run_compare.py <label> <gguf path> <n_cpu_moe>
"""
import json
import os
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

HERE = Path(__file__).parent
SERVER = os.environ.get("LLAMA_SERVER", "llama-server")  # path to llama-server
PORT = 18190

label, model = sys.argv[1], sys.argv[2]
prompts = json.loads((HERE / "prompts.json").read_text(encoding="utf-8"))


class _Running:  # an already-running server given as a port number
    def poll(self): return None
    def terminate(self): pass
    def wait(self, t=None): pass
    def kill(self): pass


if model.isdigit():
    PORT = int(model)
    proc = _Running()
else:
    ncmoe = sys.argv[3]
    log = open(HERE / f"server_{label}.log", "w", encoding="utf-8")
    proc = subprocess.Popen(
        [SERVER, "-m", model, "--device", "Vulkan1", "-ngl", "99", "--n-cpu-moe", ncmoe,
         "-fa", "on", "-c", "16384", "-t", "6", "--host", "127.0.0.1", "--port", str(PORT),
         "--parallel", "1"],
        stdout=log, stderr=subprocess.STDOUT,
    )


def post(path, body, timeout=900):
    req = urllib.request.Request(
        f"http://127.0.0.1:{PORT}{path}", data=json.dumps(body).encode(),
        headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read())


try:
    for _ in range(300):
        try:
            with urllib.request.urlopen(f"http://127.0.0.1:{PORT}/health", timeout=2) as r:
                if json.loads(r.read()).get("status") == "ok":
                    break
        except Exception:
            pass
        if proc.poll() is not None:
            sys.exit(f"server exited early, see server_{label}.log")
        time.sleep(2)
    else:
        sys.exit("server did not become ready")

    results = []
    for p in prompts:
        t0 = time.time()
        r = post("/v1/chat/completions", {
            "messages": [{"role": "user", "content": p["prompt"]}],
            "temperature": 0, "max_tokens": 6000, "seed": 1,
        })
        msg = r["choices"][0]["message"]
        timings = r.get("timings", {})
        results.append({
            "id": p["id"],
            "answer": msg.get("content", ""),
            "reasoning_chars": len(msg.get("reasoning_content") or ""),
            "completion_tokens": r.get("usage", {}).get("completion_tokens"),
            "gen_tok_s": timings.get("predicted_per_second"),
            "prompt_tok_s": timings.get("prompt_per_second"),
            "wall_s": round(time.time() - t0, 1),
        })
        print(p["id"], results[-1]["completion_tokens"], results[-1]["gen_tok_s"], flush=True)
    (HERE / f"answers_{label}.json").write_text(
        json.dumps(results, ensure_ascii=False, indent=2), encoding="utf-8")
finally:
    proc.terminate()
    try:
        proc.wait(30)
    except subprocess.TimeoutExpired:
        proc.kill()
