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
        "seq_num":     item.seq_num,
    }


def _insert_history_entry(item, status: str = "queued"):
    state.history.insert(0, _make_history_entry(item, status))
    if len(state.history) > state.HISTORY_MAX:
        state.history.pop()


def _find_history_entry(session_id: str, seq_num: int):
    entry_id = f"{session_id}-{seq_num}"
    return next((j for j in state.history if j["id"] == entry_id), None)


def _record_latency(latency_ms: float):
    state._latency_window.append(latency_ms)
    state.last_inference_latency_ms = int(latency_ms)
    state.avg_inference_latency_ms  = int(
        sum(state._latency_window) / len(state._latency_window)
    )
