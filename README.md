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
- **Camera**: RTSP stream via OpenCV (configurable)
- **Hardware**: NVIDIA Jetson Orin Nano 8GB

## Hardware Requirements

- NVIDIA Jetson Orin Nano 8GB (JetPack 5.x / 6.x)
- IP camera with RTSP output (default: `rtsp://192.168.0.127/live/mainstream`)
- ~3 GB free RAM after OS services are killed (startup script handles this)

## Quick Start

```bash
bash ~/Fadhi/Use_Case_Demo/start.sh
```

`start.sh` will:
1. Kill RAM-heavy background services (VS Code server, Ollama, GNOME, Docker, etc.)
2. Abort if < 3 GB RAM available
3. Set max power mode (`nvpmodel -m 0` + `jetson_clocks`)
4. Start llama-server with the Qwen3-VL model on port 8080
5. Start the FastAPI web server on port 8000

Open `http://<jetson-ip>:8000` in a browser on the same network.

**Dev-only** (assumes llama-server already running on port 8080):

```bash
source ~/Fadhi/Use_Case_Demo/venv/bin/activate
python ~/Fadhi/Use_Case_Demo/main.py
```

### Environment Variables

| Variable | Default | Purpose |
|----------|---------|---------|
| `CAMERA_URL` | `rtsp://192.168.0.127/live/mainstream` | RTSP stream URL |

## Architecture Overview

```
Browser ──► FastAPI (:8000) ──► llama-server (:8080) ──► Qwen3-VL-2B (GPU)
                │
                ├── GET /video_feed  →  MJPEG stream
                ├── GET /history     →  inference results (polled 1 s)
                └── GET /status      →  camera + queue health
                
RTSP camera ──► OpenCV daemon thread ──► frame buffers in memory
```

Frames are captured on a fixed interval (producer) and queued for inference (consumer). One GPU inference runs at a time. The camera loop pauses when no browser clients are viewing the MJPEG feed. Settings — prompts, intervals, image size — are adjustable at runtime via the Settings tab or `POST /settings`.

## Screenshots

<!-- Add screenshots here -->
