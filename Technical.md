# Technical.md — Detector + VLM pipeline, new runtimes, end to end

Scope: everything added on top of the VLM-only system: an optional **detector gate** (YOLOv8n / YOLO26n on CPU or GPU) in front of the
VLM, per-use-case crop strategies, a Settings → Pipeline tab with health-checked save, a redesigned detector-mode results UI, and a
second external model runtime (`hf`, Moondream2 via Transformers). `CLAUDE.md` is the day-to-day contract; this file is the rationale,
the mechanics and the evidence.

Target hardware: Jetson Orin Nano 8 GB (unified memory, no DLA), JetPack R36.5, CUDA 12.6, TensorRT 10.7.

---

## 1. Why and what

The original system sent every captured frame (every 2/3/5 s) to the active VLM (1–4 s per call). Most frames in a typical site view
contain nothing worth judging. A ~10–150 ms detector in front of the VLM lets empty frames skip the VLM entirely, and lets the VLM see
a tight view of the actual targets instead of a whole 320×180 frame in which a distant person is a few pixels.

Per use case (`gear`, `weapon`, `custom`) the user chooses:

| Setting | Values | Default |
|---|---|---|
| Pipeline | `vlm_only` · `detector_vlm` | `vlm_only` (behaviour identical to before) |
| Detector classes | any of the 80 COCO classes | `["person"]` |
| Crop strategy | `none` · `union` · `independent` | `union` |
| Crop padding | `tight` · `context` | `context` |

Global detector settings: device `cpu`/`gpu`, model `yolov8n`/`yolo26n`, confidence `0.10–0.90` (0.40), boxes judged per frame
`0–10` (0 = all, default).

---

## 2. Data flow

```
camera thread ── state.latest_frame (full-res JPEG bytes)
                         │  every `interval` s, absolute timer
                         ▼
                  _producer ── CaptureItem(frame_jpg, …, pipeline snapshot) ──► asyncio.Queue ──► _consumer
                                                                                                    │
                          item.pipeline == "vlm_only" ──► _process_vlm_only ──► processing_lock ──► query()
                                                                                                    │
                          item.pipeline == "detector_vlm" ──► _process_detector
                                 │
                                 ├─ decode JPEG once (cv2.imdecode)
                                 ├─ detect  (CPU: to_thread, no lock │ GPU: processing_lock held, to_thread)
                                 ├─ no target ─► history status="skipped"  (no VLM, no alert update, no latency sample)
                                 └─ targets   ─► processing_lock ─► _judge_detections ─► 1..10 × query()
                                                   └─ frame verdict = any judged box is a threat
                                                   └─ ONE alert_manager.update() per frame
                                                   └─ 480px JPEG → state.frame_store[entry id]
```

Locking rule (unchanged from the original design): **one GPU call at a time**. The CPU detector never touches the GPU and runs
outside `processing_lock`; the GPU detector runs inside it, so it can never overlap a VLM call.

---

## 3. Detector package (`api/detect/`)

| File | Role |
|---|---|
| `coco.py` | `COCO_CLASSES` (80 names; list index = model class id). |
| `yolo.py` | `letterbox()` and `decode()`. numpy + cv2 only. |
| `cpu_backend.py` | `cv2.dnn.readNetFromONNX`, OpenCV/CPU target. |
| `gpu_backend.py` | TensorRT engine, CUDA via ctypes. |
| `crop.py` | Box padding, 16:9 growth, clamping, union, crop. |
| `manager.py` | `DetectorManager` (singleton `state.detector`), model registry, health check. |

### 3.1 Pre/post-processing (`yolo.py`)
- **Letterbox** to 640×640: scale = `min(640/w, 640/h)`, grey (114) padding centred, BGR→RGB, `/255`, NCHW float32.
- **Decode** of the raw head `(1, 84, 8400)`: transpose to `(8400, 84)`; columns 0–3 are `cx, cy, w, h` in letterbox pixels, 4–83
  are per-class scores (no objectness term in v8/26). Only the *selected* class columns are considered; best selected class per
  anchor; threshold `detector_conf`; boxes mapped back to frame pixels (`(x − pad) / scale`) and clipped; `cv2.dnn.NMSBoxes`
  (IoU 0.45); sorted by area. `DetectorManager.detect` attaches `label` and returns `(dets, ms)`.

