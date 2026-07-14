"""Per-model parameter overrides (sampling params, image size).

Each model's defaults live in models.json (`params` key). Runtime overrides made
via /settings/model-params persist to state/model_settings.json, keyed by model_id,
and are merged over the catalog defaults. Only keys already present in a model's
catalog `params` dict are accepted — this is what scopes "image_size + max_tokens"
to GGUF and "+ temperature/top_p/top_k" to TRT (see api/routes/model_params.py).
"""

import json
from pathlib import Path

from api import state

_REPO_ROOT   = Path(__file__).parent.parent
_STATE_FILE  = _REPO_ROOT / "state" / "model_settings.json"


def _read_overrides() -> dict:
    try:
        return json.loads(_STATE_FILE.read_text())
    except Exception:
        return {}


def _write_overrides(all_overrides: dict) -> None:
    _STATE_FILE.parent.mkdir(parents=True, exist_ok=True)
    _STATE_FILE.write_text(json.dumps(all_overrides, indent=2))


def allowed_keys(model_id: str) -> set:
    mm = state.model_manager
    if mm is None or model_id not in mm.catalog:
        return set()
    return set(mm.catalog[model_id].get("params", {}).keys())


def get_params(model_id: str | None = None) -> dict:
    """Merged params (catalog defaults + persisted overrides) for a model.
    Defaults to the active model."""
    mm = state.model_manager
    if mm is None:
        return {}
    mid = model_id or mm.active_id
    if not mid or mid not in mm.catalog:
        return {}
    defaults = dict(mm.catalog[mid].get("params", {}))
    overrides = _read_overrides().get(mid, {})
    defaults.update({k: v for k, v in overrides.items() if k in defaults})
    return defaults


def set_params(model_id: str, partial: dict) -> dict:
    """Validate partial against this model's allowed keys, persist, return merged."""
    allowed = allowed_keys(model_id)
    invalid = set(partial.keys()) - allowed
    if invalid:
        raise ValueError(f"Unknown param(s) for model {model_id!r}: {sorted(invalid)}")

    all_overrides = _read_overrides()
    model_overrides = all_overrides.get(model_id, {})
    model_overrides.update(partial)
    all_overrides[model_id] = model_overrides
    _write_overrides(all_overrides)
    return get_params(model_id)
