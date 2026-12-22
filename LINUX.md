# Linux Native (Ubuntu)

The web server supports Linux RAM/CPU metrics and the environment variables `AI101_MODEL_PATH` and `AI101_MAX_RUNNING`. The Linux launcher defaults to four active inference slots. The single-model setup uses 32,768 tokens with NVFP4 KV, DFlash-2, dynamic vision and direct PLE I/O. When the dual Basalt build and Muse Glimmer pack are present at the paths below, both models are configured for 65,536 tokens and Muse uses four slots with INT8 KV. Basalt loads Qwen4 first and swaps models on request. Both ports are bound to localhost.

Prepare Basalt v0.10.0, its Python environment and a verified Thai model as described in `th-nvfp4/PROMPT.md`. On Ubuntu 22.04 the release executable requires a newer glibc and libstdc++; use a compatible local runtime or build for the host. The lai512 setup places these libraries in an independent runtime directory. Install Pillow, pypdf, openpyxl and numpy in the runtime Python virtual environment.

The launcher expects the following layout beside the repository (set `AI101_RUNTIME` to use a different directory):

```
ai101-runtime/
  engine/basalt-v0.10.0-linux-x64/bin/basalt
  .venv/bin/python
  out/Qwen4-35B-A3B-TH-NVFP4.basalt
  muse/basalt-main/bin/basalt-dual  # dual-model setup
  muse/Muse-Glimmer-1.5-30B-STQ-3.00bpw-Attn3.50.basalt
```

From the repository:

```sh
./start-linux.sh
python3 benchmark-linux.py --out ../ai101-runtime/logs/benchmark-linux.json
```

Use SSH port forwarding to visit the local web server from another computer. Logs and service PIDs are in the runtime's logs directory.