### 3.2 CPU backend
`cv2.dnn` with `DNN_BACKEND_OPENCV` / `DNN_TARGET_CPU`. No GPU memory, no lock. ~30–130 MB RSS added.

### 3.3 GPU backend
- Loads `models/Detector/<model>_fp16.engine` with the system `tensorrt` Python module (10.7, importable from the app venv).
- Uses `execute_async_v3` with device buffers allocated through **ctypes on the system `libcudart.so.12` (CUDA 12.6)**. The venv
  also contains `cuda-bindings 13.3`, which targets CUDA 13 — it does not match the box's driver/toolkit and is deliberately not used.
- No new pip dependency. Input/output tensors are discovered by name from the engine (one input, one output, fp32 I/O).
- `close()` frees device buffers, destroys the stream and drops the context/engine.
- Loading requires ≥ 400 MB `MemAvailable` (checked in `DetectorManager._build`), otherwise a `MemoryError` is raised before any
  allocation.

### 3.4 `DetectorManager`
- Registry: `DETECTOR_MODELS = {"yolov8n", "yolo26n"}`; files `models/Detector/<id>.onnx` (CPU) and `<id>_fp16.engine` (GPU).
- One backend at a time. `load(device, model)` closes the previous one first, so two engines are never resident.
- A `threading.Lock` serialises load/unload/detect, which makes `detect()` safe to call from `asyncio.to_thread`.
- `healthcheck(device, model, frame_jpg)`: builds a *temporary* backend if it differs from the loaded one (closing the loaded one
  first to bound memory), does 1 warm-up + 3 timed runs on the latest camera frame (or a blank 1280×720 grey frame when the camera is
  idle — `frame_used` reports which), returns `{ok, device, model, latency_ms (median of 3), detections{class:count}, frame_used,
  error}`. It never raises.

### 3.5 Crop geometry (`crop.py`)
For a box `b` and mode `m`:
1. Pad each side by `10 %` (`tight`) or `50 %` (`context`) of the box width/height; minimum side 32 px.
2. Grow to **16:9** (widen if too tall, heighten if too wide) so the VLM input keeps today's `w × w·9/16` shape on every runtime.
3. If larger than the frame in either dimension, scale both down uniformly (`min(1, fw/w, fh/h)`).
4. Centre on the box and shift so the crop lies inside the frame; return integer pixel coordinates.

`union(boxes)` is the min/max envelope of the judged boxes, padded as above. The resulting crop is resized by `_vlm_judge` to
`image_size × image_size·9/16` (e.g. 320×180, Moondream 378×212, HF Moondream 448×252) and sent exactly like a full frame.

---

## 4. Pipeline semantics

### 4.1 Session snapshot
`POST /start_live` reads the use case's pipeline settings and stores them on every `CaptureItem`
(`pipeline, classes, crop_mode, crop_padding, det_conf, max_boxes`). Changing settings mid-session is impossible (the pipeline
settings endpoints return 409 while live), and a session keeps the values it started with. If `detector_vlm` is configured but the
detector is not loaded, `/start_live` returns **503** `Detector not ready — check Settings → Pipeline`.

### 4.2 `_process_detector`
1. Decode the JPEG once.
2. Detect. GPU: acquire `processing_lock` first and hold it for the rest of the frame. CPU: detect lock-free, acquire the lock only
   when a VLM call is needed.
3. **No target** → entry `status="skipped"`, `detections=[]`, `vlm_calls=0`, `detector_ms` recorded. Alert state is untouched:
   `alert_manager.update()` is not called, the browser alarm is not stopped, and `alert_max_gap_seconds` still ages a stale streak.
   `session.total_skipped` / `state.skipped_count` increment; no latency sample is recorded.
4. **Targets** → `_judge_detections`:
   - detections sorted by confidence (highest first); `cap = max_boxes` (if > 0) else 10, always ≤ `MAX_JUDGED_BOXES` (10);
   - `none`: one VLM call on the full frame; all judged boxes share the answer;
   - `union`: one VLM call on the padded union crop; `union_box_n` records the crop for the UI;
   - `independent`: one sequential VLM call per judged box on its own padded crop;
   - boxes beyond `cap` are returned with `judged:false` (drawn grey, never sent to the VLM).
