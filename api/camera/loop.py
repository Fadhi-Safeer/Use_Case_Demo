import threading
import time

from api import state
from api.camera import device
from api.config import cfg
from api.utils.imaging import encode_bytes


def _camera_loop():
    with device._cap_lock:
        device._open_camera(device._cameras[device._active_cam_id])
    while True:
        t0 = time.monotonic()
        if state.viewer_count == 0:
            time.sleep(0.1)
            continue
        with device._cap_lock:
            device._cap.grab()               # discard any queued frame
            ret, frame = device._cap.retrieve()
            # frame = cv2.flip(frame, 1)
        if not ret:
            print("[camera] frame grab failed — reconnecting…")
            time.sleep(2)
            with device._cap_lock:
                device._open_camera(device._cameras[device._active_cam_id])
            continue
        if ret:
            jpg = encode_bytes(frame)

            # Build display frame (rate-limited to display_fps_cap)
            fps_cap = max(1, int(cfg("display_fps_cap")))
            display_jpg = None
            if (t0 - state._last_display_encode_ts) >= (1.0 / fps_cap):
                dw = int(cfg("display_max_width"))
                h, w = frame.shape[:2]
                size = (dw, int(dw * h / w)) if dw < w else None
                dq = int(cfg("display_jpeg_quality"))
                display_jpg = encode_bytes(frame, size=size, quality=dq)

            with state.frame_lock:
                state.latest_frame = jpg
                if display_jpg is not None:
                    state.latest_frame_display = display_jpg
                    state._last_display_encode_ts = t0
        elapsed = time.monotonic() - t0
        time.sleep(max(0, 0.033 - elapsed))  # maintain ~30 fps


def start_camera():
    t = threading.Thread(target=_camera_loop, daemon=True)
    t.start()
