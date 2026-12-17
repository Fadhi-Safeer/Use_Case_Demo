# RoboSafe Vision

Construction site safety monitoring powered by a vision-language model running on-device on a Jetson Orin Nano.

A live camera feed is analyzed every few seconds by Qwen3-VL-2B (via llama.cpp) to detect safety violations or threats. Results appear in real time alongside the video stream with configurable audio/visual alerts.

## Use Cases

| Mode | What it detects | Default alert trigger |
|------|----------------|-----------------------|
| **Gear Validation** | Missing hard hat or hi-vis vest | "No" (gear absent = threat) |
| **Weapon Detection** | Knives, firearms, dangerous objects | "Yes" (weapon found = threat) |
| **Custom Scene** | User-defined yes/no prompt | Off by default |

## Tech Stack

- **Backend**: FastAPI + uvicorn (Python)
- **Frontend**: Vanilla JS + CSS — no build step
- **VLM**: Qwen3-VL-2B-Instruct (Q4_K_M GGUF) via llama-server (llama.cpp)
- **Camera**: USB or RTSP, via OpenCV — selectable in Settings (`cameras.json`)
- **Hardware**: NVIDIA Jetson Orin Nano 8GB

## Hardware Requirements

- NVIDIA Jetson Orin Nano 8GB (JetPack 5.x / 6.x)
- A USB webcam or IP camera with RTSP output, listed in `cameras.json`
- ~3 GB free RAM after OS services are killed (startup script handles this)

## Quick Start

```bash
bash ~/Fadhi/VLM_Projects/Use_Case_Demo/start.sh
```

`start.sh` will:
1. Kill RAM-heavy background services (VS Code server, Ollama, GNOME, Docker, etc.)
2. Abort if < 3 GB RAM available
3. Set max power mode (`jetson_clocks`)
4. Start the FastAPI web server on port 8000, which manages the llama-server subprocess itself

Open `<jetson-ip>:8000` in a browser on the same network.

**Dev-only**:

```bash
source ~/Fadhi/VLM_Projects/Use_Case_Demo/venv/bin/activate
python ~/Fadhi/VLM_Projects/Use_Case_Demo/main.py
```

The active camera and model are chosen via the Settings tab (or `state/active_camera.json` /
`state/active_model.json`); see `cameras.json` and `models.json` for the available catalogs.

## Architecture Overview

```
Browser ──► FastAPI (:8000) ──► llama-server (:8080) ──► Qwen3-VL-2B (GPU)
                │
                ├── GET /video_feed       →  MJPEG stream
                ├── GET /history          →  inference results (polled 1 s)
                ├── GET /status           →  camera + queue health
                ├── POST /start_live      →  begin capture + inference loop
                ├── POST /stop_live       →  stop capture + inference loop
                ├── GET/POST /settings           →  prompts, intervals, image size, alerts
                ├── GET/POST /settings/model      →  switch active VLM (models.json)
                └── GET/POST /settings/camera     →  switch active camera (cameras.json)

USB/RTSP camera ──► OpenCV daemon thread ──► frame buffers in memory
```

Frames are captured on a fixed interval (producer) and queued for inference (consumer). One GPU inference runs at a time. The camera loop pauses when no browser clients are viewing the MJPEG feed. Settings — prompts, intervals, image size — are adjustable at runtime via the Settings tab or `POST /settings`. Camera and model selection are also runtime-switchable via the Settings tab.

## Local Setup (gitignored, must exist before running)

These paths are not in the repo and must be created/populated on the device:

- `bin/` — prebuilt `llama-server` binary + shared `.so` libs (llama.cpp)
- `models/<ModelName>/` — GGUF weights (`main_gguf`, `mmproj_gguf` referenced by `models.json`)
- `assets/alert.wav` — alert sound (server-side check; `AlertManager` raises `FileNotFoundError` at startup if missing)
- `state/` — runtime state files (`active_model.json`, `active_camera.json`), created automatically on first switch
- `venv/` — Python virtual environment (`pip install -r requirements.txt`)

## Screenshots

<!-- Add screenshots here -->


## Detector + VLM pipeline (optional)

Settings → **Pipeline** lets each use case run a YOLO detector (CPU via `cv2.dnn`, or GPU via TensorRT) before the VLM.
The VLM runs only when a selected COCO class is found; it can see the full frame, one union crop, or one crop per detected
object (tight or context padding). Saving runs a detector health check first. Results show the full frame with
boxes (red = threat, green = clear). Build GPU engines once with `scripts/build_detector_engine.sh yolov8n|yolo26n`
(do it before the VLM loads; the build needs >1.8 GB RAM).

The catalog also has `moondream2-hf` (Moondream2 via Hugging Face Transformers, served by `hf_server/`).
