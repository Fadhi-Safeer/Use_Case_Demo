from fastapi import APIRouter
from fastapi.responses import JSONResponse

from api import state
from api.model_manager import write_state_file

router = APIRouter()


@router.get("/settings/model")
def get_model():
    mm = state.model_manager
    if mm is None:
        return JSONResponse({"active_id": "", "active_label": "", "ready": False, "available": []})
    cfg = mm.active_config() if mm.active_id else {}
    return JSONResponse({
        "active_id":    mm.active_id,
        "active_label": cfg.get("label", ""),
        "ready":        mm.is_ready(),
        "available":    mm.available(),
    })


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
        return JSONResponse({"status": "ready", "active_id": mm.active_id, "active_label": cfg.get("label", "")})
    else:
        cfg = mm.active_config() if mm.active_id else {}
        return JSONResponse({
            "status":       "error",
            "message":      msg,
            "active_id":    mm.active_id,
            "active_label": cfg.get("label", ""),
        })