5. Frame `is_threat` = any judged box is a threat (polarity from `alert_on_yes` exactly as in the VLM-only path). One
   `alert_manager.update(is_threat)` per frame if alerts are enabled.
6. A 480-px-wide JPEG (q70) of the full frame goes into `state.frame_store[entry_id]` (`OrderedDict`, capped at `HISTORY_MAX`=100,
   evicted together with history entries).
7. Any exception → entry `status="error"`; the lock is always released in `finally`.

### 4.3 Alert behaviour summary
| Event | Streak | Alarm |
|---|---|---|
| frame skipped (no target) | unchanged (ages via max-gap timer) | unchanged |
| frame judged, threat | +1 (fires once ≥ threshold, sustained) | starts/continues |
| frame judged, clear | reset | stops |
| error / cancelled | unchanged | unchanged |

### 4.4 History entry (additions)
```
pipeline        "vlm_only" | "detector_vlm"
status          queued | processing | done | skipped | error | cancelled
detections      null | [ {box_n:[x1,y1,x2,y2] (0–1), label, conf, judged, result, is_threat} ]
union_box_n     null | [x1,y1,x2,y2] (0–1)
detector_ms     null | float
vlm_calls       null | int
has_frame       bool   (frame available at GET /history/frame/{id})
result          joined text (independent: "person: No; person: Yes")
```
Frame images are not embedded in `/history` (polled every second × up to 100 entries); they are fetched lazily and cached by the
browser (`Cache-Control: max-age=3600`).

---

## 5. API contracts

### `GET /settings/pipeline`
`{settings:{…all pipeline keys}, classes:[80 names], models:[{id,label}], detector:{loaded,device,model,last_ms}, live:bool}`

### `POST /settings/pipeline/healthcheck`  body `{detector_device?, detector_model?}`
Defaults come from current settings. 400 invalid values, 409 while live. Returns the health dict (§3.4). Afterwards it restores the
previously configured detector (a swap check may have unloaded it). A GPU check waits for `processing_lock` (35 s, then
`error: "GPU busy …"`).

### `POST /settings/pipeline`  body: any subset of the pipeline keys
| Outcome | Response |
|---|---|
| live session running | 409 `{status:"error", message}` |
| invalid value | 400 `{status:"error", message:"invalid values", rejected:{key:reason}}` |
| any use case uses `detector_vlm` and health check fails (or load fails) | 200 `{status:"error", message, health}` — **nothing persisted**, previous detector restored |
| success | 200 `{status:"ready", settings, health, detector}`; settings persisted to `state/settings.json`; detector loaded (or unloaded when every use case is `vlm_only`, `health` is `null`) |

### `GET /history/frame/{entry_id}`
`image/jpeg` or 404.

### Changed endpoints
- `POST /start_live` → adds `pipeline`, `detector` to the response; 503 as in §4.1.
- `GET /status` → adds `skipped_count`, `avg_detector_ms`.
- `GET /system` → adds `detector:{loaded,device,model,last_ms}`.
- `GET/POST /settings` → pipeline keys are **not** exposed or writable here (so the health check cannot be bypassed). Export/import
  of settings JSON therefore does not carry pipeline settings.
- `POST /settings/model` → now accepts runtime `hf` models; failure behaviour unchanged (rollback).

---

## 6. Settings and persistence

`api/config.py` `_settings` gained (defaults in parentheses): `detector_device` (cpu), `detector_model` (yolov8n),
`detector_conf` (0.40), `detector_max_boxes` (0 = all), and per use case `pipeline_<uc>` (vlm_only), `detector_classes_<uc>`
(["person"]), `crop_mode_<uc>` (union), `crop_padding_<uc>` (context).

`api/routes/settings.py` keeps a separate `_PIPELINE_VALIDATORS` (device/model/crop choices, float and int ranges, `_coco_list`
validator: non-empty list of ≤ 20 known COCO names, de-duplicated) merged into `_VALIDATORS` so `save_persisted_settings()` — which
rewrites the whole file from that key set — keeps persisting them. `ALLOWED_KEYS = _VALIDATORS − PIPELINE_KEYS` is what the
generic route accepts. `load_persisted_settings()` already type-checks lists/floats/ints.

