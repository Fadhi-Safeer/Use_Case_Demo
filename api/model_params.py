"""Per-model parameter overrides (sampling params, image size).

Each model's defaults live in models.json (`params` key). Runtime overrides made
via /settings/model-params persist to state/model_settings.json, keyed by model_id,
and are merged over the catalog defaults. Only keys already present in a model's
catalog `params` dict are accepted — this is what scopes "image_size + max_tokens"
to GGUF and "+ temperature/top_p/top_k" to TRT (see api/routes/model_params.py).
"""

import math
from pathlib import Path

from api import state
from api.utils.catalog import read_json, write_json

_REPO_ROOT   = Path(__file__).parent.parent
_STATE_FILE  = _REPO_ROOT / "state" / "model_settings.json"

# In-memory cache of state/model_settings.json — avoids a disk read on every
# frame (get_params() is called from the per-frame inference consumer loop).
# Invalidated (repopulated) on every write, single-process so no cross-process
# staleness concern.
_overrides_cache: dict | None = None


def _read_overrides() -> dict:
    global _overrides_cache
    if _overrides_cache is None:
        _overrides_cache = read_json(_STATE_FILE, {})
    return _overrides_cache


def _write_overrides(all_overrides: dict) -> None:
    global _overrides_cache
    write_json(_STATE_FILE, all_overrides)
    _overrides_cache = all_overrides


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


def _validate_value(key: str, value) -> None:
    if value is None:
        raise ValueError(f"Param {key!r} cannot be null")
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError(f"Param {key!r} must be a number, got {value!r}")
    if isinstance(value, float) and (math.isnan(value) or math.isinf(value)):
        raise ValueError(f"Param {key!r} must be a finite number, got {value!r}")


def set_params(model_id: str, partial: dict) -> dict:
    """Validate partial against this model's allowed keys, persist, return merged."""
    allowed = allowed_keys(model_id)
    invalid = set(partial.keys()) - allowed
    if invalid:
        raise ValueError(f"Unknown param(s) for model {model_id!r}: {sorted(invalid)}")
    for key, value in partial.items():
        _validate_value(key, value)

    all_overrides = _read_overrides()
    model_overrides = dict(all_overrides.get(model_id, {}))
    model_overrides.update(partial)
    all_overrides = {**all_overrides, model_id: model_overrides}
    _write_overrides(all_overrides)
    return get_params(model_id)


def reset_params(model_id: str) -> dict:
    """Clear persisted overrides for a model, reverting it to catalog defaults."""
    all_overrides = _read_overrides()
    if model_id in all_overrides:
        all_overrides = {k: v for k, v in all_overrides.items() if k != model_id}
        _write_overrides(all_overrides)
    return get_params(model_id)
