import asyncio
import logging
import os
import socket
from contextlib import asynccontextmanager
from pathlib import Path

import uvicorn
from fastapi import FastAPI
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from api import state
from api.camera import start_camera
from api.config import APP_HOST, APP_PORT, cfg
from api.detect.manager import DetectorManager
from api.inference.manager import ModelManager, load_catalog, read_state_file, write_state_file
from api.routes.camera import router as camera_router
from api.routes.feed import router as feed_router
from api.routes.improve import router as improve_router
from api.routes.model import router as model_router
from api.routes.pipeline import router as pipeline_router
from api.routes.sessions import router as sessions_router
from api.routes.settings import router as settings_router
from api.routes.status import router as status_router
from api.routes.system import router as system_router

BASE_DIR = Path(__file__).parent

log = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI):
    # Ensure prebuilt llama.cpp .so files are found regardless of how the app was started
    bin_dir = str(BASE_DIR / "bin")
    existing = os.environ.get("LD_LIBRARY_PATH", "")
    if bin_dir not in existing.split(":"):
        os.environ["LD_LIBRARY_PATH"] = f"{bin_dir}:{existing}" if existing else bin_dir

    # Load model catalog and resolve active model
    catalog = load_catalog()
    active_id = read_state_file(catalog)

    mm = ModelManager(catalog)
    state.model_manager = mm

    try:
        await mm.start(active_id)
        write_state_file(mm.active_id)
    except Exception as exc:
        log.error("Failed to start llama-server on startup: %s", exc)
        # App still boots — camera + UI work; inference returns errors until fixed via UI.

    state.processing_lock = asyncio.Lock()

    # Detector (only loaded if some use case is configured for the detector pipeline)
    state.detector = DetectorManager()
    if any(cfg(f"pipeline_{uc}") == "detector_vlm" for uc in ("gear", "weapon", "custom")):
        try:
            await asyncio.to_thread(state.detector.load, cfg("detector_device"), cfg("detector_model"))
        except Exception as exc:
            log.error("Detector failed to load on startup: %s (fix in Settings → Pipeline)", exc)

    start_camera()

    yield

    state.detector.unload()
    await mm.stop()


app = FastAPI(title="Robomy Live VLM", lifespan=lifespan)

app.mount("/static", StaticFiles(directory=BASE_DIR / "static"), name="static")

app.include_router(feed_router)
app.include_router(sessions_router)
app.include_router(status_router)
app.include_router(improve_router)
app.include_router(settings_router)
app.include_router(model_router)
app.include_router(pipeline_router)
app.include_router(camera_router)
app.include_router(system_router)


@app.get("/")
def index():
    return FileResponse(BASE_DIR / "static" / "index.html")


if __name__ == "__main__":
    try:
        ip = socket.gethostbyname(socket.gethostname())
    except Exception:
        ip = "localhost"
    print(f"\nRobomy Live VLM — http://{ip}:{APP_PORT}\n")
    uvicorn.run("main:app", host=APP_HOST, port=APP_PORT, reload=False)
