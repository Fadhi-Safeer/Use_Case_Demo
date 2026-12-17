"""Crop geometry for the detector → VLM hand-off. All boxes are [x1, y1, x2, y2] in pixels."""

PAD_FRACTION = {"tight": 0.10, "context": 0.50}   # added per side, relative to box size
ASPECT = 16 / 9                                   # VLM input shape (w : w*9/16)
MIN_SIDE = 32


def union(boxes):
    return [min(b[0] for b in boxes), min(b[1] for b in boxes),
            max(b[2] for b in boxes), max(b[3] for b in boxes)]


def pad_box(box, mode: str, frame_wh):
    """Pad by mode, grow to 16:9, keep inside the frame. Returns int [x1,y1,x2,y2]."""
    fw, fh = frame_wh
    frac = PAD_FRACTION.get(mode, PAD_FRACTION["context"])
    x1, y1, x2, y2 = box
    bw, bh = max(x2 - x1, 1.0), max(y2 - y1, 1.0)
    cx, cy = (x1 + x2) / 2, (y1 + y2) / 2
    w, h = bw * (1 + 2 * frac), bh * (1 + 2 * frac)
    w, h = max(w, MIN_SIDE), max(h, MIN_SIDE)

    if w / h < ASPECT:        # too tall → widen
        w = h * ASPECT
    else:                     # too wide → heighten
        h = w / ASPECT

    s = min(1.0, fw / w, fh / h)   # never larger than the frame
    w, h = w * s, h * s

    nx1 = min(max(cx - w / 2, 0), fw - w)
    ny1 = min(max(cy - h / 2, 0), fh - h)
    return [int(round(nx1)), int(round(ny1)), int(round(nx1 + w)), int(round(ny1 + h))]


def crop(img_bgr, box):
    x1, y1, x2, y2 = box
    return img_bgr[y1:y2, x1:x2]
