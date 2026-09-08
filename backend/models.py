"""LLM gateway. Every generation / embedding call flows through NetGuard to the
local Ollama server only, and emits model.started / model.done events so the
dashboard can show *which* model handled *which* phase of a task in real time."""
from __future__ import annotations

import time

from . import config, events, netguard

MODEL_IDS = {k: v["ollama"] for k, v in config.MODELS.items()}


def model_id(key: str) -> str:
    return MODEL_IDS.get(key, config.MODELS[config.DEFAULT_GENERATIVE]["ollama"])


async def chat(key: str, messages: list[dict], *, task: str = "", phase: str = "",
               images: list[str] | None = None, temperature: float = 0.4,
               as_json: bool = False) -> tuple[str, dict]:
    """Run a chat completion. Returns (text, meta). images = list of base64 PNGs.
    as_json=True constrains the local model to emit valid JSON (Ollama grammar)."""
    oid = model_id(key)
    msgs = [dict(m) for m in messages]
    if images:
        # attach images to the final user turn (copy to avoid mutation)
        last = dict(msgs[-1]) if msgs else {"role": "user", "content": ""}
        last["images"] = list(images)
        msgs = msgs[:-1] + [last]
    payload = {"model": oid, "messages": msgs, "stream": False,
               "keep_alive": "10m",
               "options": {"temperature": temperature,
                           # let the model write full files in one reply — the
                           # default (2048) truncates longer code/doc output.
                           "num_predict": 8192}}
    if as_json:
        payload["format"] = "json"
    events.publish("model.started", model=key, model_id=oid, task=task, phase=phase,
                   prompt_tokens=_rough_tokens(messages))
    t0 = time.time()
    try:
        data = await netguard.local_ollama("/api/chat", payload)
    except Exception as e:  # noqa: BLE001
        events.publish("model.error", model=key, task=task, phase=phase, error=str(e)[:300])
        raise
    dt = time.time() - t0
    content = data.get("message", {}).get("content", "")
    meta = {"eval_count": data.get("eval_count"), "seconds": round(dt, 2),
            "model": key, "model_id": oid}
    events.publish("model.done", model=key, model_id=oid, task=task, phase=phase,
                   seconds=round(dt, 2), tokens=data.get("eval_count"))
    return content, meta


async def embed(texts: list[str]) -> list[list[float]]:
    """Local embeddings for KB retrieval (nomic-embed-text)."""
    data = await netguard.local_ollama("/api/embed",
                                       {"model": model_id("embed"), "input": texts})
    return data.get("embeddings", [])


async def local_tags() -> list[dict]:
    data = await netguard.http_request("GET", config.OLLAMA_BASE + "/api/tags",
                                       source="status")
    data.raise_for_status()
    return data.json().get("models", [])


async def local_ps() -> list[dict]:
    try:
        data = await netguard.http_request("GET", config.OLLAMA_BASE + "/api/ps",
                                           source="status")
        data.raise_for_status()
        return data.json().get("models", [])
    except Exception:  # noqa: BLE001
        return []


def _rough_tokens(messages: list[dict]) -> int:
    return sum(len((m.get("content") or "")) // 3 for m in messages) + 16
