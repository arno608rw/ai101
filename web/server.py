import argparse
from collections import deque
import ctypes
from ctypes import wintypes
import http.client
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
import platform
import re
import subprocess
import sys
import threading
import time
import urllib.request

WEB_DIR = os.path.dirname(os.path.abspath(__file__))
INDEX_PATH = os.path.join(WEB_DIR, "index.html")
WORKER_PATH = os.path.join(WEB_DIR, "extract_worker.py")
BASALT_HOST = "127.0.0.1"
BASALT_PORT = 8080
BASALT_URL = f"http://{BASALT_HOST}:{BASALT_PORT}"
DEFAULT_MODEL_ID = "Qwen4-35B-A3B TH NVFP4"
MODEL_FILE_PATH = os.environ.get("AI101_MODEL_PATH", r"D:\AI-Models\LLM-Speed-Lab\qwen4-th-nvfp4\Qwen4-35B-A3B-TH-NVFP4.basalt")

MAX_REQUEST_BYTES = 25 * 1024 * 1024
MAX_MESSAGES = 30
MAX_TOTAL_TEXT_CHARS = 100_000
MAX_API_TEXT_CHARS = 500_000
MAX_IMAGES_PER_REQUEST = 3
MAX_TOKENS_CAP = 8192  # เพดานของ Public API (/v1)
MAX_TOKENS_CAP_CHAT = 32768  # เพดานของหน้าเว็บ (/api/chat) = max-context ของ Basalt ซึ่งเปิด fit-max-tokens ไว้
# (ลด max_tokens ให้พอดีกับ context ที่เหลือจากคำถามเอง ไม่ตอบ 400) ต้องตรงกับ max ของช่อง Max Tokens ใน index.html
EXTRACT_TIMEOUT_S = 15

# ฉบับเผยแพร่: IP จริงของเครื่อง reverse proxy ถูกแทนด้วย <PROXY_IP_n> ให้ใส่ IP ของ proxy ตัวเองแทน
ALLOWED_CLIENTS = {"127.0.0.1", "::1", "<PROXY_IP_1>", "<PROXY_IP_2>"}
TRUSTED_PROXIES = {"127.0.0.1", "::1", "<PROXY_IP_2>"}
ALLOWED_ROLES = {"system", "user", "assistant"}
ALLOWED_EFFORTS = {"none", "low", "high", "xhigh"}
# Qwen4 TH ตอบวนซ้ำ/ยาวไม่จบได้ที่ temperature ต่ำ (พบบน pack IQ3_XXS) — ผู้ทำโมเดล (Centillex) แนะนำ presence_penalty 1.5 ทั้งรุ่น GGUF และ TH-NVFP4
PRESENCE_PENALTY = 1.5
DATA_IMAGE_RE = re.compile(r"^data:image/(?:jpeg|jpg|png|webp|gif);base64,[A-Za-z0-9+/=\s]+$", re.I)

RATE_LIMIT_MAX_CHAT = 12
RATE_LIMIT_MAX_EXTRACT = 15
RATE_LIMIT_WINDOW_S = 60.0
_rate_lock = threading.Lock()
_chat_buckets: dict[str, list[float]] = {}
_extract_buckets: dict[str, list[float]] = {}
QUEUE_MAX_WAITING = 12
QUEUE_MAX_PER_IP = 2
QUEUE_MAX_ACTIVE = int(os.environ.get("AI101_MAX_RUNNING", "2"))  # ต้องเท่ากับ max-running ของ Basalt (start-winner.ps1) ถ้าเกิน งานจะไปรอคิวซ้อนใน Basalt โดยผู้ใช้ไม่เห็นลำดับ
QUEUE_WAIT_TIMEOUT_S = 600.0  # งานยาวสุดเกือบ 32768 โทเคนใช้เวลาหลายนาที คนถัดไปในคิวจึงต้องรอได้นานกว่านั้น
_host_spec_cache: dict | None = None


