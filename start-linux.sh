#!/usr/bin/env bash
set -euo pipefail

repo=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
runtime=${AI101_RUNTIME:-"$(dirname "$repo")/ai101-runtime"}
runtime=$(realpath "$runtime")
engine="$runtime/engine/basalt-v0.10.0-linux-x64/bin/basalt"
python="$runtime/.venv/bin/python"
export AI101_MODEL_PATH=${AI101_MODEL_PATH:-"$runtime/out/Qwen4-35B-A3B-TH-NVFP4.basalt"}
dual_engine="$runtime/muse/basalt-main/bin/basalt-dual"
muse_model="$runtime/muse/Muse-Glimmer-1.5-30B-STQ-3.00bpw-Attn3.50.basalt"
if [[ -x "$dual_engine" && -f "$muse_model" && "$AI101_MODEL_PATH" == "$runtime/out/Qwen4-35B-A3B-TH-NVFP4.basalt" ]]; then
    engine="$dual_engine"
    export AI101_MUSE_MODEL="$muse_model"
fi
export AI101_MAX_RUNNING=${AI101_MAX_RUNNING:-4}
cublas=$(find "$runtime/.venv" -name libcublasLt.so.13 -print -quit)
if [[ -n "$cublas" ]]; then
    export LD_LIBRARY_PATH="${cublas%/*}${LD_LIBRARY_PATH:+:$LD_LIBRARY_PATH}"
fi
mkdir -p "$runtime/logs"
test -x "$engine"
test -x "$python"
test -f "$AI101_MODEL_PATH"

if ss -H -ltn '( sport = :8080 or sport = :8090 )' | grep -q .; then
    echo "Port 8080 or 8090 is already in use" >&2
    exit 1
fi

"$python" - "$runtime/basalt-linux.json" <<'PY'
import json, os, sys
config = {
    "server": {"host": "127.0.0.1", "port": 8080},
    "engine": {
        "max-context": 32768, "kv": "nvfp4", "ple-io": "direct",
        "drafter": "dflash2", "spec": 8, "pool-affinity": "auto",
        "vision": "dynamic", "max-running": int(os.environ["AI101_MAX_RUNNING"]),
        "fit-max-tokens": True,
    },
    "models": [{"model": os.environ["AI101_MODEL_PATH"]}],
}
if muse_model := os.environ.get("AI101_MUSE_MODEL"):
    config["version"] = 2
    config["models"][0]["alias"] = "Qwen4-35B-A3B TH NVFP4"
    config["models"][0]["max-context"] = 65536
    config["models"].append({
        "model": muse_model, "alias": "Muse-Glimmer-1.5-30B-STQ-3.00bpw-Attn3.50",
        "max-context": 98304, "kv": "int8", "spec": 16, "max-running": 4, "vram-reserve-mib": 300, "stall-seconds": 300,
    })
with open(sys.argv[1], "w") as f:
    json.dump(config, f, indent=2)
PY
"$engine" config check "$runtime/basalt-linux.json"
nohup "$engine" serve --config "$runtime/basalt-linux.json" >"$runtime/logs/basalt-linux.log" 2>&1 </dev/null &
engine_pid=$!
echo "$engine_pid" >"$runtime/logs/basalt.pid"
"$python" - "$engine_pid" <<'PY'
import json, os, sys, time, urllib.request
pid = int(sys.argv[1])
for _ in range(180):
    os.kill(pid, 0)
    try:
        with urllib.request.urlopen("http://127.0.0.1:8080/v1/status", timeout=3) as r:
            status = json.load(r)
        if status.get("loaded"):
            print("Basalt ready:", status.get("model"), flush=True)
            break
    except (OSError, ValueError):
        pass
    time.sleep(2)
else:
    raise SystemExit("Basalt did not finish loading within 360 seconds")
PY
nohup "$python" "$repo/web/server.py" --host 127.0.0.1 --port 8090 >"$runtime/logs/web-linux.log" 2>&1 </dev/null &
echo "$!" >"$runtime/logs/web.pid"
for _ in $(seq 1 30); do
    if curl -fsS http://127.0.0.1:8090/api/health; then
        echo
        exit 0
    fi
    sleep 1
done
exit 1
