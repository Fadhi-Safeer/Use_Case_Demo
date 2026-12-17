from fastapi import APIRouter
from fastapi.responses import JSONResponse

from api import state
from api.inference.manager import runtime_of, write_state_file
from api.model_params import allowed_keys, get_params, reset_params, set_params
from api.routes._envelope import active_envelope, switch_result

router = APIRouter()


@router.get("/settings/model")
def get_model():
    mm = state.model_manager
    if mm is None:
        return JSONResponse({"active_id": "", "active_label": "", "ready": False, "available": []})
    cfg = mm.active_config() if mm.active_id else {}
    return JSONResponse(active_envelope(
        mm.active_id, cfg.get("label", ""), mm.available(), ready=mm.is_ready(),
    ))


@router.post("/settings/model")
async def post_model(data: dict):
    mm = state.model_manager
    if mm is None:
        return JSONResponse({"status": "error", "message": "Model manager not initialised"}, status_code=503)

    if state.live_mode_running:
        return JSONResponse({"error": "stop live session first"}, status_code=409)

    new_id = (data.get("model_id") or "").strip()
    if not new_id:
        return JSONResponse({"error": "model_id required"}, status_code=400)

    ok, msg = await mm.switch(new_id)
    if ok:
        write_state_file(mm.active_id)
        cfg = mm.active_config()
        return JSONResponse(switch_result(True, mm.active_id, active_label=cfg.get("label", "")))
    else:
        cfg = mm.active_config() if mm.active_id else {}
        return JSONResponse(switch_result(False, mm.active_id, msg, active_label=cfg.get("label", "")))


@router.get("/settings/model-params")
def get_model_params(model_id: str = ""):
    mm = state.model_manager
    if mm is None:
        return JSONResponse({"runtime": "gguf", "params": {}, "allowed_keys": []})
    mid = model_id or mm.active_id
    if mid not in mm.catalog:
        return JSONResponse({"error": f"unknown model_id {mid!r}"}, status_code=400)
    runtime = runtime_of(mm.catalog, mid)
    return JSONResponse({
        "model_id":     mid,
        "runtime":      runtime,
        "params":       get_params(mid),
        "allowed_keys": sorted(allowed_keys(mid)),
    })


@router.post("/settings/model-params")
async def post_model_params(data: dict):
    mm = state.model_manager
    if mm is None:
        return JSONResponse({"status": "error", "message": "Model manager not initialised"}, status_code=503)

    if state.live_mode_running:
        return JSONResponse({"error": "stop live session first"}, status_code=409)

    model_id = (data.get("model_id") or "").strip() or mm.active_id
    if model_id not in mm.catalog:
        return JSONResponse({"status": "error", "message": f"unknown model_id {model_id!r}"}, status_code=400)

    try:
        if data.get("reset"):
            merged = reset_params(model_id)
        else:
            merged = set_params(model_id, data.get("params") or {})
    except ValueError as exc:
        return JSONResponse({"status": "error", "message": str(exc)}, status_code=400)

    return JSONResponse({"status": "ok", "model_id": model_id, "params": merged})