Startup (`main.py` lifespan): create `DetectorManager`; if any use case is `detector_vlm`, load the configured device/model in a
thread (failure is logged, `/start_live` then 503s for that use case). Shutdown: `unload()`.

---

## 7. Frontend

### Settings → Pipeline (`static/js/features/pipeline.js`, markup in `index.html`)
- **Detector Engine**: device, model, confidence slider, boxes judged per frame, live status pill (Loaded · model · DEVICE · ms).
- **Per use case** (built once from a template): pipeline select; class picker (`<details>` with chips, a search box, 80 checkboxes);
  crop strategy; padding (hidden for `none`); all detector fields hidden when `vlm_only`.
- **Check & Save** → `POST /settings/pipeline`; result panel shows `✅ GPU ready · yolov8n · 13 ms · live frame: 2 person` or
  `⚠️ <reason> — nothing was saved.` The button is disabled while a session is live (with an explanatory note).
- Prompt screens show a one-line chip: `Pipeline: yolov8n (GPU) → VLM · person · union · context` or `Pipeline: VLM only`.

### Live results in detector mode (`results.js`, `live.js`, CSS)
- `.live-main.det-mode` widens the results column 380 → 460 px; the video overlay gets a `DET+VLM · GPU` chip.
- **Detection card**: verdict badge, `n targets`, `det X ms`, `VLM Y s`, VLM-call count (> 1), time; full-width 16:9 frame with HTML
  overlays positioned in percent: red = threat, green = clear, grey dashed = not judged, dashed cyan = union crop; label chip
  `person 0.88 · No`.
- **Skipped frames** collapse into a single row (`No target ×7 · last 12:01:05`) so empty scenes don't flood the list.
- **Pinned threat**: the most recent threat card stays above the list until a clear frame arrives.
- **Lightbox**: click a frame → enlarged frame + per-box answer list; Esc/click closes.
- Alarm logic unchanged; `skipped` is neither `done` nor a threat, so it never starts or stops the alarm.
- Styling follows the repo rules: detector UI appended to `components.css`; overrides that must win (`.det-mode`, `.cam-pipe`) in
  `camera.css`. `lucide.createIcons()` is called after every innerHTML insertion that adds icons.

---

## 8. Model runtimes

`models.json` entries carry `runtime`: `gguf` (llama-server), `trt` (TensorRT-LLM `vlm_server`), `hf` (new).

### 8.1 Externally spawned servers (`trt`, `hf`)
`EXTERNAL_RUNTIMES = ("trt", "hf")` in `api/inference/manager.py` drives: base URL (`host:port` from the catalog), `_validate()`
(cwd exists, `launch[0]` exists, `ENGINE_DIR`/`VISUAL_ENGINE_DIR` for trt or `MODEL_DIR` for hf exist), `start()`, and
`api/inference/client.py` dispatch — both call `trt_client.infer()` (multipart `POST /infer`: `image, query, system, max_tokens,
temperature, top_p, top_k`; response `{output}`).
- Server stdout/stderr now go to `state/<runtime>_server.log` (truncated per start) instead of `/dev/null`. This is how the hf
  failures below were diagnosed.
- `health_timeout` (seconds) per catalog entry overrides the 60 s default (`moondream2-hf`: 180).
- Premature process exit is reported as "exited prematurely — see state/*_server.log"; the switch rolls back to the previous model.

### 8.2 `hf_server/` (Moondream2 via Transformers)
- `python -m hf_server --host 127.0.0.1 --port 8082`, run with `hf_env` (`~/Fadhi/Research/runtimes/HF_Transformers/hf_env`:
  transformers 4.49, torch 2.11 + CUDA 12.6, FastAPI, accelerate). The system Python cannot import `transformers` (numpy/scipy ABI
  mismatch).
- Moondream's remote code is **imported directly as a package** from `models/Moondream2-HF/` (real `.py` files + a symlink to the
  cached `model.safetensors`). transformers 5.9's `trust_remote_code` loader fails copying relative imports, so it is bypassed.
- `GET /health` (503 until loaded), `POST /infer` with the same fields as the TRT server; `system` is folded into the question
  (Moondream has no system role); `query()` settings dict must include `"variant": None`.
- Weights load with `device_map={"": "cuda"}` (straight to GPU; the default CPU-then-`.to("cuda")` path needs ~2× the weights in
  unified memory).

