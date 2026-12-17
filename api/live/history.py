from datetime import datetime

from api import state


def _now_hms() -> str:
    return datetime.now().strftime("%H:%M:%S")


def _make_history_entry(item, status: str = "queued") -> dict:
    return {
        "id":          f"{item.session_id}-{item.seq_num}",
        "session_id":  item.session_id,
        "use_case":    item.use_case,
        "status":      status,
        "prompt":      item.prompt,
        "result":      None,
        "elapsed":     None,
        "latency_ms":  None,
        "thumb":       None,
        "timestamp":   _now_hms(),
        "alert_fired": False,
        "is_threat":   False,
        "seq_num":     item.seq_num,
        "pipeline":    getattr(item, "pipeline", "vlm_only"),
        # detector pipeline extras (None/False for vlm_only entries)
        "detections":  None,
        "union_box_n": None,
        "detector_ms": None,
        "vlm_calls":   None,
        "has_frame":   False,
    }


def _insert_history_entry(item, status: str = "queued"):
    state.history.insert(0, _make_history_entry(item, status))
    if len(state.history) > state.HISTORY_MAX:
        dropped = state.history.pop()
        state.frame_store.pop(dropped["id"], None)


def store_frame(entry_id: str, jpg: bytes) -> None:
    state.frame_store[entry_id] = jpg
    while len(state.frame_store) > state.HISTORY_MAX:
        state.frame_store.popitem(last=False)


def _record_detector_ms(ms: float):
    state._detector_window.append(ms)
    state.avg_detector_ms = round(sum(state._detector_window) / len(state._detector_window), 1)


def _find_history_entry(session_id: str, seq_num: int):
    entry_id = f"{session_id}-{seq_num}"
    return next((j for j in state.history if j["id"] == entry_id), None)


def _record_latency(latency_ms: float):
    state._latency_window.append(latency_ms)
    state.last_inference_latency_ms = int(latency_ms)
    state.avg_inference_latency_ms  = int(
        sum(state._latency_window) / len(state._latency_window)
    )
