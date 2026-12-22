#!/usr/bin/env python3
"""Measure a single active inference slot over the local web API."""
import argparse
import json
from pathlib import Path
import statistics
import subprocess
import threading
import time
import urllib.request

def sample():
    mem = dict(line.split(":", 1) for line in Path("/proc/meminfo").read_text().splitlines())
    ram = (int(mem["MemTotal"].split()[0]) - int(mem["MemAvailable"].split()[0])) / 1048576
    gpu = subprocess.check_output(["nvidia-smi", "--query-gpu=memory.used,memory.total",
                                   "--format=csv,noheader,nounits"], text=True)
    used, total = map(int, gpu.strip().splitlines()[0].split(","))
    return {"ram_used_gib": round(ram, 3), "vram_used_mib": used, "vram_total_mib": total}

def get_json(url):
    with urllib.request.urlopen(url, timeout=10) as r:
        return json.load(r)

def one(base, prompt, max_tokens):
    body = {"model": "Qwen4-35B-A3B TH NVFP4",
            "messages": [{"role": "user", "content": prompt}], "max_tokens": max_tokens,
            "temperature": 0.2, "reasoning_effort": "low", "stream": True,
            "stream_options": {"include_usage": True}}
    request = urllib.request.Request(base + "/v1/chat/completions",
                                     data=json.dumps(body).encode(), headers={"Content-Type": "application/json"})
    samples = [sample()]
    stop = threading.Event()

    def monitor():
        while not stop.wait(0.25):
            samples.append(sample())

    thread = threading.Thread(target=monitor)
    thread.start()
    first = last = None
    usage = {}
    finish = None
    answer = []
    start = time.perf_counter()

    try:
        with urllib.request.urlopen(request, timeout=600) as response:
            for line in response:
                if not line.startswith(b"data: ") or line.strip() == b"data: [DONE]":
                    continue
                obj = json.loads(line[6:])
                if obj.get("error"):
                    raise RuntimeError(obj["error"])
                if obj.get("usage"):
                    usage = obj["usage"]
                for choice in obj.get("choices", []):
                    delta = choice.get("delta", {})
                    content = delta.get("content") or ""
                    reason = delta.get("reasoning_content") or delta.get("reasoning") or ""
                    if content or reason:
                        now = time.perf_counter()
                        if first is None:
                            first = now
                        last = now
                        if content:
                            answer.append(content)
                    finish = choice.get("finish_reason") or finish
        end = time.perf_counter()
    finally:
        stop.set()
        thread.join()
        samples.append(sample())

    tokens = usage.get("completion_tokens", 0)
    assert first is not None and tokens > 1 and end > first and answer, (usage, finish, answer)
    return {"completion_tokens": tokens, "ttft_s": round(first - start, 3),
            "tok_per_s": round(tokens / (end - first), 2),
            "total_s": round(end - start, 3), "finish_reason": finish,
            "ram_peak_gib": max(x["ram_used_gib"] for x in samples),
            "vram_peak_mib": max(x["vram_used_mib"] for x in samples),
            "answer": "".join(answer)}

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--base", default="http://127.0.0.1:8090")
    parser.add_argument("--out", required=True, type=Path)
    args = parser.parse_args()
    status = get_json("http://127.0.0.1:8080/v1/status")
    web_stats = get_json(args.base + "/api/stats")
    idle = sample()
    prompts = Path(__file__).parent / "th-nvfp4" / "prompts"
    results = []
    for name in ("thai_language", "erp_coding", "structured_json"):
        prompt = (prompts / f"{name}.txt").read_text()
        for round_no in (1, 2):
            result = {"task": name, "round": round_no, **one(args.base, prompt, 600)}
            results.append(result)
            print(json.dumps({k:v for k,v in result.items() if k != "answer"}, ensure_ascii=False), flush=True)
    report = {"engine_status": status, "web_stats": web_stats, "idle": idle, "results": results,
              "ttft_median_s": round(statistics.median(x["ttft_s"] for x in results), 3),
              "tok_per_s_median": round(statistics.median(x["tok_per_s"] for x in results), 2),
              "ram_peak_gib": max(x["ram_peak_gib"] for x in results),
              "vram_peak_mib": max(x["vram_peak_mib"] for x in results)}
    args.out.write_text(json.dumps(report, ensure_ascii=False, indent=2))
    print("SAVED", args.out, flush=True)

if __name__ == "__main__":
    main()
