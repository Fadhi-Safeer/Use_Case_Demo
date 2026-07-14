import httpx

from api.config import INFERENCE_TIMEOUT


async def infer(base_url: str, frame_jpg: bytes, prompt: str, params: dict,
                 system_prompt: str = "") -> str:
    """POST multipart to TRT vlm_server /infer. Returns model output text or an
    [ERROR]/[TIMEOUT] sentinel string (mirrors api/inference/client.py's contract)."""
    data = {
        "query":       prompt,
        "system":      system_prompt or "",
        "max_tokens":  str(params.get("max_tokens", 128)),
        "temperature": str(params.get("temperature", 1.0)),
        "top_p":       str(params.get("top_p", 1.0)),
        "top_k":       str(params.get("top_k", 50)),
    }
    files = {"image": ("frame.jpg", frame_jpg, "image/jpeg")}

    try:
        async with httpx.AsyncClient() as client:
            resp = await client.post(
                f"{base_url}/infer",
                data=data,
                files=files,
                timeout=INFERENCE_TIMEOUT,
            )
        resp.raise_for_status()
        return resp.json().get("output", "")
    except httpx.ConnectError:
        return "[ERROR] vlm_server (TRT) not running. Start it first."
    except httpx.TimeoutException:
        return f"[TIMEOUT] Inference exceeded {INFERENCE_TIMEOUT}s"
    except Exception as e:
        return f"[ERROR] {str(e)}"
