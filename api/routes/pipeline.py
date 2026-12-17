"""Detector pipeline settings: GET/POST /settings/pipeline, POST /settings/pipeline/healthcheck,
and GET /history/frame/{id} (full-frame JPEG for detector-mode result cards).

Pipeline keys are only ever written here, after a detector health check (generic /settings skips them).
"""
import asyncio
import logging

from fastapi import APIRouter
from fastapi.responses import JSONResponse, Response

from api import state
from api.config import cfg, save_persisted_settings, update_cfg
from api.detect.coco import COCO_CLASSES
from api.detect.manager import DETECTOR_MODELS
from api.routes.settings import _PIPELINE_VALIDATORS, _VALIDATORS

router = APIRouter()
log = logging.getLogger(__name__)

_LOCK_TIMEOUT = 35.0   # one INFERENCE_TIMEOUT (30 s) + buffer
_UCS = ("gear", "weapon", "custom")


def _pipeline_settings() -> dict:
    return {k: cfg(k) for k in _PIPELINE_VALIDATORS}


def _uses_detector(settings: dict) -> bool:
    return any(settings[f"pipeline_{uc}"] == "detector_vlm" for uc in _UCS)


def _latest_frame():
    with state.frame_lock:
        return state.latest_frame


async def _with_gpu_lock(device: str, fn):
    """Run blocking fn in a thread; a GPU detector must hold processing_lock (one GPU call at a time)."""
    if device != "gpu":
        return await asyncio.to_thread(fn)
    try:
        await asyncio.wait_for(state.processing_lock.acquire(), timeout=_LOCK_TIMEOUT)
    except asyncio.TimeoutError:
        raise RuntimeError("GPU busy (a VLM inference is still running) — try again")
    try:
        return await asyncio.to_thread(fn)
    finally:
        state.processing_lock.release()


async def _healthcheck(device: str, model: str) -> dict:
    frame = _latest_frame()
    try:
        return await _with_gpu_lock(device, lambda: state.detector.healthcheck(device, model, frame))
    except Exception as exc:
        return {"ok": False, "device": device, "model": model, "latency_ms": None,
                "detections": None, "frame_used": frame is not None, "error": str(exc)}


async def _load(device: str, model: str):
    await _with_gpu_lock(device, lambda: state.detector.load(device, model))


async def _restore_previous():
    """After a failed check the detector may have been unloaded — reload what the saved settings want."""
    cur = _pipeline_settings()
    try:
        if _uses_detector(cur):
            await _load(cur["detector_device"], cur["detector_model"])
        else:
            state.detector.unload()
    except Exception as exc:
        log.warning("could not restore detector after failed check: %s", exc)


@router.get("/settings/pipeline")
def get_pipeline():
    return JSONResponse({
        "settings": _pipeline_settings(),
        "classes":  COCO_CLASSES,
        "models":   [{"id": k, "label": v["label"]} for k, v in DETECTOR_MODELS.items()],
        "detector": state.detector.status() if state.detector else None,
        "live":     state.live_mode_running,
    })


@router.post("/settings/pipeline/healthcheck")
async def pipeline_healthcheck(data: dict):
    device = data.get("detector_device") or cfg("detector_device")
    model  = data.get("detector_model") or cfg("detector_model")
    if device not in ("cpu", "gpu") or model not in DETECTOR_MODELS:
        return JSONResponse({"error": "invalid detector_device / detector_model"}, status_code=400)
    if state.live_mode_running:
        return JSONResponse({"error": "Stop the live session first"}, status_code=409)
    health = await _healthcheck(device, model)
    await _restore_previous()
    return JSONResponse(health)


@router.post("/settings/pipeline")
async def post_pipeline(data: dict):
    if state.live_mode_running:
        return JSONResponse({"status": "error", "message": "Stop the live session first"}, status_code=409)

    candidate, rejected = _pipeline_settings(), {}
    for key, value in data.items():
        if key not in _PIPELINE_VALIDATORS:
            continue
        try:
            candidate[key] = _PIPELINE_VALIDATORS[key](value)
        except ValueError as exc:
            rejected[key] = str(exc)
    if rejected:
        return JSONResponse({"status": "error", "message": "invalid values", "rejected": rejected},
                            status_code=400)

    health = None
    if _uses_detector(candidate):
        health = await _healthcheck(candidate["detector_device"], candidate["detector_model"])
        if not health["ok"]:
            await _restore_previous()
            return JSONResponse({"status": "error", "health": health,
                                 "message": f'Detector check failed: {health["error"]}'})
        try:
            await _load(candidate["detector_device"], candidate["detector_model"])
        except Exception as exc:
            await _restore_previous()
            return JSONResponse({"status": "error", "health": health,
                                 "message": f"Detector load failed: {exc}"})
    else:
        state.detector.unload()

    for key, value in candidate.items():
        update_cfg(key, value)
    try:
        save_persisted_settings(_VALIDATORS)
    except Exception as exc:
        log.warning("could not persist settings: %s", exc)

    return JSONResponse({"status": "ready", "settings": _pipeline_settings(), "health": health,
                         "detector": state.detector.status()})


@router.get("/history/frame/{entry_id}")
def history_frame(entry_id: str):
    jpg = state.frame_store.get(entry_id)
    if jpg is None:
        return Response(status_code=404)
    return Response(jpg, media_type="image/jpeg", headers={"Cache-Control": "max-age=3600"})
