import asyncio
import dataclasses
import logging
import time

import cv2
import numpy as np

import api.session as session
from api import state
from api.config import cfg
from api.inference.client import query
from api.detect import crop as dcrop
from api.live.history import (
    _find_history_entry, _insert_history_entry, _now_hms, _record_detector_ms, _record_latency, store_frame,
)
from api.model_params import get_params
from api.utils.imaging import encode_b64, encode_bytes

log = logging.getLogger(__name__)

# ── Queue item ────────────────────────────────────────────────────────────────

@dataclasses.dataclass
class CaptureItem:
    frame_jpg:     bytes   # JPEG bytes (~150KB) from state.latest_frame
    capture_ts:    float   # time.monotonic() at capture moment
    seq_num:       int     # monotonically increasing per session
    session_id:    str     # e.g. "gear-a1b2c3"
    use_case:      str
    prompt:        str
    system_prompt: str
    alert_enabled: bool = True    # whether alerts fire at all
    alert_on_yes:  bool = True    # True = "Yes" triggers alert; False = "No" triggers alert
    # Detector pipeline (snapshotted at /start_live)
    pipeline:      str   = "vlm_only"   # "vlm_only" | "detector_vlm"
    classes:       tuple = ()           # COCO class names that pass the gate
    crop_mode:     str   = "union"      # "none" | "union" | "independent"
    crop_padding:  str   = "context"    # "tight" | "context"
    det_conf:      float = 0.40
    max_boxes:     int   = 0           # 0 = all (capped at MAX_JUDGED_BOXES)

MAX_JUDGED_BOXES = 10   # hard ceiling on VLM-judged boxes per frame (independent mode = one call each)

# Warning tiers (depth threshold, log level, message)
_WARN_TIERS = [
    (20,  logging.INFO,    "inference lagging behind capture"),
    (50,  logging.WARNING, "inference significantly behind, queue growing"),
    (100, logging.ERROR,   "inference severely lagged, investigate"),
]


def _reset_session_stats():
    session.last_warned_tier             = 0
    session.stuck_warning_fired          = False
    session.session_start_ts             = time.monotonic()
    session.total_captured               = 0
    session.total_inferred               = 0
    session.total_skipped                = 0
    state.skipped_count                  = 0
    state.avg_detector_ms                = None
    state._detector_window.clear()
    state.queue_depth             = 0
    state.queue_peak              = 0
    state.cancelled_count         = 0
    state.last_inference_latency_ms = None
    state.avg_inference_latency_ms  = None
    state.consumer_idle_seconds     = None
    state._consumer_last_complete_ts = None
    state._latency_window.clear()


def _check_queue_warnings(queue: asyncio.Queue):
    depth = queue.qsize()
    # Find highest crossed tier
    fired_tier, fired_level, fired_msg = 0, 0, ""
    for threshold, level, msg in _WARN_TIERS:
        if depth >= threshold:
            fired_tier, fired_level, fired_msg = threshold, level, msg
    # Rising edge only
    if fired_tier > session.last_warned_tier:
        log.log(fired_level, f"[queue] depth={depth}: {fired_msg}")
        session.last_warned_tier = fired_tier


# ── Producer coroutine ────────────────────────────────────────────────────────

async def _producer(queue: asyncio.Queue, session_id: str, use_case: str,
                    prompt: str, system_prompt: str, interval: float,
                    alert_enabled: bool = True, alert_on_yes: bool = True,
                    det: dict | None = None):
    seq = 0
    det = det or {}
    next_capture = time.monotonic()

    while state.live_mode_running:
        now = time.monotonic()
        sleep_for = max(0.0, next_capture - now)
        if sleep_for > 0:
            await asyncio.sleep(sleep_for)

        if not state.live_mode_running:
            break

        with state.frame_lock:
            frame = state.latest_frame

        if frame is not None:
            seq += 1
            session.total_captured += 1
            item = CaptureItem(
                frame_jpg=frame,
                capture_ts=time.monotonic(),
                seq_num=seq,
                session_id=session_id,
                use_case=use_case,
                prompt=prompt,
                system_prompt=system_prompt,
                alert_enabled=alert_enabled,
                alert_on_yes=alert_on_yes,
                **det,
            )
            queue.put_nowait(item)
            _insert_history_entry(item)

            state.queue_depth = queue.qsize()
            if state.queue_depth > state.queue_peak:
                state.queue_peak = state.queue_depth
            _check_queue_warnings(queue)

        next_capture += interval   # absolute schedule — no drift


# ── Per-frame processing ──────────────────────────────────────────────────────

def _is_threat(result: str, alert_on_yes: bool) -> bool:
    yes_response = result.strip().lower().startswith("yes")
    return yes_response if alert_on_yes else (not yes_response)


async def _vlm_judge(img, item: CaptureItem):
    """img: JPEG bytes or BGR ndarray. Resizes to the model's image_size (16:9) → (result, is_threat)."""
    w = int(get_params().get("image_size", cfg("max_image_size")))
    h = w * 9 // 16
    frame_jpg = encode_bytes(img, size=(w, h))
    result = await query(frame_jpg, item.prompt, system_prompt=item.system_prompt)
    return result, _is_threat(result, item.alert_on_yes)


