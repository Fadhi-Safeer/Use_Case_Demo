import httpx
from api.constants import INFERENCE_TIMEOUT, LLAMA_SERVER_URL
from api.runtime import cfg


def _active_cfg() -> dict:
    from api import state
    mm = state.model_manager
    if mm and mm.active_id:
        return mm.active_config()
    # Fallback when model_manager not yet initialised (e.g. during startup)
    return {
        "system_prefix": "/no_think",
        "stop_tokens":   ["<|im_end|>", "<|endoftext|>", "</s>"],
        "think_regex":   "<think>.*?</think>",
    }


def _think_pattern():
    from api import state
    mm = state.model_manager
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


async def query(frame_b64: str, prompt: str, system_prompt: str = None) -> str:
    num_predict = int(cfg("num_predict"))
    image_url = f"data:image/jpeg;base64,{frame_b64}"

    acfg = _active_cfg()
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
        async with httpx.AsyncClient() as client:
            resp = await client.post(
                f"{LLAMA_SERVER_URL}/v1/chat/completions",
                json=payload,
                timeout=INFERENCE_TIMEOUT,
            )
        resp.raise_for_status()
        data = resp.json()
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