class InferenceQueue:
    """Thread-safe fair FIFO queue: รันพร้อมกันได้ max_active งาน (เท่าจำนวน slot ของ Basalt) ที่เหลือรอคิว"""

    def __init__(self, max_waiting: int, max_per_ip: int, max_active: int = 1):
        self.max_waiting = max_waiting
        self.max_per_ip = max_per_ip
        self.max_active = max(1, max_active)
        self._cond = threading.Condition()
        self._active: set[tuple[int, str]] = set()
        self._waiting: deque[tuple[int, str]] = deque()
        self._next_id = 1
        self._total_served = 0

    def _ip_count(self, ip: str) -> int:
        cnt = sum(1 for _, tip in self._active if tip == ip)
        cnt += sum(1 for _, tip in self._waiting if tip == ip)
        return cnt

    def enqueue(self, ip: str) -> tuple[tuple[int, str] | None, str | None]:
        with self._cond:
            if self._ip_count(ip) >= self.max_per_ip:
                return None, f"คุณมีงานอยู่ในคิวครบ {self.max_per_ip} งานแล้ว กรุณารองานเดิมเสร็จก่อน"
            if len(self._active) < self.max_active and not self._waiting:
                ticket = (self._next_id, ip)
                self._next_id += 1
                self._active.add(ticket)
                return ticket, None
            if len(self._waiting) >= self.max_waiting:
                return None, f"คิวเต็มแล้ว (รอสูงสุด {self.max_waiting} งาน) กรุณาลองใหม่สักครู่"
            ticket = (self._next_id, ip)
            self._next_id += 1
            self._waiting.append(ticket)
            return ticket, None

    def position(self, ticket: tuple[int, str]) -> tuple[int, int]:
        with self._cond:
            if ticket in self._active:
                return 0, len(self._waiting)
            for idx, item in enumerate(self._waiting, start=1):
                if item == ticket:
                    return idx, len(self._waiting)
            return -1, len(self._waiting)

    def wait_turn(self, ticket: tuple[int, str], timeout_s: float, on_wait=None) -> str:
        """Returns 'ready', 'cancelled', or 'timeout'."""
        deadline = time.monotonic() + timeout_s
        last_sent: tuple[int, int] | None = None
        last_tick = 0.0
        with self._cond:
            while True:
                if ticket in self._active:
                    return "ready"
                try:
                    pos = list(self._waiting).index(ticket) + 1
                except ValueError:
                    return "cancelled"
                waiting_cnt = len(self._waiting)
                now = time.monotonic()
                if now >= deadline:
                    self._remove_locked(ticket)
                    return "timeout"
                if on_wait is not None and (last_sent != (pos, waiting_cnt) or now - last_tick >= 0.5):
                    last_sent = (pos, waiting_cnt)
                    last_tick = now
                    self._cond.release()
                    try:
                        keep = on_wait(pos, waiting_cnt)
                    finally:
                        self._cond.acquire()
                    if not keep:
                        self._remove_locked(ticket)
                        return "cancelled"
                    continue
                self._cond.wait(timeout=min(0.4, max(0.05, deadline - now)))

    def _remove_locked(self, ticket: tuple[int, str]) -> None:
        if ticket in self._active:
            self._active.discard(ticket)
            self._total_served += 1
            while self._waiting and len(self._active) < self.max_active:
                self._active.add(self._waiting.popleft())
            self._cond.notify_all()
            return
        try:
            self._waiting.remove(ticket)
            self._cond.notify_all()
        except ValueError:
            pass

    def cancel(self, ticket: tuple[int, str]) -> None:
        with self._cond:
            self._remove_locked(ticket)

    def release(self, ticket: tuple[int, str]) -> None:
        with self._cond:
            self._remove_locked(ticket)

    def snapshot(self) -> dict:
        with self._cond:
            return {
                "active": len(self._active),
                "max_active": self.max_active,
                "waiting": len(self._waiting),
                "max_waiting": self.max_waiting,
                "max_per_ip": self.max_per_ip,
                "total_served": self._total_served,
            }


_queue = InferenceQueue(QUEUE_MAX_WAITING, QUEUE_MAX_PER_IP, QUEUE_MAX_ACTIVE)
_WEB_STARTED = time.time()

PAGE_CSP = (
    "default-src 'self'; "
    "script-src 'self' 'unsafe-inline'; "
    "style-src 'self' 'unsafe-inline'; "
    "img-src 'self' data:; "
    "frame-src 'self' data: blob:; "
    "connect-src 'self'; "
    "base-uri 'none'; "
    "form-action 'none'; "
    "frame-ancestors 'none'"
)


class MEMORYSTATUSEX(ctypes.Structure):
    _fields_ = [
        ("dwLength", wintypes.DWORD),
        ("dwMemoryLoad", wintypes.DWORD),
        ("ullTotalPhys", ctypes.c_uint64),
        ("ullAvailPhys", ctypes.c_uint64),
        ("ullTotalPageFile", ctypes.c_uint64),
        ("ullAvailPageFile", ctypes.c_uint64),
        ("ullTotalVirtual", ctypes.c_uint64),
        ("ullAvailVirtual", ctypes.c_uint64),
        ("ullAvailExtendedVirtual", ctypes.c_uint64),
    ]


def fetch_system_ram() -> dict:
    try:
        if sys.platform.startswith("linux"):
            with open("/proc/meminfo", encoding="ascii") as f:
                values = dict(line.split(":", 1) for line in f)
            total = int(values["MemTotal"].split()[0])
            available = int(values["MemAvailable"].split()[0])
            used = total - available
            return {"ok": True, "used_gb": round(used / 1048576, 2),
                    "total_gb": round(total / 1048576, 2),
                    "percent": round(used / total * 100, 1)}
        ms = MEMORYSTATUSEX()
        ms.dwLength = ctypes.sizeof(ms)
        if ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(ms)):
            total_gb = ms.ullTotalPhys / (1024 ** 3)
            used_gb = (ms.ullTotalPhys - ms.ullAvailPhys) / (1024 ** 3)
            return {
                "ok": True,
                "used_gb": round(used_gb, 2),
                "total_gb": round(total_gb, 2),
                "percent": round(used_gb / total_gb * 100.0, 1) if total_gb > 0 else 0.0,
            }
    except Exception as e:
        return {"ok": False, "error": str(e)}
    return {"ok": False, "error": "GlobalMemoryStatusEx failed"}


def fetch_gpu_stats() -> dict:
    try:
        raw = subprocess.check_output(
            [
                "nvidia-smi",
                "--query-gpu=name,memory.used,memory.free,memory.total,utilization.gpu,utilization.memory,temperature.gpu,power.draw",
                "--format=csv,noheader,nounits",
            ],
            text=True,
            timeout=3,
            creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0,
        ).strip()
        parts = [p.strip() for p in raw.splitlines()[0].split(",")]
        return {
            "ok": True,
            "name": parts[0],
            "vram_used_mib": float(parts[1]),
            "vram_free_mib": float(parts[2]),
            "vram_total_mib": float(parts[3]),
            "gpu_util_pct": float(parts[4]),
            "mem_util_pct": float(parts[5]),
            "temp_c": float(parts[6]),
            "power_w": float(parts[7]),
        }
    except Exception as e:
        return {"ok": False, "error": str(e)}


