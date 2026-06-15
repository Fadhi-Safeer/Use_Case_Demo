import asyncio
import uuid

from fastapi import APIRouter
from fastapi.responses import JSONResponse

import api.session as session
from api import state
from api.config import cfg, _USE_CASES
from api.live.pipeline import (
    _producer, _consumer, _shutdown_session,
    _reset_session_stats,
)

router = APIRouter()


# ── /start_live ───────────────────────────────────────────────────────────────

@router.post("/start_live")
async def start_live(data: dict):
    use_case = (data.get("use_case") or "custom").lower()
    if use_case not in _USE_CASES:
        use_case = "custom"

    uc = _USE_CASES[use_case]
    system_prompt = cfg(uc["system_key"])

    if uc["fixed_user"]:
        prompt = cfg(uc["user_key"])
    else:
        prompt = (data.get("prompt") or "").strip()
        if not prompt:
            return JSONResponse({"error": "No prompt provided"}, status_code=400)

    interval = float(data.get("interval_seconds") or cfg("frame_interval"))
    if interval not in (2.0, 3.0, 5.0):
        interval = float(cfg("frame_interval"))

    alert_enabled = bool(data.get("alert_enabled", True))
    alert_on_yes  = bool(data.get("alert_on_yes", True))

    if state.live_mode_running:
        return JSONResponse({"error": "Live mode already running"}, status_code=409)

    session_id                 = f"{use_case}-" + str(uuid.uuid4())[:6]
    session.current_session_id = session_id
    session.current_use_case   = use_case

    state.live_mode_running = True
    state.active_prompt     = prompt
    state.active_use_case   = use_case

    _reset_session_stats()

    session.inference_queue = asyncio.Queue()
    session.producer_task   = asyncio.create_task(
        _producer(session.inference_queue, session_id, use_case, prompt, system_prompt, interval,
                  alert_enabled=alert_enabled, alert_on_yes=alert_on_yes)
    )
    session.consumer_task   = asyncio.create_task(
        _consumer(session.inference_queue)
    )

    return JSONResponse({
        "job_id":    session_id,   # frontend stores as liveSessionId
        "use_case":  use_case,
        "status":    "started",
        "interval":  interval,
        "prompt":    prompt,
    })


# ── /stop_live ────────────────────────────────────────────────────────────────

@router.post("/stop_live")
async def stop_live():
    if not state.live_mode_running:
        return JSONResponse({"status": "stopped"})

    # Step 1: signal producer (immediate)
    state.live_mode_running = False
    state.active_prompt     = ""
    state.active_use_case   = ""

    # Background cleanup — UI does not block on this
    asyncio.create_task(_shutdown_session(session.current_session_id))
    return JSONResponse({"status": "stopping"})
