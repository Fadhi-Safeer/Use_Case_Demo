import json
from pathlib import Path


def load_catalog(path: Path) -> dict:
    with open(path) as f:
        return json.load(f)


def read_json(path: Path, default: dict) -> dict:
    """Read a JSON object from path, tolerating a missing/invalid file."""
    try:
        return json.loads(path.read_text())
    except Exception:
        return default


def write_json(path: Path, data: dict) -> None:
    """Write a JSON object to path, creating parent dirs as needed."""
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2))


def read_state_file(state_file: Path, catalog: dict, fallback: str) -> str:
    data = read_json(state_file, {})
    cid = data.get("active_id", "")
    if cid in catalog:
        return cid
    return fallback


def write_state_file(state_file: Path, active_id: str) -> None:
    write_json(state_file, {"active_id": active_id})


def available(catalog: dict, extra_fields: tuple = ()) -> list[dict]:
    out = []
    for k, v in catalog.items():
        item = {"id": k, "label": v["label"]}
        for f in extra_fields:
            item[f] = v.get(f, "")
        out.append(item)
    return out
