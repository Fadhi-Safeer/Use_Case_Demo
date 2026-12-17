import logging
import time

from fastapi import APIRouter
from fastapi.responses import JSONResponse

from api import state

router = APIRouter()


# ── Suppress poll noise ───────────────────────────────────────────────────────

class _SuppressPollingFilter(logging.Filter):
    _PATHS = {"/status", "/history", "/system"}

    def filter(self, record: logging.LogRecord) -> bool:
        msg = record.getMessage()
        return not any(p in msg for p in self._PATHS)


logging.getLogger("uvicorn.access").addFilter(_SuppressPollingFilter())


# ── /status ───────────────────────────────────────────────────────────────────

@router.get("/status")
def status():
    with state.frame_lock:
        camera_ok = state.latest_frame is not None

    idle = None
    if state._consumer_last_complete_ts is not None:
        idle = round(time.monotonic() - state._consumer_last_complete_ts, 1)

    return JSONResponse({
        "camera_ok":                 camera_ok,
        "live_mode":                 state.live_mode_running,
        "active_prompt":             state.active_prompt,
        "active_use_case":           getattr(state, "active_use_case", ""),
        "queue_depth":               state.queue_depth,
        "queue_peak":                state.queue_peak,
        "last_inference_latency_ms": state.last_inference_latency_ms,
        "avg_inference_latency_ms":  state.avg_inference_latency_ms,
        "consumer_idle_seconds":     idle,
        "cancelled_count":           state.cancelled_count,
        "skipped_count":             state.skipped_count,
        "avg_detector_ms":           state.avg_detector_ms,
    })


# ── /history ──────────────────────────────────────────────────────────────────

@router.get("/history")
def history():
    payload = {"jobs": list(state.history)}
    if state.last_session_summary is not None:
        payload["session_summary"] = state.last_session_summary
    return JSONResponse(payload)
