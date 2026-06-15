import base64

import cv2
import numpy as np


def encode_bytes(frame_or_bytes, size=None, quality=80):
    """Return JPEG bytes. Accepts a numpy frame or raw bytes."""
    if isinstance(frame_or_bytes, (bytes, bytearray)):
        arr = cv2.imdecode(np.frombuffer(frame_or_bytes, np.uint8), cv2.IMREAD_COLOR)
    else:
        arr = frame_or_bytes
    if size:
        arr = cv2.resize(arr, size)
    _, buf = cv2.imencode(".jpg", arr, [cv2.IMWRITE_JPEG_QUALITY, quality])
    return buf.tobytes()


def encode_b64(frame_bytes, size=None, quality=80):
    """Return base64-encoded JPEG string."""
    jpg = encode_bytes(frame_bytes, size=size, quality=quality)
    return base64.b64encode(jpg).decode("utf-8")
