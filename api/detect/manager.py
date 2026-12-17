"""DetectorManager — owns the (single) loaded detector backend. CPU = cv2.dnn on ONNX,
GPU = TensorRT engine. One backend at a time keeps unified memory bounded."""
import logging
import threading
import time
from pathlib import Path

import cv2

from api.detect import yolo
from api.detect.coco import COCO_CLASSES
from api.detect.cpu_backend import CpuBackend

log = logging.getLogger(__name__)

_DIR = Path(__file__).parent.parent.parent / "models" / "Detector"

# Both are exported with the standard raw head (1, 84, 8400); decode + NMS happen in yolo.decode().
# (YOLO26's NMS-free end-to-end export is NOT used: cv2.dnn mis-executes its TopK head, so the CPU
#  path would return garbage. Export with `end2end=False`, see scripts/build_detector_engine.sh.)
DETECTOR_MODELS = {
    "yolov8n": {"label": "YOLOv8n"},
    "yolo26n": {"label": "YOLO26n"},
}
DEFAULT_MODEL = "yolov8n"
DEVICES = ("cpu", "gpu")
GPU_MIN_FREE_MB = 400

_CLASS_ID = {name: i for i, name in enumerate(COCO_CLASSES)}


def _mem_available_mb() -> int:
    with open("/proc/meminfo") as f:
        for line in f:
            if line.startswith("MemAvailable:"):
                return int(line.split()[1]) // 1024
    return 0


def onnx_path(model_id: str) -> Path:
    return _DIR / f"{model_id}.onnx"


def engine_path(model_id: str) -> Path:
    return _DIR / f"{model_id}_fp16.engine"


class DetectorManager:
    def __init__(self):
        self._lock = threading.Lock()      # serialises load/unload/detect (thread-safe from to_thread)
        self._backend = None
        self.device: str | None = None
        self.model_id: str | None = None
        self.last_ms: float | None = None

    # ── lifecycle ────────────────────────────────────────────────────────────

    @staticmethod
    def _build(device: str, model_id: str):
        if model_id not in DETECTOR_MODELS:
            raise ValueError(f"unknown detector model {model_id!r}")
        if device == "cpu":
            p = onnx_path(model_id)
            if not p.is_file():
                raise FileNotFoundError(f"ONNX not found: {p}")
            return CpuBackend(str(p))
        if device == "gpu":
            p = engine_path(model_id)
            if not p.is_file():
                raise FileNotFoundError(
                    f"TensorRT engine not found: {p} — run scripts/build_detector_engine.sh {model_id}")
            free = _mem_available_mb()
            if free < GPU_MIN_FREE_MB:
                raise MemoryError(f"only {free} MB RAM available, GPU detector needs ≥ {GPU_MIN_FREE_MB} MB")
            from api.detect.gpu_backend import GpuBackend   # lazy: imports tensorrt
            return GpuBackend(str(p))
        raise ValueError(f"unknown device {device!r}")

    def load(self, device: str, model_id: str = DEFAULT_MODEL) -> None:
        with self._lock:
            if self._backend is not None and (self.device, self.model_id) == (device, model_id):
                return
            self._close_locked()
            self._backend = self._build(device, model_id)
            self.device, self.model_id = device, model_id
            log.info("detector loaded: %s on %s", model_id, device)

    def unload(self) -> None:
        with self._lock:
            self._close_locked()

    def _close_locked(self):
        if self._backend is not None:
            try:
                self._backend.close()
            except Exception:
                log.exception("detector close failed")
        self._backend = None
        self.device = self.model_id = None

    def is_loaded(self) -> bool:
        return self._backend is not None

    def status(self) -> dict:
        return {"loaded": self.is_loaded(), "device": self.device, "model": self.model_id,
                "last_ms": self.last_ms}

    # ── inference ────────────────────────────────────────────────────────────

    @staticmethod
    def _run(backend, model_id, frame_bgr, class_ids, conf):
        h, w = frame_bgr.shape[:2]
        blob, scale, pad = yolo.letterbox(frame_bgr)
        out = backend.infer(blob)
        return yolo.decode(out, conf, class_ids, scale, pad, (w, h))

    def detect(self, frame_bgr, class_names, conf: float):
        """→ (dets, ms). Each det: {box px, cls id, label, conf}. Raises if not loaded."""
        ids = [_CLASS_ID[c] for c in class_names if c in _CLASS_ID]
        with self._lock:
            if self._backend is None:
                raise RuntimeError("detector not loaded")
            t0 = time.perf_counter()
            dets = self._run(self._backend, self.model_id, frame_bgr, ids, conf)
            ms = (time.perf_counter() - t0) * 1000
            self.last_ms = round(ms, 1)
        for d in dets:
            d["label"] = COCO_CLASSES[d["cls"]]
        return dets, ms

    # ── health check ─────────────────────────────────────────────────────────

    def healthcheck(self, device: str, model_id: str, frame_jpg: bytes | None) -> dict:
        """Load the requested backend (temporary one if it differs from the loaded one), run a warm-up
        + 3 timed runs on the latest camera frame (or a blank frame). Never raises."""
        import numpy as np
        res = {"ok": False, "device": device, "model": model_id, "latency_ms": None,
               "detections": None, "frame_used": False, "error": None}
        temp = None
        try:
            frame = None
            if frame_jpg:
                frame = cv2.imdecode(np.frombuffer(frame_jpg, np.uint8), cv2.IMREAD_COLOR)
            res["frame_used"] = frame is not None
            if frame is None:
                frame = np.full((720, 1280, 3), 114, np.uint8)

            with self._lock:
                same = (self._backend is not None and (self.device, self.model_id) == (device, model_id))
                if same:
                    backend = self._backend
                else:
                    # free the old backend first so a GPU swap never holds two engines
                    self._close_locked()
                    temp = backend = self._build(device, model_id)
                ids = list(range(80))
                self._run(backend, model_id, frame, ids, 0.4)        # warm-up
                ts = []
                for _ in range(3):
                    t0 = time.perf_counter()
                    dets = self._run(backend, model_id, frame, ids, 0.4)
                    ts.append((time.perf_counter() - t0) * 1000)
                if temp is not None:
                    temp.close()
                    temp = None
            counts: dict = {}
            for d in dets:
                counts[COCO_CLASSES[d["cls"]]] = counts.get(COCO_CLASSES[d["cls"]], 0) + 1
            res.update(ok=True, latency_ms=round(sorted(ts)[1], 1), detections=counts)
        except Exception as exc:
            log.warning("detector healthcheck failed: %s", exc)
            res["error"] = str(exc)
            if temp is not None:
                try:
                    temp.close()
                except Exception:
                    pass
        return res