def get_host_spec() -> dict:
    global _host_spec_cache
    if _host_spec_cache is not None:
        return _host_spec_cache

    cpu_name = platform.processor() or "Unknown CPU"
    if os.name == "nt":
        try:
            import winreg
            with winreg.OpenKey(
                winreg.HKEY_LOCAL_MACHINE,
                r"HARDWARE\DESCRIPTION\System\CentralProcessor\0",
            ) as k:
                cpu_name = str(winreg.QueryValueEx(k, "ProcessorNameString")[0]).strip()
        except Exception:
            pass
    elif sys.platform.startswith("linux"):
        try:
            with open("/proc/cpuinfo", encoding="ascii") as f:
                cpu_name = next(line.split(":", 1)[1].strip() for line in f if line.startswith("model name"))
        except (OSError, StopIteration):
            pass
    cpu_cores = os.cpu_count() or 0
    cpu_display = f"{cpu_name} ({cpu_cores} เธรด)" if cpu_cores else cpu_name

    gpu_name, gpu_driver, gpu_vram_gb = "", "", None
    try:
        raw = subprocess.check_output(
            ["nvidia-smi", "--query-gpu=name,driver_version,memory.total", "--format=csv,noheader,nounits"],
            text=True,
            timeout=3,
            creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0,
        ).strip()
        parts = [p.strip() for p in raw.splitlines()[0].split(",")]
        gpu_name = parts[0]
        gpu_driver = parts[1]
        gpu_vram_gb = round(float(parts[2]) / 1024.0, 1)
    except Exception:
        pass

    ram = fetch_system_ram()
    os_name = platform.platform()
    if os.name == "nt":
        try:
            wv = sys.getwindowsversion()
            os_name = f"Windows 11 Pro (Build {wv.build})" if wv.build >= 22000 else f"Windows 10 (Build {wv.build})"
        except Exception:
            pass

    model_file = os.path.basename(MODEL_FILE_PATH)
    model_size_gb = None
    try:
        model_size_gb = round(os.path.getsize(MODEL_FILE_PATH) / (1024 ** 3), 2)
    except Exception:
        pass

    _host_spec_cache = {
        "cpu": cpu_display,
        "gpu_name": gpu_name,
        "gpu_driver": gpu_driver,
        "gpu_vram_gb": gpu_vram_gb,
        "ram_total_gb": ram.get("total_gb") if ram.get("ok") else None,
        "os": os_name,
        "model_file": model_file,
        "model_size_gb": model_size_gb,
        "local_only": True,
        "sandboxed": True,
    }
    return _host_spec_cache


def fetch_basalt_metrics_raw() -> tuple[bool, dict | None, dict | None, str | None]:
    health_obj = None
    try:
        with urllib.request.urlopen(f"{BASALT_URL}/health", timeout=2) as r:
            if r.status != 200:
                return False, None, None, f"health HTTP {r.status}"
            health_obj = json.loads(r.read().decode("utf-8", errors="replace"))
    except Exception as e:
        return False, None, None, str(e)

    try:
        with urllib.request.urlopen(f"{BASALT_URL}/metrics", timeout=2) as r:
            m = json.loads(r.read().decode("utf-8", errors="replace"))
        return True, health_obj, m, None
    except Exception as e:
        return True, health_obj, None, str(e)


