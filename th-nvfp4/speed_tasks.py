# วัดความเร็วงานเดี่ยวทุกชนิดโจทย์ (และ 2 งานพร้อมกันสำหรับโจทย์ไทย) ยิงตรงที่ Basalt
# ใช้: python speed_tasks.py <label> <out.json> [rounds]
import io, json, os, sys, time, threading, urllib.request

BASE = "http://127.0.0.1:8080"
PROMPT_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "prompts")
TASKS = ["thai_language", "erp_coding", "structured_json", "math_reasoning", "nodejs", "javascript", "typescript", "postgresql"]
LABEL, OUT = sys.argv[1], sys.argv[2]
ROUNDS = int(sys.argv[3]) if len(sys.argv) > 3 else 2
MAX_TOKENS = 600


def status():
    return json.load(urllib.request.urlopen(BASE + "/v1/status", timeout=5))


def wait_idle():
    for _ in range(90):
        try:
            if status().get("concurrency", {}).get("running", 1) == 0:
                return
        except Exception:
            return
        time.sleep(2)


def one(prompt, key, out):
    body = json.dumps({"model": "x", "messages": [{"role": "user", "content": prompt}], "max_tokens": MAX_TOKENS, "temperature": 0,
                       "stream": True, "stream_options": {"include_usage": True}, "reasoning_effort": "low"}, ensure_ascii=False).encode("utf-8")
    req = urllib.request.Request(BASE + "/v1/chat/completions", data=body, headers={"Content-Type": "application/json"})
    t0 = time.time(); first = None; toks = 0; finish = None
    with urllib.request.urlopen(req, timeout=600) as r:
        for line in r:
            if not line.startswith(b"data: ") or line.strip() == b"data: [DONE]":
                continue
            d = json.loads(line[6:])
            if d.get("choices"):
                if first is None:
                    first = time.time()
                finish = d["choices"][0].get("finish_reason") or finish
            if d.get("usage"):
                toks = d["usage"].get("completion_tokens", toks)
    t1 = time.time()
    out[key] = {"tokens": toks, "ttft_s": round(first - t0, 2), "tps": round(toks / (t1 - first), 1), "finish": finish}


rows = []
model = (status().get("model") or status().get("model_id") or "?")
for task in TASKS:
    prompt = io.open(os.path.join(PROMPT_DIR, f"{task}.txt"), encoding="utf-8").read()
    for rnd in range(1, ROUNDS + 1):
        wait_idle(); out = {}
        one(prompt, 0, out)
        rows.append({"task": task, "concurrent": 1, "round": rnd, **out[0]})
        print(f"{task:16s} x1 r{rnd}: {out[0]['tps']:6.1f} tok/s  tokens={out[0]['tokens']} finish={out[0]['finish']}", flush=True)

prompt = io.open(os.path.join(PROMPT_DIR, "thai_language.txt"), encoding="utf-8").read()
for rnd in range(1, ROUNDS + 1):
    wait_idle(); out = {}
    ts = [threading.Thread(target=one, args=(f"(งานที่ {k}) " + prompt, k, out)) for k in (1, 2)]
    t = time.time(); [x.start() for x in ts]; [x.join() for x in ts]; wall = time.time() - t
    per = [out[k]["tps"] for k in (1, 2)]
    total = round(sum(out[k]["tokens"] for k in (1, 2)) / wall, 1)
    rows.append({"task": "thai_language", "concurrent": 2, "round": rnd, "per_request_tps": per, "aggregate_tps": total})
    print(f"thai_language    x2 r{rnd}: {per} total {total}", flush=True)

json.dump({"label": LABEL, "model": model, "max_tokens": MAX_TOKENS, "temperature": 0, "reasoning_effort": "low",
           "at": time.strftime("%Y-%m-%d %H:%M:%S"), "rows": rows}, io.open(OUT, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
print("saved", OUT)
