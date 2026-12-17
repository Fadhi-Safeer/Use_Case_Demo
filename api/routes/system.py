"""GET /system — read-only Jetson/app diagnostics.

Reads /proc and /sys only: no subprocess, no GPU call, no locks. Every reader
degrades to null on failure so the endpoint can never break the app.
"""
import glob
import socket
import time

from fastapi import APIRouter
from fastapi.responses import JSONResponse

from api import camera, state

router = APIRouter()

_APP_START = time.monotonic()


def _safe(fn):
    try:
        return fn()
    except Exception:
        return None


def _meminfo() -> dict:
    kb = {}
    with open("/proc/meminfo") as f:
        for line in f:
            name, _, rest = line.partition(":")
            kb[name] = int(rest.split()[0])
    return {
        "mem": {
            "total_mb":     kb["MemTotal"] // 1024,
            "available_mb": kb["MemAvailable"] // 1024,
        },
        "swap_used_mb": (kb["SwapTotal"] - kb["SwapFree"]) // 1024,
    }


def _temps() -> dict:
    out = {}
    for zone in sorted(glob.glob("/sys/devices/virtual/thermal/thermal_zone*")):
        try:
            name = open(f"{zone}/type").read().strip()
            out[name] = round(int(open(f"{zone}/temp").read().strip()) / 1000, 1)
        except Exception:
            continue
    return out


def _gpu_load():
    return int(open("/sys/devices/platform/gpu.0/load").read().strip()) / 10


def _ip() -> str:
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        s.connect(("10.255.255.255", 1))  # UDP connect sends no packet
        return s.getsockname()[0]
    finally:
        s.close()


def _model() -> dict:
    mm = state.model_manager
    if mm is None:
        return {"active_id": None, "active_label": None, "ready": False}
    return {
        "active_id":    mm.active_id,
        "active_label": mm.active_config().get("label", mm.active_id),
        "ready":        bool(mm.is_ready()),
    }


@router.get("/system")
def system():
    with state.frame_lock:
        camera_ok = state.latest_frame is not None

    mem = _safe(_meminfo) or {}
    return JSONResponse({
        "ip":           _safe(_ip),
        "app_uptime_s": int(time.monotonic() - _APP_START),
        "mem":          mem.get("mem"),
        "swap_used_mb": mem.get("swap_used_mb"),
        "temps":        _safe(_temps) or {},
        "gpu_load_pct": _safe(_gpu_load),
        "model":        _safe(_model),
        "camera":       {"active_id": _safe(camera.active_camera_id), "ok": camera_ok},
        "live": {
            "running":         state.live_mode_running,
            "queue_depth":     state.queue_depth,
            "queue_peak":      state.queue_peak,
            "avg_latency_ms":  state.avg_inference_latency_ms,
            "last_latency_ms": state.last_inference_latency_ms,
            "cancelled_count": state.cancelled_count,
        },
        "detector":     state.detector.status() if state.detector else None,
        "history_len":  len(state.history),
    })