async def _process_vlm_only(item: CaptureItem, entry):
    async with state.processing_lock:
        t0 = time.time()
        try:
            thumb_b64  = encode_b64(item.frame_jpg, size=(96, 64), quality=25)
            result, is_threat = await _vlm_judge(item.frame_jpg, item)
            elapsed    = round(time.time() - t0, 1)
            latency_ms = int((time.monotonic() - item.capture_ts) * 1000)
            _record_latency(latency_ms)

            alert_fired = state.alert_manager.update(is_threat) if item.alert_enabled else False

            if entry:
                entry.update({
                    "status":      "done",
                    "result":      result,
                    "elapsed":     elapsed,
                    "latency_ms":  latency_ms,
                    "thumb":       thumb_b64,
                    "timestamp":   _now_hms(),
                    "alert_fired": alert_fired,
                    "is_threat":   is_threat,
                })
        except Exception as exc:
            if entry:
                entry.update({
                    "status":    "error",
                    "result":    str(exc),
                    "elapsed":   round(time.time() - t0, 1),
                    "latency_ms": None,
                    "thumb":     None,
                    "timestamp": _now_hms(),
                })
    session.total_inferred += 1


def _norm(box, fw, fh):
    return [round(box[0] / fw, 4), round(box[1] / fh, 4), round(box[2] / fw, 4), round(box[3] / fh, 4)]


async def _judge_detections(item: CaptureItem, frame_bgr, dets):
    """Run the VLM on the detected targets per item.crop_mode. Caller holds processing_lock.
    Returns (detection_dicts, joined_result, frame_is_threat, vlm_calls, union_box_n)."""
    fh, fw = frame_bgr.shape[:2]
    # Highest confidence first. max_boxes 0 = judge every detection that passed det_conf, bounded by
    # MAX_JUDGED_BOXES so a crowded frame cannot turn into dozens of sequential VLM calls.
    dets = sorted(dets, key=lambda d: d["conf"], reverse=True)
    cap = min(item.max_boxes, MAX_JUDGED_BOXES) if item.max_boxes > 0 else MAX_JUDGED_BOXES
    judged = dets[:cap]
    out = [{"box_n": _norm(d["box"], fw, fh), "label": d["label"], "conf": round(d["conf"], 2),
            "judged": i < cap, "result": None, "is_threat": None}
           for i, d in enumerate(dets)]
    union_box_n = None
    calls = 0

    if item.crop_mode == "independent":
        for i, d in enumerate(judged):
            cbox = dcrop.pad_box(d["box"], item.crop_padding, (fw, fh))
            result, thr = await _vlm_judge(dcrop.crop(frame_bgr, cbox), item)
            out[i].update(result=result, is_threat=thr)
            calls += 1
        joined = "; ".join(f'{o["label"]}: {o["result"]}' for o in out if o["judged"])
    else:
        if item.crop_mode == "union":
            cbox = dcrop.pad_box(dcrop.union([d["box"] for d in judged]), item.crop_padding, (fw, fh))
            img = dcrop.crop(frame_bgr, cbox)
            union_box_n = _norm(cbox, fw, fh)
        else:                                   # "none": detector only gates, VLM sees the full frame
            img = frame_bgr
        result, thr = await _vlm_judge(img, item)
        calls = 1
        for o in out:
            if o["judged"]:
                o.update(result=result, is_threat=thr)
        joined = result

    frame_threat = any(o["is_threat"] for o in out if o["judged"])
    return out, joined, frame_threat, calls, union_box_n


async def _process_detector(item: CaptureItem, entry):
    det = state.detector
    t0 = time.time()
    holding = False
    try:
        if det is None or not det.is_loaded():
            raise RuntimeError("detector not loaded — check Settings → Pipeline")
        frame_bgr = cv2.imdecode(np.frombuffer(item.frame_jpg, np.uint8), cv2.IMREAD_COLOR)
        if frame_bgr is None:
            raise RuntimeError("could not decode captured frame")
        fh, fw = frame_bgr.shape[:2]

        # GPU detector shares the one GPU with the VLM → must hold processing_lock.
        # CPU detector runs lock-free; the lock is taken only for the VLM calls.
        if det.device == "gpu":
            await state.processing_lock.acquire()
            holding = True
        dets, det_ms = await asyncio.to_thread(det.detect, frame_bgr, list(item.classes), item.det_conf)
        _record_detector_ms(det_ms)

        if not dets:
            # Gate closed: no VLM call, alert streak untouched, alarm untouched.
            session.total_skipped += 1
            state.skipped_count = session.total_skipped
            if entry:
                entry.update({
                    "status":      "skipped",
                    "result":      None,
                    "elapsed":     round(time.time() - t0, 2),
                    "detector_ms": round(det_ms, 1),
                    "detections":  [],
                    "vlm_calls":   0,
                    "timestamp":   _now_hms(),
                })
            return

        if not holding:
            await state.processing_lock.acquire()
            holding = True

        detections, joined, is_threat, calls, union_box_n = await _judge_detections(item, frame_bgr, dets)
        elapsed    = round(time.time() - t0, 1)
        latency_ms = int((time.monotonic() - item.capture_ts) * 1000)
        _record_latency(latency_ms)
        alert_fired = state.alert_manager.update(is_threat) if item.alert_enabled else False

        if entry:
            small = encode_bytes(frame_bgr, size=(480, max(1, int(480 * fh / fw))), quality=70)
            store_frame(entry["id"], small)
            entry.update({
                "status":      "done",
                "result":      joined,
                "elapsed":     elapsed,
                "latency_ms":  latency_ms,
                "thumb":       None,
                "timestamp":   _now_hms(),
                "alert_fired": alert_fired,
                "is_threat":   is_threat,
                "detections":  detections,
                "union_box_n": union_box_n,
                "detector_ms": round(det_ms, 1),
                "vlm_calls":   calls,
                "has_frame":   True,
            })
        session.total_inferred += 1
    except Exception as exc:
        log.exception("detector pipeline failed")
        if entry:
            entry.update({
                "status":    "error",
                "result":    str(exc),
                "elapsed":   round(time.time() - t0, 1),
                "latency_ms": None,
                "thumb":     None,
                "timestamp": _now_hms(),
            })
        session.total_inferred += 1
    finally:
        if holding:
            state.processing_lock.release()