def parse_basalt_stats(ok: bool, h: dict | None, m: dict | None, err: str | None) -> dict:
    out = {
        "ok": ok,
        "state": "offline" if not ok else "loaded",
        "model_id": "",
        "images": bool(h.get("images")) if isinstance(h, dict) else False,
        "error": err,
        "engine": {},
        "live": {},
        "summary": {},
        "recent_requests": [],
    }
    if not ok or not m:
        return out

    models = m.get("models") or []
    if models:
        m0 = models[0]
        out["model_id"] = str(m0.get("id") or "")
        st = m0.get("status")
        if isinstance(st, dict) and st.get("value"):
            out["state"] = str(st["value"])
        arch = m0.get("architecture") or {}
        if "image" in (arch.get("input_modalities") or []):
            out["images"] = True

    eng = m.get("engine") or {}
    started = m.get("started")  # epoch วินาทีที่ Basalt เริ่มทำงาน
    out["engine"] = {
        "model": eng.get("model") or out["model_id"],
        "version": eng.get("version") or eng.get("engine") or "",
        "quant": eng.get("quant") or "",
        "kv": eng.get("kv") or "",
        "max_context": eng.get("max_context") or eng.get("context"),
        "spec": eng.get("spec"),
        "expert_slots": eng.get("expert_slots"),
        "expert_total": eng.get("expert_total"),
        "expert_cache_mib": eng.get("expert_cache_mib"),
        "ram_experts_mib": eng.get("ram_experts_mib"),
        "pool_workers": eng.get("pool_workers"),
        "vram_free_mib": eng.get("vram_free_mib"),
        "uptime_s": max(0, int(time.time() - started)) if isinstance(started, (int, float)) else None,
    }

    live = m.get("live") or {}
    kv_obj = live.get("kv") or {}
    slots_obj = live.get("slots") or {}
    out["live"] = {
        "state": live.get("state") or out["state"],
        "phase": live.get("phase"),
        "generated": live.get("generated"),
        "tok_s": live.get("tok_s"),
        "elapsed_s": live.get("elapsed_s"),
        "kv_used": kv_obj.get("used_tokens", 0),
        "kv_capacity": kv_obj.get("capacity_tokens", eng.get("max_context") or 32768),
        "active_slots": slots_obj.get("active", 0),
        "total_slots": slots_obj.get("total", 1),
        "queue_depth": slots_obj.get("queue_depth", live.get("queued", 0)),
    }

    reqs = m.get("requests") or []
    recent, decode_vals, ttft_vals, hit_vals, draft_vals = [], [], [], [], []
    total_out, total_prompt = 0, 0

    for r in reqs:
        if not isinstance(r, dict):
            continue
        out_tok = r.get("output_tokens")
        pr_tok = r.get("prompt_tokens")
        if isinstance(out_tok, (int, float)):
            total_out += int(out_tok)
        if isinstance(pr_tok, (int, float)):
            total_prompt += int(pr_tok)

        dec = r.get("decode_tok_s")
        if isinstance(dec, (int, float)) and dec > 0:
            decode_vals.append(float(dec))

        ttft_s = r.get("ttft_s")
        ttft_ms = round(float(ttft_s) * 1000.0, 1) if isinstance(ttft_s, (int, float)) else None
        if ttft_ms is not None and ttft_ms >= 0:
            ttft_vals.append(ttft_ms)

        hr = r.get("hit_rate")
        hit_pct = round(float(hr) * 100.0, 1) if isinstance(hr, (int, float)) else None
        if hit_pct is not None:
            hit_vals.append(hit_pct)

        offered = r.get("drafts_offered")
        accepted = r.get("drafts_accepted")
        draft_pct = None
        if isinstance(offered, (int, float)) and offered > 0 and isinstance(accepted, (int, float)):
            draft_pct = round(100.0 * float(accepted) / float(offered), 1)
            draft_vals.append(draft_pct)

        if len(recent) < 10:
            recent.append({
                "id": str(r.get("id") or ""),
                "decode_tok_s": round(float(dec), 1) if isinstance(dec, (int, float)) else None,
                "ttft_ms": ttft_ms,
                "prompt_tokens": int(pr_tok) if isinstance(pr_tok, (int, float)) else None,
                "reused": int(r.get("reused")) if isinstance(r.get("reused"), (int, float)) else 0,
                "output_tokens": int(out_tok) if isinstance(out_tok, (int, float)) else None,
                "duration_s": round(float(r.get("duration_s")), 2) if isinstance(r.get("duration_s"), (int, float)) else None,
                "hit_rate_pct": hit_pct,
                "draft_accept_pct": draft_pct,
                "draft_len": round(float(r.get("draft_len")), 2) if isinstance(r.get("draft_len"), (int, float)) else None,
                "finish": str(r.get("finish") or ""),
            })

    # ยอดรวมต้องมาจากตัวนับสะสมของ Basalt (totals) เพราะรายการ requests เก็บไว้แค่ชุดล่าสุด
    # ถ้าเอาความยาวรายการมาเป็นยอดรวม ตัวเลขจะค้างที่จำนวนชุดล่าสุดและโทเคนรวมจะขึ้นๆ ลงๆ
    totals = m.get("totals") if isinstance(m.get("totals"), dict) else {}

    def total_of(key: str, fallback: int) -> int:
        val = totals.get(key)
        return int(val) if isinstance(val, (int, float)) else fallback

    out["recent_requests"] = recent
    out["summary"] = {
        "total_requests": total_of("requests", len(reqs)),
        "total_output_tokens": total_of("written", total_out),
        "total_prompt_tokens": total_of("prompt", total_prompt),
        "since": total_of("since", 0) or None,
        "window_requests": len(reqs),  # จำนวนคำสั่งที่ใช้คิดค่าเฉลี่ย/สูงสุดด้านล่าง
        "avg_decode_tok_s": round(sum(decode_vals) / len(decode_vals), 1) if decode_vals else None,
        "peak_decode_tok_s": round(max(decode_vals), 1) if decode_vals else None,
        "avg_ttft_ms": round(sum(ttft_vals) / len(ttft_vals), 0) if ttft_vals else None,
        "avg_hit_rate_pct": round(sum(hit_vals) / len(hit_vals), 1) if hit_vals else None,
        "avg_draft_accept_pct": round(sum(draft_vals) / len(draft_vals), 1) if draft_vals else None,
    }
    return out


def fetch_basalt_health() -> dict:
    ok, h, m, err = fetch_basalt_metrics_raw()
    st = parse_basalt_stats(ok, h, m, err)
    latest = st["recent_requests"][0] if st["recent_requests"] else {}
    return {
        "ok": st["ok"],
        "state": st["state"],
        "model_id": st["model_id"],
        "images": st["images"],
        "expert_cache_hit_pct": latest.get("hit_rate_pct"),
        "spec_accept_pct": latest.get("draft_accept_pct"),
        "error": st["error"],
    }


def fetch_all_stats() -> dict:
    ok, h, m, err = fetch_basalt_metrics_raw()
    return {
        "host": get_host_spec(),
        "basalt": parse_basalt_stats(ok, h, m, err),
        "gpu": fetch_gpu_stats(),
        "ram": fetch_system_ram(),
        "queue": _queue.snapshot(),
        # เพดานที่เซิร์ฟเวอร์ใช้บังคับจริง (ค่าคงที่ชุดเดียวกับที่ตรวจคำขอ) ให้หน้าเว็บแสดงจากค่านี้ ไม่พิมพ์ตายตัว
        "limits": {
            "rate_chat_per_window": RATE_LIMIT_MAX_CHAT,
            "rate_window_s": int(RATE_LIMIT_WINDOW_S),
            "max_tokens_api": MAX_TOKENS_CAP,
            "max_tokens_chat": MAX_TOKENS_CAP_CHAT,
            "extract_timeout_s": EXTRACT_TIMEOUT_S,
            "presence_penalty": PRESENCE_PENALTY,
        },
        "web_uptime_s": int(time.time() - _WEB_STARTED),
    }


