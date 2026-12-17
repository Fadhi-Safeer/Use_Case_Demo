"""YOLOv8 pre/post-processing shared by the CPU and GPU backends (numpy + cv2 only)."""
import cv2
import numpy as np

INPUT_SIZE = 640


def letterbox(img_bgr, size: int = INPUT_SIZE):
    """BGR frame → (blob 1x3xSxS float32 RGB 0-1, scale, (pad_x, pad_y))."""
    h, w = img_bgr.shape[:2]
    scale = min(size / w, size / h)
    nw, nh = int(round(w * scale)), int(round(h * scale))
    resized = cv2.resize(img_bgr, (nw, nh), interpolation=cv2.INTER_LINEAR)
    canvas = np.full((size, size, 3), 114, np.uint8)
    px, py = (size - nw) // 2, (size - nh) // 2
    canvas[py:py + nh, px:px + nw] = resized
    blob = cv2.dnn.blobFromImage(canvas, 1 / 255.0, (size, size), swapRB=True)
    return np.ascontiguousarray(blob, dtype=np.float32), scale, (px, py)


def decode(out, conf, class_ids, scale, pad, frame_wh, iou: float = 0.45):
    """Raw yolov8 output (1, 4+80, N) → [{box:[x1,y1,x2,y2] px, cls:int, conf:float}].
    Only the classes in class_ids are considered."""
    if not class_ids:
        return []
    preds = np.asarray(out).reshape(out.shape[-2], out.shape[-1]).T      # (N, 84)
    ids = np.asarray(sorted(set(class_ids)), dtype=np.int64)
    sel = preds[:, 4 + ids]                                              # (N, K)
    best = sel.argmax(axis=1)
    scores = sel[np.arange(sel.shape[0]), best]
    keep = scores >= conf
    if not keep.any():
        return []
    preds, scores, best = preds[keep], scores[keep], best[keep]
    cls = ids[best]

    fw, fh = frame_wh
    px, py = pad
    cx, cy, bw, bh = preds[:, 0], preds[:, 1], preds[:, 2], preds[:, 3]
    x1 = np.clip((cx - bw / 2 - px) / scale, 0, fw)
    y1 = np.clip((cy - bh / 2 - py) / scale, 0, fh)
    x2 = np.clip((cx + bw / 2 - px) / scale, 0, fw)
    y2 = np.clip((cy + bh / 2 - py) / scale, 0, fh)

    rects = [[float(a), float(b), float(c - a), float(d - b)] for a, b, c, d in zip(x1, y1, x2, y2)]
    idx = cv2.dnn.NMSBoxes(rects, scores.astype(float).tolist(), conf, iou)
    dets = []
    for i in np.array(idx).reshape(-1):
        if rects[i][2] < 2 or rects[i][3] < 2:
            continue
        dets.append({
            "box":  [float(x1[i]), float(y1[i]), float(x2[i]), float(y2[i])],
            "cls":  int(cls[i]),
            "conf": float(scores[i]),
        })
    dets.sort(key=lambda d: (d["box"][2] - d["box"][0]) * (d["box"][3] - d["box"][1]), reverse=True)
    return dets

