import base64

import httpx
from api.inference.backend import chat_completion
from api.inference import trt_client
from api.inference.manager import EXTERNAL_RUNTIMES, runtime_of
from api.config import cfg
from api.model_params import get_params


def _active_mm():
    from api import state
    return state.model_manager


def _active_runtime() -> str:
    mm = _active_mm()
    if mm and mm.active_id:
        return runtime_of(mm.catalog, mm.active_id)
    return "gguf"


def _active_cfg() -> dict:
    mm = _active_mm()
    if mm and mm.active_id:
        return mm.active_config()
    # Fallback when model_manager not yet initialised (e.g. during startup)
    return {
        "system_prefix": "/no_think",
        "stop_tokens":   ["<|im_end|>", "<|endoftext|>", "</s>"],
        "think_regex":   "<think>.*?</think>",
    }


def _think_pattern():
    mm = _active_mm()
    if mm and mm.active_id:
        return mm.think_pattern()
    import re
    return re.compile(r"<think>.*?</think>", re.DOTALL)


def _prepend_prefix(system_prompt: str, prefix: str) -> str:
    if not prefix:
        return system_prompt
    if system_prompt.startswith(prefix):
        return system_prompt
    return f"{prefix} {system_prompt}" if system_prompt else prefix


async def _query_gguf(acfg: dict, frame_jpg: bytes, prompt: str, system_prompt: str) -> str:
    num_predict = get_params().get("num_predict", int(cfg("num_predict")))
    frame_b64 = base64.b64encode(frame_jpg).decode("utf-8")
    image_url = f"data:image/jpeg;base64,{frame_b64}"

    sys_content = system_prompt if system_prompt is not None else ""
    sys_content = _prepend_prefix(sys_content, acfg.get("system_prefix", ""))

    payload = {
        "messages": [
            {
                "role": "system",
                "content": sys_content,
            },
            {
                "role": "user",
                "content": [
                    {"type": "image_url", "image_url": {"url": image_url}},
                    {"type": "text", "text": prompt},
                ],
            },
        ],
        "max_tokens": num_predict,
        "temperature": 0.1,
        "repeat_penalty": 1.3,
        "stop": acfg.get("stop_tokens", ["<|im_end|>", "<|endoftext|>", "</s>"]) + ["\n\n"],
        "stream": False,
    }

    try:
        data = await chat_completion(payload)
        text = data["choices"][0]["message"]["content"]
    except httpx.ConnectError:
        return "[ERROR] llama-server not running. Start it first."
    except httpx.TimeoutException:
        return "[TIMEOUT] Inference exceeded 30s"
    except Exception as e:
        return f"[ERROR] {str(e)}"

    for tok in acfg.get("stop_tokens", []):
        text = text.replace(tok, "")
    pat = _think_pattern()
    if pat:
        text = pat.sub("", text)
    return text.strip()


async def _query_trt(frame_jpg: bytes, prompt: str, system_prompt: str) -> str:
    mm = _active_mm()
    base_url = mm.base_url()
    params = get_params()
    text = await trt_client.infer(base_url, frame_jpg, prompt, params,
                                   system_prompt=system_prompt or "")
    return text.strip()


async def query(frame_jpg: bytes, prompt: str, system_prompt: str = None) -> str:
    """frame_jpg: resized JPEG bytes (already sized per active model's image_size)."""
    if _active_runtime() in EXTERNAL_RUNTIMES:      # "trt" and "hf" share the /infer contract
        return await _query_trt(frame_jpg, prompt, system_prompt)
    return await _query_gguf(_active_cfg(), frame_jpg, prompt, system_prompt)
