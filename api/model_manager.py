import asyncio
import atexit
import json
import logging
import re
import signal
import subprocess
import time
from pathlib import Path

import httpx

from api.constants import LLAMA_SERVER_URL, MODELS_JSON

log = logging.getLogger(__name__)

_STATE_FILE = Path(__file__).parent.parent / "state" / "active_model.json"
_BIN_PATH   = Path(__file__).parent.parent / "bin" / "llama-server"
_MODELS_ROOT = Path(__file__).parent.parent / "models"

_HEALTH_POLL_INTERVAL = 1.0
_HEALTH_TIMEOUT       = 60


class ModelManager:
    def __init__(self, catalog: dict):
        self.catalog: dict[str, dict] = catalog
        self.active_id: str = ""
        self.proc: subprocess.Popen | None = None
        self.lock = asyncio.Lock()
        self._think_cache: dict[str, re.Pattern] = {}

        atexit.register(self._sync_stop)
        signal.signal(signal.SIGTERM, self._handle_signal)
        signal.signal(signal.SIGINT,  self._handle_signal)

    # ── Public API ────────────────────────────────────────────────────────────

    def active_config(self) -> dict:
        return self.catalog[self.active_id]

    def available(self) -> list[dict]:
        return [{"id": k, "label": v["label"]} for k, v in self.catalog.items()]

    def is_ready(self) -> bool:
        return self.proc is not None and self.proc.poll() is None

    def think_pattern(self) -> re.Pattern:
        aid = self.active_id
        if aid not in self._think_cache:
            regex = self.active_config().get("think_regex", "")
            self._think_cache[aid] = re.compile(regex, re.DOTALL) if regex else None
        return self._think_cache[aid]

    def build_argv(self, model_id: str) -> list[str]:
        cfg = self.catalog[model_id]
        folder = _MODELS_ROOT / cfg["folder"]
        main_path  = folder / cfg["main_gguf"]
        mmproj_path = folder / cfg["mmproj_gguf"]

        argv = [
            str(_BIN_PATH),
            "-m",       str(main_path),
            "--mmproj", str(mmproj_path),
        ]
        argv += cfg.get("llama_server_args", [])
        argv += ["--port", "8080", "--host", "127.0.0.1"]

        tpl = cfg.get("chat_template_override")
        if tpl:
            tpl_path = Path(tpl) if Path(tpl).is_absolute() else (
                Path(__file__).parent.parent / tpl
            )
            if not tpl_path.exists():
                raise FileNotFoundError(
                    f"chat_template_override path not found: {tpl_path}"
                )
            argv += ["--chat-template-file", str(tpl_path)]

        return argv

    async def start(self, model_id: str) -> None:
        if model_id not in self.catalog:
            raise ValueError(f"Unknown model id: {model_id!r}")
        argv = self.build_argv(model_id)
        log.info("Starting llama-server: %s", " ".join(argv))
        self.proc = subprocess.Popen(
            argv,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        ok = await self._wait_healthy(_HEALTH_TIMEOUT)
        if not ok:
            self.proc.kill()
            self.proc = None
            raise RuntimeError(
                f"llama-server failed to become healthy within {_HEALTH_TIMEOUT}s "
                f"for model {model_id!r}"
            )
        self.active_id = model_id
        log.info("llama-server ready (model=%s)", model_id)

    async def stop(self, timeout: float = 10) -> None:
        if self.proc is None:
            return
        proc = self.proc
        self.proc = None
        proc.terminate()
        try:
            await asyncio.get_event_loop().run_in_executor(
                None, proc.wait, timeout
            )
        except Exception:
            proc.kill()

    async def switch(self, new_id: str) -> tuple[bool, str]:
        if new_id not in self.catalog:
            return False, f"Unknown model id: {new_id!r}"

        async with self.lock:
            previous_id = self.active_id

            # Validate build_argv before touching the running process
            try:
                self.build_argv(new_id)
            except (FileNotFoundError, ValueError) as exc:
                return False, str(exc)

            await self.stop()

            try:
                await self.start(new_id)
            except Exception as exc:
                log.error("Failed to start %r: %s. Rolling back to %r.", new_id, exc, previous_id)
                try:
                    await self.start(previous_id)
                except Exception as rb_exc:
                    log.error("Rollback also failed: %s", rb_exc)
                    return False, (
                        f"Switch to {new_id!r} failed: {exc}. "
                        f"Rollback to {previous_id!r} also failed: {rb_exc}."
                    )
                return False, f"Switch to {new_id!r} failed: {exc}. Rolled back to {previous_id!r}."

            return True, ""

    # ── Internal ──────────────────────────────────────────────────────────────

    async def _wait_healthy(self, timeout: float) -> bool:
        deadline = time.monotonic() + timeout
        async with httpx.AsyncClient() as client:
            while time.monotonic() < deadline:
                try:
                    r = await client.get(f"{LLAMA_SERVER_URL}/health", timeout=2.0)
                    if r.status_code == 200:
                        return True
                except Exception:
                    pass
                # also check if process died
                if self.proc and self.proc.poll() is not None:
                    log.error("llama-server process exited prematurely (rc=%d)", self.proc.returncode)
                    return False
                await asyncio.sleep(_HEALTH_POLL_INTERVAL)
        return False

    def _sync_stop(self):
        if self.proc and self.proc.poll() is None:
            self.proc.terminate()
            try:
                self.proc.wait(timeout=5)
            except Exception:
                self.proc.kill()

    def _handle_signal(self, signum, frame):
        self._sync_stop()
        raise SystemExit(0)


# ── State file helpers ────────────────────────────────────────────────────────

def load_catalog() -> dict:
    with open(MODELS_JSON) as f:
        return json.load(f)


def read_state_file(catalog: dict) -> str:
    try:
        data = json.loads(_STATE_FILE.read_text())
        mid = data.get("active_id", "")
        if mid in catalog:
            return mid
    except Exception:
        pass
    return next(iter(catalog))


def write_state_file(model_id: str) -> None:
    _STATE_FILE.parent.mkdir(parents=True, exist_ok=True)
    _STATE_FILE.write_text(json.dumps({"active_id": model_id}))
