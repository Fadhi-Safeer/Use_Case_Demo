from fastapi import APIRouter
from fastapi.responses import JSONResponse

from api.config import cfg, update_cfg

router = APIRouter()

ALLOWED_KEYS = {
    "num_predict",
    "max_image_size",
    "frame_interval",
    "gear_system_prompt",
    "gear_user_prompt",
    "weapon_system_prompt",
    "weapon_user_prompt",
    "custom_system_prompt",
    "display_max_width",
    "display_jpeg_quality",
    "display_fps_cap",
    "alert_enabled_default_gear",
    "alert_enabled_default_weapon",
    "alert_enabled_default_custom",
    "alert_on_default_gear",
    "alert_on_default_weapon",
    "alert_on_default_custom",
    "alert_sound_muted",
}


def _current_settings():
    return {
        "num_predict":           cfg("num_predict"),
        "max_image_size":        cfg("max_image_size"),
        "frame_interval":        cfg("frame_interval"),
        "gear_system_prompt":    cfg("gear_system_prompt"),
        "gear_user_prompt":      cfg("gear_user_prompt"),
        "weapon_system_prompt":  cfg("weapon_system_prompt"),
        "weapon_user_prompt":    cfg("weapon_user_prompt"),
        "custom_system_prompt":  cfg("custom_system_prompt"),
        "display_max_width":     cfg("display_max_width"),
        "display_jpeg_quality":  cfg("display_jpeg_quality"),
        "display_fps_cap":       cfg("display_fps_cap"),
        "alert_enabled_default_gear":   cfg("alert_enabled_default_gear"),
        "alert_enabled_default_weapon": cfg("alert_enabled_default_weapon"),
        "alert_enabled_default_custom": cfg("alert_enabled_default_custom"),
        "alert_on_default_gear":        cfg("alert_on_default_gear"),
        "alert_on_default_weapon":      cfg("alert_on_default_weapon"),
        "alert_on_default_custom":      cfg("alert_on_default_custom"),
        "alert_sound_muted":            cfg("alert_sound_muted"),
    }


@router.get("/settings")
def get_settings():
    return JSONResponse(_current_settings())


@router.post("/settings")
async def post_settings(data: dict):
    for key, value in data.items():
        if key in ALLOWED_KEYS:
            update_cfg(key, value)
    return JSONResponse(_current_settings())