# ── Consumer coroutine ────────────────────────────────────────────────────────

async def _consumer(queue: asyncio.Queue):

    while True:
        try:
            item = await asyncio.wait_for(queue.get(), timeout=1.0)
        except asyncio.TimeoutError:
            state.queue_depth = queue.qsize()
            if not state.live_mode_running and queue.empty():
                break
            # Update idle seconds
            if state._consumer_last_complete_ts is not None:
                idle = time.monotonic() - state._consumer_last_complete_ts
                state.consumer_idle_seconds = round(idle, 1)
                # Stuck detection (rising edge)
                if idle > 30 and not queue.empty() and not session.stuck_warning_fired:
                    log.error(
                        f"[queue] inference appears stuck, last completed {idle:.0f}s ago, "
                        f"queue depth={queue.qsize()}"
                    )
                    session.stuck_warning_fired = True
            continue

        # Got an item — run inference
        session.stuck_warning_fired = False
        state.queue_depth = queue.qsize()

        entry = _find_history_entry(item.session_id, item.seq_num)
        if entry:
            entry["status"]    = "processing"
            entry["timestamp"] = _now_hms()

        if item.pipeline == "detector_vlm":
            await _process_detector(item, entry)
        else:
            await _process_vlm_only(item, entry)

        state._consumer_last_complete_ts = time.monotonic()
        state.consumer_idle_seconds      = 0.0
        state.queue_depth                = queue.qsize()


# ── Shutdown sequence ─────────────────────────────────────────────────────────

async def _shutdown_session(session_id: str):

    # Step 2: wait for producer to exit (exits at next cadence tick)
    if session.producer_task and not session.producer_task.done():
        try:
            await asyncio.wait_for(
                asyncio.shield(session.producer_task),
                timeout=float(cfg("frame_interval")) + 2.0,
            )
        except asyncio.TimeoutError:
            session.producer_task.cancel()
            try:
                await session.producer_task
            except asyncio.CancelledError:
                pass

    # Step 3: flush remaining queue — mark each item as "cancelled"
    queue = session.inference_queue
    cancelled = 0
    if queue is not None:
        while not queue.empty():
            try:
                item = queue.get_nowait()
            except asyncio.QueueEmpty:
                break
            entry = _find_history_entry(item.session_id, item.seq_num)
            if entry:
                entry.update({
                    "status":      "cancelled",
                    "timestamp":   _now_hms(),
                })
            else:
                _insert_history_entry(item, status="cancelled")
            cancelled += 1

    state.cancelled_count = cancelled
    state.queue_depth     = 0

    # Step 4: wait for consumer to finish in-flight inference then exit
    if session.consumer_task and not session.consumer_task.done():
        try:
            await asyncio.wait_for(
                asyncio.shield(session.consumer_task),
                timeout=35.0,   # one INFERENCE_TIMEOUT (30s) + 5s buffer
            )
        except asyncio.TimeoutError:
            session.consumer_task.cancel()
            try:
                await session.consumer_task
            except asyncio.CancelledError:
                pass

    # Clear alert streak so it never carries into the next session
    state.alert_manager.reset()

    # Step 5: emit session summary
    duration = round(time.monotonic() - session.session_start_ts, 1)
    summary  = {
        "session_id":               session_id,
        "total_captured":           session.total_captured,
        "total_inferred":           session.total_inferred,
        "total_skipped":            session.total_skipped,
        "avg_detector_ms":          state.avg_detector_ms,
        "total_cancelled":          cancelled,
        "peak_queue_depth":         state.queue_peak,
        "avg_inference_latency_ms": state.avg_inference_latency_ms,
        "duration_seconds":         duration,
    }
    state.last_session_summary = summary
    log.info(f"[session] ended: {summary}")

    session.producer_task = None
    session.consumer_task = None
