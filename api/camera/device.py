import os
import threading
from pathlib import Path

import cv2

from api.utils import catalog as catalog_utils

_REPO_ROOT = Path(__file__).parent.parent.parent
_CAMERAS_JSON = _REPO_ROOT / "cameras.json"
_CAM_STATE_FILE = _REPO_ROOT / "state" / "active_camera.json"

_cap_lock = threading.Lock()
_cap = None


# ── Catalog / state helpers ─────────────────────────────────────────────────

def _load_cam_catalog() -> dict:
    return catalog_utils.load_catalog(_CAMERAS_JSON)


def _read_cam_state(catalog: dict) -> str:
    fallback = "usb_c922" if "usb_c922" in catalog else next(iter(catalog))
    cid = catalog_utils.read_state_file(_CAM_STATE_FILE, catalog, fallback)
    if cid == fallback:
        _write_cam_state(fallback)
    return cid


def _write_cam_state(cam_id: str) -> None:
    catalog_utils.write_state_file(_CAM_STATE_FILE, cam_id)


_cameras = _load_cam_catalog()
_active_cam_id = _read_cam_state(_cameras)


# ── Public helpers for routes ───────────────────────────────────────────────

def active_camera_id() -> str:
    return _active_cam_id


def active_camera_label() -> str:
    return _cameras.get(_active_cam_id, {}).get("label", "")


def active_camera_type() -> str:
    return _cameras.get(_active_cam_id, {}).get("type", "")


def available_cameras() -> list[dict]:
    return catalog_utils.available(_cameras, extra_fields=("type",))


# ── Camera open / switch ────────────────────────────────────────────────────

def _open_camera(cfg_entry: dict) -> bool:
    global _cap
    if cfg_entry.get("type") == "usb":
        cap = cv2.VideoCapture(cfg_entry["device"])
        cap.set(cv2.CAP_PROP_FOURCC, cv2.VideoWriter_fourcc(*cfg_entry["fourcc"]))
        cap.set(cv2.CAP_PROP_FRAME_WIDTH, cfg_entry["width"])
        cap.set(cv2.CAP_PROP_FRAME_HEIGHT, cfg_entry["height"])
        cap.set(cv2.CAP_PROP_FPS, cfg_entry["fps"])
        cap.set(cv2.CAP_PROP_BUFFERSIZE, 1)
    else:  # rtsp — byte-identical to original behavior
        os.environ["OPENCV_FFMPEG_CAPTURE_OPTIONS"] = "rtsp_transport;tcp"
        cap = cv2.VideoCapture(cfg_entry["url"])
        cap.set(cv2.CAP_PROP_BUFFERSIZE, 1)  # prevent stale-frame buildup
    _cap = cap
    return _cap.isOpened()


def probe_camera(cam_id: str) -> bool:
    """Open a throwaway capture for cam_id and check it opens. Does not touch
    the active _cap/_cap_lock — safe to call while the live feed is running."""
    cfg_entry = _cameras.get(cam_id)
    if not cfg_entry:
        return False
    try:
        if cfg_entry.get("type") == "usb":
            cap = cv2.VideoCapture(cfg_entry["device"])
            cap.set(cv2.CAP_PROP_FOURCC, cv2.VideoWriter_fourcc(*cfg_entry["fourcc"]))
            cap.set(cv2.CAP_PROP_FRAME_WIDTH, cfg_entry["width"])
            cap.set(cv2.CAP_PROP_FRAME_HEIGHT, cfg_entry["height"])
            cap.set(cv2.CAP_PROP_FPS, cfg_entry["fps"])
        else:  # rtsp
            os.environ["OPENCV_FFMPEG_CAPTURE_OPTIONS"] = "rtsp_transport;tcp"
            cap = cv2.VideoCapture(cfg_entry["url"])
        cap.set(cv2.CAP_PROP_BUFFERSIZE, 1)
        ok = cap.isOpened()
        cap.release()
        return ok
    except Exception:
        return False


def switch_camera(new_id: str) -> tuple[bool, str | None]:
    global _active_cam_id, _cap

    if new_id not in _cameras:
        return False, f"unknown camera id: {new_id}"

    with _cap_lock:
        previous_id = _active_cam_id

        if _cap is not None:
            _cap.release()

        if _open_camera(_cameras[new_id]):
            _active_cam_id = new_id
            _write_cam_state(new_id)
            return True, None

        # rollback
        if _cap is not None:
            _cap.release()
        if _open_camera(_cameras[previous_id]):
            return False, f"failed to open {new_id}, reverted to {previous_id}"

        return False, f"failed to open {new_id} and failed to revert to {previous_id} — camera offline"
