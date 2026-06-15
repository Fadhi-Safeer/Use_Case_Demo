from fastapi import APIRouter
from fastapi.responses import JSONResponse

from api import state
from api.inference.manager import write_state_file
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
