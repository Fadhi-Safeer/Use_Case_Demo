import cv2


class CpuBackend:
    device = "cpu"

    def __init__(self, onnx_path: str):
        self.net = cv2.dnn.readNetFromONNX(onnx_path)
        self.net.setPreferableBackend(cv2.dnn.DNN_BACKEND_OPENCV)
        self.net.setPreferableTarget(cv2.dnn.DNN_TARGET_CPU)

    def infer(self, blob):
        self.net.setInput(blob)
        return self.net.forward()

    def close(self):
        self.net = None
