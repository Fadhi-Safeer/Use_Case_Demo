import asyncio
import atexit
import logging
import os
import re
import signal
import subprocess
import time
from pathlib import Path

import httpx

from api.config import LLAMA_SERVER_URL, MODELS_JSON
from api.utils import catalog as catalog_utils

log = logging.getLogger(__name__)

_REPO_ROOT = Path(__file__).parent.parent.parent
_STATE_FILE = _REPO_ROOT / "state" / "active_model.json"
_BIN_PATH   = _REPO_ROOT / "bin" / "llama-server"
_MODELS_ROOT = _REPO_ROOT / "models"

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

    def active_runtime(self) -> str:
        if not self.active_id:
            return "gguf"
        return self.catalog[self.active_id].get("runtime", "gguf")

    def base_url(self, model_id: str | None = None) -> str:
        """Inference base URL for a model (defaults to the active model)."""
        mid = model_id or self.active_id
        cfg = self.catalog[mid]
        if cfg.get("runtime", "gguf") == "trt":
            host = cfg.get("host", "127.0.0.1")
            port = cfg.get("port", 8081)
            return f"http://{host}:{port}"
        return LLAMA_SERVER_URL

    def available(self) -> list[dict]:
        return catalog_utils.available(self.catalog)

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
                _REPO_ROOT / tpl
            )
            if not tpl_path.exists():
                raise FileNotFoundError(
                    f"chat_template_override path not found: {tpl_path}"
                )
            argv += ["--chat-template-file", str(tpl_path)]

        return argv

    def _validate(self, model_id: str) -> None:
        """Validate a model entry can plausibly launch, before touching the
        running process. Raises FileNotFoundError/ValueError on problems."""
        cfg = self.catalog[model_id]
        if cfg.get("runtime", "gguf") == "trt":
            cwd = Path(cfg["cwd"])
            if not cwd.is_dir():
                raise FileNotFoundError(f"TRT cwd not found: {cwd}")
            for name in ("ENGINE_DIR", "VISUAL_ENGINE_DIR"):
                p = Path(cfg.get("env", {}).get(name, ""))
                if not p.is_dir():
                    raise FileNotFoundError(f"{name} not found: {p}")
        else:
            self.build_argv(model_id)  # raises on bad chat_template_override

    async def start(self, model_id: str) -> None:
        if model_id not in self.catalog:
            raise ValueError(f"Unknown model id: {model_id!r}")
        cfg = self.catalog[model_id]
        runtime = cfg.get("runtime", "gguf")

        if runtime == "trt":
            argv = cfg["launch"]
            env = {**os.environ, **cfg.get("env", {})}
            log.info("Starting vlm_server (TRT): %s", " ".join(argv))
            self.proc = subprocess.Popen(
                argv,
                cwd=cfg["cwd"],
                env=env,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
        else:
            argv = self.build_argv(model_id)
            log.info("Starting llama-server: %s", " ".join(argv))
            self.proc = subprocess.Popen(
                argv,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )

        ok = await self._wait_healthy(_HEALTH_TIMEOUT, self.base_url(model_id))
        if not ok:
            self.proc.kill()
            self.proc = None
            raise RuntimeError(
                f"{runtime} server failed to become healthy within "
                f"{_HEALTH_TIMEOUT}s for model {model_id!r}"
            )
        self.active_id = model_id
        log.info("%s server ready (model=%s)", runtime, model_id)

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

            # Validate before touching the running process
            try:
                self._validate(new_id)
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

    async def _wait_healthy(self, timeout: float, base_url: str) -> bool:
        deadline = time.monotonic() + timeout
        async with httpx.AsyncClient() as client:
            while time.monotonic() < deadline:
                try:
                    r = await client.get(f"{base_url}/health", timeout=2.0)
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
    return catalog_utils.load_catalog(MODELS_JSON)


def read_state_file(catalog: dict) -> str:
    return catalog_utils.read_state_file(_STATE_FILE, catalog, next(iter(catalog)))


def write_state_file(model_id: str) -> None:
    catalog_utils.write_state_file(_STATE_FILE, model_id)
