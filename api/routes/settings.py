import logging

from fastapi import APIRouter
from fastapi.responses import JSONResponse

from api.config import cfg, update_cfg, save_persisted_settings

router = APIRouter()
log = logging.getLogger(__name__)


# ── Validators: each returns the (coerced) value or raises ValueError ─────────

def _int_range(lo, hi):
    def check(v):
        if isinstance(v, bool) or not isinstance(v, (int, float)) or v != int(v):
            raise ValueError("must be an integer")
        v = int(v)
        if not lo <= v <= hi:
            raise ValueError(f"must be {lo}–{hi}")
        return v
    return check


def _float_range(lo, hi):
    def check(v):
        if isinstance(v, bool) or not isinstance(v, (int, float)):
            raise ValueError("must be a number")
        if not lo <= v <= hi:
            raise ValueError(f"must be {lo}–{hi}")
        return float(v)
    return check


def _bool(v):
    if not isinstance(v, bool):
        raise ValueError("must be a boolean")
    return v


def _choice(*options):
    def check(v):
        if v not in options:
            raise ValueError(f"must be one of {list(options)}")
        return v
    return check


def _prompt(v):
    if not isinstance(v, str) or not v.strip():
        raise ValueError("must be a non-empty string")
    if len(v) > 4000:
        raise ValueError("max 4000 chars")
    return v


def _interval(v):
    if isinstance(v, bool) or not isinstance(v, (int, float)) or float(v) not in (2.0, 3.0, 5.0):
        raise ValueError("must be 2, 3 or 5")
    return float(v)


def _coco_list(v):
    from api.detect.coco import COCO_CLASSES
    if not isinstance(v, list) or not v or len(v) > 20:
        raise ValueError("must be a list of 1–20 class names")
    if any(not isinstance(c, str) or c not in COCO_CLASSES for c in v):
        raise ValueError("unknown COCO class name")
    return list(dict.fromkeys(v))


_UCS = ("gear", "weapon", "custom")

# Pipeline keys are validated here (so they persist with everything else) but are written only by
# POST /settings/pipeline, which health-checks the detector first. Generic POST /settings skips them.
_PIPELINE_VALIDATORS = {
    "detector_device":    _choice("cpu", "gpu"),
    "detector_model":     _choice("yolov8n", "yolo26n"),
    "detector_conf":      _float_range(0.10, 0.90),
    "detector_max_boxes": _int_range(0, 10),   # 0 = all
}
for _uc in _UCS:
    _PIPELINE_VALIDATORS[f"pipeline_{_uc}"]         = _choice("vlm_only", "detector_vlm")
    _PIPELINE_VALIDATORS[f"detector_classes_{_uc}"] = _coco_list
    _PIPELINE_VALIDATORS[f"crop_mode_{_uc}"]        = _choice("none", "union", "independent")
    _PIPELINE_VALIDATORS[f"crop_padding_{_uc}"]     = _choice("tight", "context")
PIPELINE_KEYS = set(_PIPELINE_VALIDATORS)

_VALIDATORS = {
    "frame_interval":               _interval,
    "gear_system_prompt":           _prompt,
    "gear_user_prompt":             _prompt,
    "weapon_system_prompt":         _prompt,
    "weapon_user_prompt":           _prompt,
    "custom_system_prompt":         _prompt,
    "display_max_width":            _int_range(160, 1920),
    "display_jpeg_quality":         _int_range(30, 95),
    "display_fps_cap":              _int_range(1, 30),
    "alert_enabled_default_gear":   _bool,
    "alert_enabled_default_weapon": _bool,
    "alert_enabled_default_custom": _bool,
    "alert_on_default_gear":        _choice("yes", "no"),
    "alert_on_default_weapon":      _choice("yes", "no"),
    "alert_on_default_custom":      _choice("yes", "no"),
    "alert_sound_muted":            _bool,
    "alert_consecutive_threshold":  _int_range(2, 20),
    "alert_max_gap_seconds":        _float_range(1.0, 120.0),
}

_VALIDATORS.update(_PIPELINE_VALIDATORS)   # persisted together; see PIPELINE_KEYS note above
ALLOWED_KEYS = set(_VALIDATORS) - PIPELINE_KEYS


def _current_settings():
    return {k: cfg(k) for k in _VALIDATORS if k not in PIPELINE_KEYS}


@router.get("/settings")
def get_settings():
    return JSONResponse(_current_settings())


@router.post("/settings")
async def post_settings(data: dict):
    rejected = {}
    applied = False
    for key, value in data.items():
        if key not in ALLOWED_KEYS:
            continue  # unknown keys (and pipeline keys, see /settings/pipeline) silently ignored
        try:
            update_cfg(key, _VALIDATORS[key](value))
            applied = True
        except ValueError as exc:
            rejected[key] = str(exc)

    if applied:
        try:
            save_persisted_settings(_VALIDATORS)
        except Exception as exc:
            log.warning("could not persist settings: %s", exc)

    payload = _current_settings()
    if rejected:
        payload["rejected"] = rejected
    return JSONResponse(payload)
