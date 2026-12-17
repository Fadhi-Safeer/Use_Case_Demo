#!/usr/bin/env bash
# Build a FP16 TensorRT engine for the GPU detector. Run from anywhere; repo-relative.
#   scripts/build_detector_engine.sh [yolov8n|yolo26n]     (default: yolov8n)
# Engines are device/TensorRT-version specific, so they are not committed (models/ is gitignored).
# Rebuild after any JetPack/TensorRT upgrade. Build is memory hungry: do it before the VLM loads
# (or with the app stopped). ONNX files must be exported with end2end=False (raw 1x84x8400 head):
#   python3 -c "from ultralytics import YOLO; YOLO('yolo26n.pt').export(format='onnx', imgsz=640, opset=17, simplify=True, end2end=False)"
set -euo pipefail
cd "$(dirname "$0")/.."
NAME="${1:-yolov8n}"
/usr/src/tensorrt/bin/trtexec \
  --onnx="models/Detector/${NAME}.onnx" \
  --saveEngine="models/Detector/${NAME}_fp16.engine" \
  --fp16 --memPoolSize=workspace:512
echo "engine written: models/Detector/${NAME}_fp16.engine"