**Status: blocked on this board.** A 64×64 fp32 matmul in PyTorch 2.11 fails with `CUBLAS_STATUS_ALLOC_FAILED` at `cublasCreate`
in both the system Python and `hf_env`, with ~1.8 GB reported free; `PYTORCH_NO_CUDA_MEMORY_CACHING`, `PYTORCH_CUDA_ALLOC_CONF`,
`CUBLAS_WORKSPACE_CONFIG`, `CUDA_MODULE_LOADING=EAGER` made no difference. Model weights load (3.7 GB BF16 on GPU, 1.6 GB free
afterwards) and the code path reaches the vision encoder. `CmaFree` was ~1 MB of 256 MB. Suspects: a pip torch wheel not built for
the Jetson iGPU, or CMA exhaustion. Switching to `moondream2-hf` fails cleanly with rollback. The GGUF `moondream2` entry is
unaffected and still works. No published TensorRT conversion of Moondream2 for Jetson was found; staying on GGUF/HF is the
realistic path.

---

## 9. Detector assets and build procedure

| Asset | Source | Notes |
|---|---|---|
| `models/Detector/yolov8n.onnx` | copied from `~/jetson_projects/yolov8n.onnx` | static 1×3×640×640, raw head |
| `models/Detector/yolo26n.onnx` | `YOLO('yolo26n.pt').export(format='onnx', imgsz=640, opset=17, simplify=True, end2end=False)` | raw head `(1,84,8400)` |
| `models/Detector/<id>_fp16.engine` | `scripts/build_detector_engine.sh <id>` (`trtexec --fp16 --memPoolSize=workspace:512`) | device/TensorRT-specific, not committed (`models/` is gitignored) |

**Why `end2end=False`:** the default YOLO26 export is NMS-free `(1,300,6)`. `cv2.dnn` executes it wrongly (top scores ≈ 0.08, class
26 for everything, whereas onnxruntime on the same file returns the correct 4 people). The raw head works in `cv2.dnn` and in
TensorRT with the same decoder as YOLOv8, so the project uses one code path (NMS on CPU, ~1 ms) for both models. The NMS-free
benefit is therefore not used.

**Engine build cost:** `trtexec` peaks above 1.8 GB RSS. Running it next to a loaded VLM drove `MemAvailable` below 600 MB, so the
first YOLO26 attempt was killed and a guarded retry aborted at 692 MB. The successful build ran with the app stopped and took
8 min 18 s. Build engines **before** the VLM loads (or with the app stopped). The old `~/jetson_projects/yolov8n.engine` is not
reused (Ultralytics header, dynamic batch).

---

## 10. Measurements (this Jetson)

Detector latency (letterbox + inference + decode, 640 input):

| Model | CPU (`cv2.dnn`) | GPU (TensorRT FP16) |
|---|---|---|
| YOLOv8n | 137–161 ms (health checks), 154 ms (bench) | 10.4–13.4 ms |
| YOLO26n | 127–134 ms | 13.4–14.2 ms |

- Live session, GPU detector, real camera (empty scene): average **10.6 ms**, 12/12 frames skipped, VLM calls 0, queue depth 0.
- Accuracy sanity: on a 1080×810 photo with four people, CPU vs GPU YOLOv8n top boxes have IoU 0.999–1.0; both YOLO26n backends
  also find 4 people (confidences 0.84–0.86 vs 0.56).
- Real VLM (Qwen3-VL 2B TensorRT, same 4-person photo, classes `person`, context padding):

| Crop mode | Wall time | VLM calls | Judged boxes |
|---|---|---|---|
| none | 0.8 s | 1 | 3 (old cap 3) |
| union | 0.5 s | 1 | 3 (old cap 3) |
| independent | 1.2 s | 3 | 3 (old cap 3) |
| independent, all (new default) | 1.9 s | 4 | 4 |

(The VLM answered "No" — no safety gear — for every person, so each frame was a threat under the gear polarity.)

---

## 11. Verification performed

