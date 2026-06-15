def active_envelope(active_id: str, active_label: str, available: list, **extra) -> dict:
    """Shape shared by GET /settings/model and GET /settings/camera."""
    out = {"active_id": active_id, "active_label": active_label}
    out.update(extra)
    out["available"] = available
    return out


def switch_result(ok: bool, active_id: str, message: str = None, **extra) -> dict:
    """Shape shared by POST /settings/model and POST /settings/camera responses."""
    out = {"status": "ready" if ok else "error", "active_id": active_id}
    if message is not None:
        out["message"] = message
    out.update(extra)
    return out
