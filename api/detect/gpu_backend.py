"""TensorRT detector backend. CUDA memory/stream via ctypes on the system libcudart
(CUDA 12.6) — the venv's cuda-bindings targets CUDA 13, so it is deliberately not used."""
import ctypes

import numpy as np

_CUDART_CANDIDATES = (
    "/usr/local/cuda-12.6/lib64/libcudart.so.12",
    "/usr/local/cuda/lib64/libcudart.so",
    "libcudart.so.12",
)
_H2D, _D2H = 1, 2   # cudaMemcpyKind


def _load_cudart():
    last = None
    for name in _CUDART_CANDIDATES:
        try:
            return ctypes.CDLL(name)
        except OSError as exc:
            last = exc
    raise RuntimeError(f"libcudart not found: {last}")


class GpuBackend:
    device = "gpu"

    def __init__(self, engine_path: str):
        import tensorrt as trt   # lazy: only needed when GPU mode is selected

        self._cu = _load_cudart()
        self._stream = ctypes.c_void_p()
        self._ptrs = []
        self._engine = self._ctx = None
        self._check(self._cu.cudaStreamCreate(ctypes.byref(self._stream)), "cudaStreamCreate")
        try:
            logger = trt.Logger(trt.Logger.WARNING)
            self._runtime = trt.Runtime(logger)
            with open(engine_path, "rb") as f:
                self._engine = self._runtime.deserialize_cuda_engine(f.read())
            if self._engine is None:
                raise RuntimeError("engine deserialisation failed (rebuild with scripts/build_detector_engine.sh)")
            self._ctx = self._engine.create_execution_context()

            self._in_name = self._out_name = None
            self._bufs = {}
            for i in range(self._engine.num_io_tensors):
                name = self._engine.get_tensor_name(i)
                shape = tuple(self._engine.get_tensor_shape(name))
                dtype = np.dtype(trt.nptype(self._engine.get_tensor_dtype(name)))
                nbytes = int(np.prod(shape)) * dtype.itemsize
                ptr = ctypes.c_void_p()
                self._check(self._cu.cudaMalloc(ctypes.byref(ptr), ctypes.c_size_t(nbytes)), "cudaMalloc")
                self._ptrs.append(ptr)
                self._ctx.set_tensor_address(name, ptr.value)
                self._bufs[name] = (ptr, shape, dtype, nbytes)
                if self._engine.get_tensor_mode(name) == trt.TensorIOMode.INPUT:
                    self._in_name = name
                else:
                    self._out_name = name
            if self._in_name is None or self._out_name is None:
                raise RuntimeError("engine must have one input and one output tensor")
        except Exception:
            self.close()
            raise

    def _check(self, code, what):
        if code != 0:
            raise RuntimeError(f"{what} failed (cuda error {code})")

    def infer(self, blob):
        in_ptr, in_shape, in_dtype, in_bytes = self._bufs[self._in_name]
        host_in = np.ascontiguousarray(blob, dtype=in_dtype)
        if host_in.nbytes != in_bytes:
            raise RuntimeError(f"input size {host_in.shape} != engine {in_shape}")
        self._check(self._cu.cudaMemcpy(in_ptr, host_in.ctypes.data_as(ctypes.c_void_p),
                                        ctypes.c_size_t(in_bytes), _H2D), "cudaMemcpy H2D")
        if not self._ctx.execute_async_v3(self._stream.value):
            raise RuntimeError("TensorRT execute_async_v3 failed")
        self._check(self._cu.cudaStreamSynchronize(self._stream), "cudaStreamSynchronize")
        out_ptr, out_shape, out_dtype, out_bytes = self._bufs[self._out_name]
        host_out = np.empty(out_shape, dtype=out_dtype)
        self._check(self._cu.cudaMemcpy(host_out.ctypes.data_as(ctypes.c_void_p), out_ptr,
                                        ctypes.c_size_t(out_bytes), _D2H), "cudaMemcpy D2H")
        return host_out.astype(np.float32, copy=False)

    def close(self):
        self._ctx = None
        self._engine = None
        for ptr in self._ptrs:
            try:
                self._cu.cudaFree(ptr)
            except Exception:
                pass
        self._ptrs = []
        if getattr(self, "_stream", None) and self._stream.value:
            try:
                self._cu.cudaStreamDestroy(self._stream)
            except Exception:
                pass
            self._stream = ctypes.c_void_p()
