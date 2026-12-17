"""Moondream2 via Hugging Face Transformers, served over HTTP with the same contract as the TRT
vlm_server (GET /health, POST /infer multipart). Spawned and owned by ModelManager (runtime "hf").

Run with the dedicated env (system python's numpy/scipy are mismatched for transformers):
  ~/Fadhi/Research/runtimes/HF_Transformers/hf_env/bin/python -m hf_server --port 8082

Moondream's remote code is imported directly as a package instead of through transformers'
trust_remote_code loader (that loader's relative-import copy fails on transformers >= 5).
"""
import importlib
import importlib.util
import io
import logging
import os
import sys
import threading
from contextlib import asynccontextmanager

from fastapi import FastAPI, Form, HTTPException, UploadFile

logger = logging.getLogger("hf_server")

_model = None
_lock = threading.Lock()          # one inference at a time (also guards the KV cache)
_model_dir = ""


def _load():
    import torch

    d = os.environ["MODEL_DIR"]
    if not os.path.isdir(d):
        raise FileNotFoundError(f"MODEL_DIR not found: {d}")
    init = os.path.join(d, "__init__.py")
    if not os.path.exists(init):
        open(init, "a").close()
    spec = importlib.util.spec_from_file_location("moondream_hf", init, submodule_search_locations=[d])
    mod = importlib.util.module_from_spec(spec)
    sys.modules["moondream_hf"] = mod
    spec.loader.exec_module(mod)
    hf = importlib.import_module("moondream_hf.hf_moondream")

    dtype = getattr(torch, os.environ.get("DTYPE", "bfloat16"))
    # Initialise CUDA + cuBLAS before the weights fill RAM (first-use allocation is the fragile step on 8 GB).
    # NOTE: on this box cublasCreate currently fails even here (see CLAUDE.md known issues).
    a = torch.randn(64, 64, device="cuda", dtype=dtype)
    torch.nn.functional.linear(a, a, torch.zeros(64, device="cuda", dtype=dtype)).sum().item()
    del a
    logger.info("loading Moondream2 from %s (%s)", d, dtype)
    # device_map streams weights straight to the GPU. On Jetson CPU and GPU share one RAM pool, so the
    # default load-to-CPU-then-.to("cuda") path briefly needs ~2x the weights and exhausts 8 GB.
    model = hf.HfMoondream.from_pretrained(d, torch_dtype=dtype, device_map={"": "cuda"}).eval()
    import gc
    gc.collect()
    torch.cuda.empty_cache()
    free_b, total_b = torch.cuda.mem_get_info()
    avail = next(int(l.split()[1]) // 1024 for l in open("/proc/meminfo") if l.startswith("MemAvailable"))
    logger.info("after load: cuda free %d MB / %d MB, MemAvailable %d MB, torch allocated %d MB",
                free_b >> 20, total_b >> 20, avail, torch.cuda.memory_allocated() >> 20)

    # warm-up: builds KV caches + CUDA kernels so the first real frame isn't slow
    from PIL import Image
    with torch.inference_mode():
        model.query(Image.new("RGB", (378, 378), (114, 114, 114)), "ok?",
                    settings={"variant": None, "max_tokens": 4, "temperature": 0.0})
    return model, d


@asynccontextmanager
async def _lifespan(app: FastAPI):
    global _model, _model_dir
    _model, _model_dir = _load()
    logger.info("Moondream2 ready")
    yield
    _model = None


def create_app() -> FastAPI:
    app = FastAPI(title="Moondream2 HF server", lifespan=_lifespan)

    @app.get("/health")
    def health():
        if _model is None:
            raise HTTPException(status_code=503, detail="Model not loaded")
        return {"status": "ok", "model": _model_dir}

    @app.post("/infer")
    def infer(
        image: UploadFile,
        query: str = Form(...),
        system: str = Form(""),
        max_tokens: int = Form(128),
        temperature: float = Form(0.0),
        top_p: float = Form(1.0),
        top_k: int = Form(0),             # accepted for contract parity, unused by Moondream
    ):
        if _model is None:
            raise HTTPException(status_code=503, detail="Model not loaded")
        if not query.strip():
            raise HTTPException(status_code=400, detail="query is required")

        import torch
        from PIL import Image

        try:
            img = Image.open(io.BytesIO(image.file.read())).convert("RGB")
            # Moondream has no system role: fold it into the question.
            question = f"{system.strip()}\n\n{query}" if system.strip() else query
            # query() hands one dict to both image encoding (needs "variant") and sampling
            settings = {"variant": None, "max_tokens": max_tokens, "temperature": temperature, "top_p": top_p}
            with _lock, torch.inference_mode():
                out = _model.query(img, question, settings=settings)
            text = str(out["answer"]).strip()
            return {"output": text, "tokens": None}
        except Exception as exc:
            logger.exception("Inference failed")
            raise HTTPException(status_code=500, detail=str(exc)) from exc

    return app
