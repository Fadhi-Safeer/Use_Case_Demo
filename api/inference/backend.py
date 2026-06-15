import httpx

from api.config import INFERENCE_TIMEOUT, LLAMA_SERVER_URL


async def chat_completion(payload: dict) -> dict:
    """POST payload to llama-server /v1/chat/completions. Raises on transport/HTTP errors."""
    async with httpx.AsyncClient() as client:
        resp = await client.post(
            f"{LLAMA_SERVER_URL}/v1/chat/completions",
            json=payload,
            timeout=INFERENCE_TIMEOUT,
        )
    resp.raise_for_status()
    return resp.json()
