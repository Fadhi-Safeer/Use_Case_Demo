import asyncio

from fastapi import APIRouter
from fastapi.responses import JSONResponse

from api import camera
from api.routes._envelope import active_envelope, switch_result

router = APIRouter()


@router.get("/settings/camera")
def get_camera():
    return JSONResponse(active_envelope(
        camera.active_camera_id(), camera.active_camera_label(), camera.available_cameras(),
        active_type=camera.active_camera_type(),
    ))


@router.get("/settings/camera/healthcheck")
async def camera_healthcheck(camera_id: str):
    try:
        ok = await asyncio.wait_for(
            asyncio.get_event_loop().run_in_executor(None, camera.probe_camera, camera_id),
            timeout=5.0,
        )
    except Exception:
        ok = False
    return JSONResponse({"accessible": bool(ok)})


@router.post("/settings/camera")
async def post_camera(data: dict):
    new_id = (data.get("camera_id") or "").strip()
    if not new_id:
        return JSONResponse({"error": "camera_id required"}, status_code=400)

    ok, msg = await asyncio.get_event_loop().run_in_executor(None, camera.switch_camera, new_id)
    if ok:
        return JSONResponse(switch_result(True, camera.active_camera_id()))
    else:
        return JSONResponse(switch_result(False, camera.active_camera_id(), msg))