XRAY_CACHE_S = 0.5
_xray_lock = threading.Lock()
_xray_cache: tuple[float, dict] = (0.0, {"ok": False})


def _num(v: object) -> int | float | None:
    return v if isinstance(v, (int, float)) and not isinstance(v, bool) else None


def _nums(src: object, keys: tuple[str, ...]) -> dict:
    src = src if isinstance(src, dict) else {}
    return {k: _num(src.get(k)) for k in keys}


def _build_xray() -> dict:
    """ค่าสดของเครื่องสำหรับโหมดผ่าเครื่อง: คัดเฉพาะตัวเลข ไม่ส่งข้อความ/ที่อยู่/รหัสงานของผู้ใช้คนใด"""
    with urllib.request.urlopen(f"{BASALT_URL}/metrics", timeout=2) as r:
        m = json.loads(r.read().decode("utf-8", errors="replace"))
    with urllib.request.urlopen(f"{BASALT_URL}/slots", timeout=2) as r:
        raw_slots = json.loads(r.read().decode("utf-8", errors="replace"))
    engine, live, emap = m.get("engine") or {}, m.get("live") or {}, m.get("experts_map") or {}
    gpu = ((m.get("hardware") or {}).get("gpus") or [{}])[0]
    slots = []
    for s in raw_slots:
        slots.append({
            "busy": bool(s.get("is_processing")),
            **_nums(s, ("tok_s", "generated", "ttft_s", "drafts_offered", "drafts_accepted")),
            "accept_pos": [_num(v) for v in (s.get("accept_pos") or [])],
            "hit": _nums(s.get("hit"), ("vram", "lookups_s", "ram_s")),
        })
    return {
        "ok": True,
        "engine": {
            **_nums(engine, ("expert_slots", "expert_total", "spec", "max_context")),
            **{k: str(engine.get(k) or "")[:80] for k in ("version", "quant", "kv")},
        },
        "live": {
            "tok_s": _num(live.get("tok_s")),
            "active": _num((live.get("slots") or {}).get("active")),
            "total": _num((live.get("slots") or {}).get("total")),
        },
        "gpu": {
            **_nums(gpu, ("util", "temp", "power", "pcie_rx_mb", "sm_clock")),
            "parts": _nums(gpu.get("vram_parts"), ("experts",)),
        },
        "slots": slots,
        "map": {
            "total": _num(emap.get("total")),
            **{k: [_num(v) for v in (emap.get(k) or [])] for k in ("tier", "routed", "recent")},
        },
    }


def fetch_xray() -> dict:
    """ผู้ชมหลายคนใช้ผลชุดเดียวกัน: ถาม Basalt ไม่เกิน 2 ครั้ง/วินาทีไม่ว่าเปิดดูกี่จอ"""
    global _xray_cache
    with _xray_lock:
        if time.monotonic() - _xray_cache[0] >= XRAY_CACHE_S:
            try:
                data = _build_xray()
            except Exception as e:
                data = {"ok": False, "error": type(e).__name__}
            _xray_cache = (time.monotonic(), data)
        return _xray_cache[1]


def sanitize_messages(raw_messages: object, allow_tools=False) -> tuple[list[dict] | None, str | None]:
    if not isinstance(raw_messages, list) or not raw_messages:
        return None, "messages array is required"
    if len(raw_messages) > MAX_MESSAGES:
        return None, f"จำกัดสูงสุด {MAX_MESSAGES} ข้อความต่อคำขอ"

    clean = []
    text_limit = MAX_API_TEXT_CHARS if allow_tools else MAX_TOTAL_TEXT_CHARS
    total_chars = 0
    total_images = 0

    pending = set()
    for msg in raw_messages:
        if not isinstance(msg, dict):
            return None, "รูปแบบ message ไม่ถูกต้อง"
        role = str(msg.get("role") or "")
        if role not in ALLOWED_ROLES and not (allow_tools and role == "tool"):
            return None, f"ไม่อนุญาต role '{role}'"
        content = msg.get("content")
        extra = {}
        if allow_tools and role == "assistant" and "tool_calls" in msg:
            calls = msg["tool_calls"]
            if not isinstance(calls, list) or not calls or len(calls) > 64:
                return None, "invalid tool_calls"
            for call in calls:
                if not isinstance(call, dict) or call.get("type") != "function":
                    return None, "invalid tool call"
                cid, fn = call.get("id"), call.get("function")
                if not isinstance(cid, str) or not cid or cid in pending or not isinstance(fn, dict) or not isinstance(fn.get("name"), str) or not isinstance(fn.get("arguments"), str):
                    return None, "invalid tool call"
                pending.add(cid)
                total_chars += len(fn["arguments"])
            extra["tool_calls"] = calls
            if content is None:
                content = ""
        if role == "tool":
            cid = msg.get("tool_call_id")
            if not isinstance(cid, str) or cid not in pending or not isinstance(content, str):
                return None, "invalid tool result"
            pending.remove(cid)
            extra["tool_call_id"] = cid
        if isinstance(content, str):
            total_chars += len(content)
            if total_chars > text_limit:
                return None, "ข้อความรวมยาวเกินกำหนด"
            clean.append({"role": role, "content": content, **extra})
        elif isinstance(content, list):
            parts = []
            for p in content:
                if not isinstance(p, dict):
                    return None, "รูปแบบ content part ไม่ถูกต้อง"
                ptype = p.get("type")
                if ptype == "text":
                    txt = p.get("text")
                    if not isinstance(txt, str):
                        return None, "text content ต้องเป็น string"
                    total_chars += len(txt)
                    if total_chars > text_limit:
                        return None, "ข้อความรวมยาวเกินกำหนด"
                    parts.append({"type": "text", "text": txt})
                elif ptype == "image_url":
                    img_obj = p.get("image_url")
                    url = img_obj.get("url") if isinstance(img_obj, dict) else None
                    if not isinstance(url, str) or not DATA_IMAGE_RE.match(url):
                        return None, "ไม่อนุญาต image URL ภายนอกหรือ file:// (รองรับเฉพาะ data:image/*;base64)"
                    total_images += 1
                    if total_images > MAX_IMAGES_PER_REQUEST:
                        return None, f"จำกัดสูงสุด {MAX_IMAGES_PER_REQUEST} รูปภาพต่อคำขอ"
                    parts.append({"type": "image_url", "image_url": {"url": url}})
                else:
                    return None, f"ไม่อนุญาต content type '{ptype}'"
            clean.append({"role": role, "content": parts, **extra})
        else:
            return None, "รูปแบบ content ไม่ถูกต้อง"

    if pending:
        return None, "missing tool result"
    return clean, None