| Check | Result |
|---|---|
| Detector benchmark, decode parity CPU/GPU, crop geometry at frame edges | pass |
| `_process_detector` with a stub VLM: 3 crop modes × CPU/GPU, skip path, lock never left held, alert streak untouched on skip | pass |
| All pipeline routes via `TestClient` (scratch settings file): GET, health checks, bad class (400), failed GPU save leaves settings unchanged, success persists, live → 409, all-VLM-only unloads detector, `start_live` 503 without detector, frame 404/200, generic `/settings` ignores pipeline keys | pass |
| Live app: 4 device × model health checks | pass |
| Live app: GPU detector session on the real camera | pass (empty scene → all skipped) |
| Real VLM on a photo through all crop modes (separate process, direct call to the running TRT server) | pass |
| JS syntax (`node --check`) | pass |
| **Not verified:** pages rendered in a browser (Pipeline tab, detection cards, lightbox, pinned threat); a live camera frame with a real target; `moondream2-hf` end to end | open |

Test settings writes used a scratch `SETTINGS_FILE`; the one live session that persisted settings was restored afterwards (the only
remaining difference is that the 16 pipeline keys now exist with defaults, and `detector_max_boxes` was reset to the new default 0).

---

## 12. Known issues and limits

- **`moondream2` (GGUF) never worked through the chat API.** Found while testing all models through the pipeline: every request returned
  HTTP 400 `Failed to tokenize prompt` (`/props` shows `chat_template: "vicuna"`, `/apply-template` returns the prompt `"vicuna"`;
  text-only requests produce garbage). The GGUF's embedded template is a legacy name, not Jinja, so no image marker is emitted. Fix prepared:
  `templates/moondream2.jinja` (`<__media__>\n\nQuestion: <system+user>\n\nAnswer:`) referenced by `chat_template_override`, plus a
  `\n\nQuestion:` stop token. Template rendering verified with jinja2; **verified after restart**: direct requests return real answers, and the detector pipeline ran union (1.7 s, 1 call) and independent (5.5 s, 4 calls) on the 4-person photo.

- `moondream2-hf` cannot run until cuBLAS initialisation works (§8.2).
- Independent mode costs one sequential VLM call per judged box (≈ 0.5 s each with Qwen TRT); the cap of 10 bounds the worst case at
  several seconds per frame, during which the queue grows (existing unbounded-queue behaviour).
- GPU detector shares the GPU with the VLM inside the lock: a detection waits for an in-flight VLM call. CPU detector avoids this but
  costs ~130–160 ms of CPU per frame.
- When the camera has no viewers it idles, so a health check run with no open video page uses a blank image (`frame_used:false`).
- Detector/pipeline settings are not part of `/settings` export/import.
- The pipeline setting applies per use case, but the detector device/model/confidence/boxes-per-frame are global.
- Engines must be rebuilt after JetPack/TensorRT upgrades and cannot be built next to a loaded VLM.
- The hf server pre-initialises cuBLAS and logs memory before warm-up (added while diagnosing); harmless but the underlying issue is
  environmental.

---

## 13. Operations

- Start: `bash start.sh` from a **plain terminal**. It contains `pkill -f claude`, which kills any Claude Code session that launches
  it (this ended the assistant's session twice). The `vscode-server` kill lines were already commented out.
- Build a detector engine: stop the app (or build before the VLM loads), then `bash scripts/build_detector_engine.sh yolo26n`.
- Server logs for external runtimes: `state/trt_server.log`, `state/hf_server.log`.
- Detector status: `GET /settings/pipeline`, `GET /system`, `GET /status` (`skipped_count`, `avg_detector_ms`).

---

## 14. Change list

New: `api/detect/{__init__,coco,yolo,cpu_backend,gpu_backend,crop,manager}.py`, `api/routes/pipeline.py`,
`hf_server/{__init__,__main__,app}.py`, `scripts/build_detector_engine.sh`, `static/js/features/pipeline.js`, `Technical.md`,
`models/Detector/*` and `models/Moondream2-HF/*` (gitignored).

Modified: `api/config.py`, `api/routes/{settings,sessions,status,system}.py`, `api/live/{pipeline,history}.py`, `api/{state,session}.py`,
`api/inference/{manager,client}.py`, `main.py`, `models.json`, `static/index.html`, `static/js/core/fetch.js`,
`static/js/features/{results,live,tabs,settings}.js`, `static/js/main.js`, `static/css/{components,camera}.css`, `CLAUDE.md`, `README.md`.
