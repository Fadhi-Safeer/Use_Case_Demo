import json
from pathlib import Path


def load_catalog(path: Path) -> dict:
    with open(path) as f:
        return json.load(f)


def read_state_file(state_file: Path, catalog: dict, fallback: str) -> str:
    try:
        data = json.loads(state_file.read_text())
        cid = data.get("active_id", "")
        if cid in catalog:
            return cid
    except Exception:
        pass
    return fallback


def write_state_file(state_file: Path, active_id: str) -> None:
    state_file.parent.mkdir(parents=True, exist_ok=True)
    state_file.write_text(json.dumps({"active_id": active_id}))


def available(catalog: dict, extra_fields: tuple = ()) -> list[dict]:
    out = []
    for k, v in catalog.items():
        item = {"id": k, "label": v["label"]}
        for f in extra_fields:
            item[f] = v.get(f, "")
        out.append(item)
    return out