def run_extract_sandbox(payload_bytes: bytes) -> tuple[int, dict]:
    minimal_env = {
        "PYTHONUTF8": "1",
        "PYTHONDONTWRITEBYTECODE": "1",
    }
    if os.name == "nt":
        minimal_env["SYSTEMROOT"] = os.environ.get("SYSTEMROOT", r"C:\Windows")
    try:
        proc = subprocess.run(
            [sys.executable, "-I", WORKER_PATH],
            input=payload_bytes,
            capture_output=True,
            timeout=EXTRACT_TIMEOUT_S,
            env=minimal_env,
            creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0,
        )
    except subprocess.TimeoutExpired:
        return 408, {"ok": False, "error": f"อ่านไฟล์ใช้เวลานานเกิน {EXTRACT_TIMEOUT_S} วินาที (ยกเลิกอัตโนมัติ)"}
    except Exception as e:
        return 500, {"ok": False, "error": f"เรียกตัวแกะไฟล์ไม่สำเร็จ: {e}"}

    out_txt = (proc.stdout or b"").decode("utf-8", errors="replace").strip()
    if out_txt:
        try:
            obj = json.loads(out_txt)
            if obj.get("ok"):
                return 200, obj
            return int(obj.get("status") or 400), {"ok": False, "error": obj.get("error") or "อ่านไฟล์ไม่สำเร็จ"}
        except Exception:
            pass
    err_txt = (proc.stderr or b"").decode("utf-8", errors="replace").strip()[:300]
    return 500, {"ok": False, "error": err_txt or "ตัวแกะไฟล์ทำงานผิดพลาด"}


class PlaygroundHandler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, fmt, *args):
        return

    def _send_security_headers(self, include_csp: bool = False, cors: bool = False):
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("X-Frame-Options", "DENY")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("Permissions-Policy", "camera=(), microphone=(), geolocation=()")
        self.send_header("X-Robots-Tag", "noindex, nofollow")
        if cors:
            self.send_header("Access-Control-Allow-Origin", "*")
            self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
            self.send_header("Access-Control-Allow-Headers", "Content-Type, Authorization")
            self.send_header("Access-Control-Max-Age", "86400")
        if include_csp:
            self.send_header("Content-Security-Policy", PAGE_CSP)

    def _send_json(self, code: int, obj: dict, cors: bool = False):
        if code == 400 and self.path.split("?", 1)[0] == "/v1/chat/completions":
            reason = obj.get("error", "")
            checks = (
                ("ข้อความรวมยาวเกินกำหนด", "message_text_limit"),
                ("จำกัดสูงสุด", "message_or_image_count"),
                ("invalid tool", "tool_validation"),
                ("content", "content_validation"),
                ("role", "role_validation"),
                ("context", "context_limit_or_setting"),
            )
            category = next((label for match, label in checks if match in str(reason)), "other")
            print(f"chat 400: category={category} handler_line={sys._getframe(1).f_lineno} body_bytes={self.headers.get('Content-Length', '').isdigit() and int(self.headers['Content-Length'])}", flush=True)
        data = json.dumps(obj, ensure_ascii=False).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self._send_security_headers(False, cors=cors)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def _read_raw_body(self) -> tuple[bytes | None, str | None]:
        try:
            length = int(self.headers.get("Content-Length", "0"))
        except ValueError:
            return None, "invalid Content-Length"
        if length <= 0 or length > MAX_REQUEST_BYTES:
            return None, f"ขนาดไฟล์/คำขอต้องไม่เกิน {MAX_REQUEST_BYTES // (1024 * 1024)} MB"
        return self.rfile.read(length), None

    def _check_access(self) -> bool:
        ip = self.client_address[0] if self.client_address else ""
        if ip.startswith("::ffff:"):
            ip = ip[7:]
        if ip not in ALLOWED_CLIENTS:
            self._send_json(403, {"error": "forbidden"})
            return False
        return True

    def _client_ip(self) -> str:
        ip = self.client_address[0] if self.client_address else ""
        if ip.startswith("::ffff:"):
            ip = ip[7:]
        if ip in TRUSTED_PROXIES:
            xff = (self.headers.get("X-Forwarded-For") or "").split(",")[0].strip()
            if xff:
                return xff
        return ip

    def _allow_rate(self, buckets: dict[str, list[float]], limit: int) -> bool:
        ip = self._client_ip()
        now = time.monotonic()
        cutoff = now - RATE_LIMIT_WINDOW_S
        with _rate_lock:
            hits = [t for t in buckets.get(ip, []) if t > cutoff]
            if len(hits) >= limit:
                buckets[ip] = hits
                return False
            hits.append(now)
            buckets[ip] = hits
        return True

    def do_OPTIONS(self):
        if not self._check_access():
            return
        path = self.path.split("?", 1)[0]
        if path.startswith("/v1/"):
            self.send_response(204)
            self._send_security_headers(False, cors=True)
            self.send_header("Content-Length", "0")
            self.end_headers()
            return
        self._send_json(404, {"error": "not found"})

    def do_GET(self):
        if not self._check_access():
            return
        path = self.path.split("?", 1)[0]
        if path == "/v1/models":
            try:
                with urllib.request.urlopen(f"{BASALT_URL}/v1/models", timeout=3) as upstream:
                    models = json.load(upstream)
            except (OSError, ValueError):
                self._send_json(503, {"error": {"message": "Model list unavailable", "type": "upstream_error"}}, cors=True)
                return
            self._send_json(200, models, cors=True)
            return

        if path in ("/", "/index.html"):
            try:
                with open(INDEX_PATH, "rb") as f:
                    body = f.read()
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Cache-Control", "no-store")
                self._send_security_headers(True)
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
            except Exception as e:
                self._send_json(500, {"error": str(e)})
            return

        if path == "/api/health":
            self._send_json(200, fetch_basalt_health())
            return

        if path == "/api/gpu":
            self._send_json(200, fetch_gpu_stats())
            return

        if path == "/api/stats":
            self._send_json(200, fetch_all_stats())
            return

        if path == "/api/xray":
            self._send_json(200, fetch_xray())
            return

        self._send_json(404, {"error": "not found"})

    def do_POST(self):
        if not self._check_access():
            return
        path = self.path.split("?", 1)[0]

        if path == "/api/extract":
            if not self._allow_rate(_extract_buckets, RATE_LIMIT_MAX_EXTRACT):
                self._send_json(429, {"ok": False, "error": "อัปโหลดไฟล์ถี่เกินไป (จำกัด 15 ครั้ง/นาทีต่อ IP)"})
                return
            raw_body, err = self._read_raw_body()
            if err:
                self._send_json(400, {"ok": False, "error": err})
                return
            code, res = run_extract_sandbox(raw_body)
            self._send_json(code, res)
            return

        if path not in ("/api/chat", "/v1/chat/completions"):
            self._send_json(404, {"error": "not found"})
            return

        self._handle_chat(is_public_v1=(path == "/v1/chat/completions"))

    def _handle_chat(self, is_public_v1: bool = False):
        cors = is_public_v1
        if not self._allow_rate(_chat_buckets, RATE_LIMIT_MAX_CHAT):
            msg = "ส่งคำสั่งถี่เกินไป (จำกัด 12 ครั้ง/นาทีต่อ IP) กรุณารอสักครู่"
            self._send_json(429, {"error": {"message": msg, "type": "rate_limit_error"} if is_public_v1 else msg}, cors=cors)
            return

        raw_body, err = self._read_raw_body()
        if err:
            self._send_json(400, {"error": err}, cors=cors)
            return

        try:
            req_obj = json.loads(raw_body.decode("utf-8"))
        except Exception as e:
            self._send_json(400, {"error": f"invalid json: {e}"}, cors=cors)
            return

        clean_messages, msg_err = sanitize_messages(req_obj.get("messages"), allow_tools=is_public_v1)
        if msg_err:
            self._send_json(400, {"error": msg_err}, cors=cors)
            return

        tool_options = {}
        if is_public_v1:
            tools = req_obj.get("tools", [])
            if not isinstance(tools, list) or len(tools) > 128 or any(
                not isinstance(t, dict) or t.get("type") != "function" or
                not isinstance(t.get("function"), dict) or
                not isinstance(t["function"].get("name"), str) or
                not t["function"]["name"] or
                not isinstance(t["function"].get("parameters", {}), dict)
                for t in tools
            ):
                self._send_json(400, {"error": "invalid tools"}, cors=cors)
                return
            if tools:
                tool_options["tools"] = tools
            if "tool_choice" in req_obj:
                choice = req_obj["tool_choice"]
                names = {t["function"]["name"] for t in tools}
                named = isinstance(choice, dict) and choice.get("type") == "function" and isinstance(choice.get("function"), dict) and isinstance(choice["function"].get("name"), str) and choice["function"]["name"] in names
                if not named and choice not in ("auto", "none", "required"):
                    self._send_json(400, {"error": "invalid tool_choice"}, cors=cors)
                    return
                if choice == "required" and not tools:
                    self._send_json(400, {"error": "tool_choice requires tools"}, cors=cors)
                    return
                tool_options["tool_choice"] = choice
            if isinstance(req_obj.get("parallel_tool_calls"), bool):
                tool_options["parallel_tool_calls"] = req_obj["parallel_tool_calls"]

        client_ip = self._client_ip()
        ticket, q_err = _queue.enqueue(client_ip)
        if ticket is None:
            self._send_json(429, {"error": {"message": q_err, "type": "queue_full"} if is_public_v1 else q_err}, cors=cors)
            return

        want_stream = bool(req_obj.get("stream", not is_public_v1))
        sse_started = False
        conn = None
        try:
            def start_sse():
                nonlocal sse_started
                if not sse_started:
                    self.send_response(200)
                    self.send_header("Content-Type", "text/event-stream; charset=utf-8")
                    self.send_header("Cache-Control", "no-store")
                    self.send_header("Connection", "close")
                    self.send_header("X-Accel-Buffering", "no")
                    self._send_security_headers(False, cors=cors)
                    self.end_headers()
                    sse_started = True

            def emit_sse(obj: dict) -> bool:
                try:
                    start_sse()
                    line = f"data: {json.dumps(obj, ensure_ascii=False)}\n\n".encode("utf-8")
                    self.wfile.write(line)
                    self.wfile.flush()
                    return True
                except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError, OSError):
                    return False

            on_wait = None
            if not is_public_v1 and want_stream:
                def on_wait(pos: int, waiting_cnt: int) -> bool:
                    return emit_sse({"queue": {"position": pos, "waiting": waiting_cnt, "max_waiting": QUEUE_MAX_WAITING}})

            turn = _queue.wait_turn(ticket, QUEUE_WAIT_TIMEOUT_S, on_wait=on_wait)
            if turn == "cancelled":
                return
            if turn == "timeout":
                tmsg = f"รอคิวนานเกิน {int(QUEUE_WAIT_TIMEOUT_S)} วินาที กรุณาลองใหม่"
                if sse_started:
                    emit_sse({"error": tmsg})
                    try:
                        self.wfile.write(b"data: [DONE]\n\n")
                        self.wfile.flush()
                    except Exception:
                        pass
                else:
                    self._send_json(503, {"error": {"message": tmsg, "type": "queue_timeout"} if is_public_v1 else tmsg}, cors=cors)
                return

            if not is_public_v1 and want_stream and sse_started:
                _, wcnt = _queue.position(ticket)
                if not emit_sse({"queue": {"position": 0, "waiting": wcnt, "max_waiting": QUEUE_MAX_WAITING}}):
                    return

            model_name = DEFAULT_MODEL_ID
            if is_public_v1:
                model_name = req_obj.get("model") or DEFAULT_MODEL_ID
            default_mt = 2048 if is_public_v1 else 4096
            try:
                token_cap = MAX_TOKENS_CAP if is_public_v1 else MAX_TOKENS_CAP_CHAT
                max_tokens = max(1, min(token_cap, int(req_obj.get("max_tokens", default_mt))))
            except Exception:
                max_tokens = default_mt
            try:
                temperature = max(0.0, min(2.0, float(req_obj.get("temperature", 0.2))))
            except Exception:
                temperature = 0.2

            upstream_payload = {
                "model": model_name,
                "messages": clean_messages,
                "max_tokens": max_tokens,
                "temperature": temperature,
                "presence_penalty": PRESENCE_PENALTY,
                "stream": want_stream,
                **tool_options,
            }
            if want_stream:
                upstream_payload["stream_options"] = {"include_usage": True}
            effort = str(req_obj.get("reasoning_effort") or "").strip()
            if effort in ALLOWED_EFFORTS:
                upstream_payload["reasoning_effort"] = effort

            body = json.dumps(upstream_payload, ensure_ascii=False).encode("utf-8")

            conn = http.client.HTTPConnection(BASALT_HOST, BASALT_PORT, timeout=300)
            accept = "text/event-stream" if want_stream else "application/json"
            conn.request(
                "POST",
                "/v1/chat/completions",
                body=body,
                headers={"Content-Type": "application/json", "Accept": accept},
            )
            resp = conn.getresponse()
            if resp.status != 200:
                err_text = resp.read().decode("utf-8", errors="replace")[:500]
                if sse_started:
                    emit_sse({"error": err_text})
                    try:
                        self.wfile.write(b"data: [DONE]\n\n")
                        self.wfile.flush()
                    except Exception:
                        pass
                else:
                    self._send_json(resp.status, {"error": err_text}, cors=cors)
                return

            if not want_stream:
                data = resp.read()
                self.send_response(200)
                self.send_header("Content-Type", "application/json; charset=utf-8")
                self.send_header("Cache-Control", "no-store")
                self._send_security_headers(False, cors=cors)
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)
                return

            start_sse()
            while True:
                line = resp.readline()
                if not line:
                    break
                try:
                    self.wfile.write(line)
                    self.wfile.flush()
                except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError, OSError):
                    break
        except Exception as e:
            try:
                if not want_stream and not sse_started:
                    self._send_json(502, {"error": str(e)}, cors=cors)
                elif sse_started:
                    err_ev = f"data: {json.dumps({'error': str(e)}, ensure_ascii=False)}\n\ndata: [DONE]\n\n"
                    self.wfile.write(err_ev.encode("utf-8"))
                    self.wfile.flush()
                else:
                    err_ev = f"data: {json.dumps({'error': str(e)}, ensure_ascii=False)}\n\ndata: [DONE]\n\n"
                    self.send_response(502)
                    self.send_header("Content-Type", "text/event-stream; charset=utf-8")
                    self.send_header("Cache-Control", "no-store")
                    self._send_security_headers(False, cors=cors)
                    self.end_headers()
                    self.wfile.write(err_ev.encode("utf-8"))
                    self.wfile.flush()
            except Exception:
                pass
        finally:
            if conn:
                try:
                    conn.close()
                except Exception:
                    pass
            _queue.release(ticket)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--host", default="0.0.0.0")
    ap.add_argument("--port", type=int, default=8090)
    args = ap.parse_args()

    srv = ThreadingHTTPServer((args.host, args.port), PlaygroundHandler)
    print(f"Basalt Thai Playground (Sandboxed) listening on http://{args.host}:{args.port}", flush=True)
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        srv.server_close()


if __name__ == "__main__":
    main()
