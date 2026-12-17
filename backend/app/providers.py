"""Private provider configuration and bounded OpenAI-compatible streaming."""
import asyncio
import json
import logging
import os
import time
from dataclasses import dataclass, field
from pathlib import Path
from urllib.parse import urlparse
import httpx

log = logging.getLogger("uvicorn.error")
ENDPOINTS = {
    "openai": "https://api.openai.com/v1",
    "gemini": "https://generativelanguage.googleapis.com/v1beta/openai",
    "openrouter": "https://openrouter.ai/api/v1",
}
CONFIG = "/app/.provider-config.json"

@dataclass(frozen=True)
class Provider:
    name: str
    model: str
    base_url: str
    key: str = field(repr=False)
    @property
    def external(self):
        return urlparse(self.base_url).hostname not in {"ollama", "localhost", "127.0.0.1", "::1"}

def from_config(data):
    result = []
    entries = data["providers"]
    if not isinstance(entries, list) or not entries or len(entries) > 3:
        raise ValueError("Select one to three approved providers")
    for e in entries:
        name, model, key = e["name"], e["model"], e["key"]
        if name not in ENDPOINTS or not isinstance(model,str) or not model.strip() or not isinstance(key,str) or not key.strip():
            raise ValueError("Invalid provider configuration")
        if name == "openai" and model != "gpt-4o-mini":
            raise ValueError("Only explicitly approved GPT-4o Mini is enabled")
        if name == "openrouter" and not (model == "openrouter/free" or model.endswith(":free")):
            raise ValueError("OpenRouter fallback must use a free model in this pilot")
        result.append(Provider(name, model.strip(), ENDPOINTS[name], key.strip()))
    if [p.name for p in result] not in [["gemini"], ["gemini","openrouter"], ["openai"], ["openai","gemini"], ["openai","openrouter"], ["openai","gemini","openrouter"]]:
        raise ValueError("Use approved provider priority: OpenAI, Gemini, OpenRouter")
    return result

def configured():
    path = Path(os.getenv("VOICE_PROVIDER_CONFIG", CONFIG))
    if path.is_file():
        return from_config(json.loads(path.read_text()))
    return [Provider("configured", os.getenv("LLM_MODEL","qwen2.5:3b"),
                     os.getenv("LLM_BASE_URL","http://127.0.0.1:11434/v1").rstrip("/"),
                     os.getenv("LLM_API_KEY",""))]

def public_config():
    return [{"name": p.name, "model": p.model, "external": p.external} for p in configured()]

async def stream_one(provider, messages):
    headers = {"Accept":"text/event-stream"}
    if provider.key:
        headers["Authorization"] = "Bearer " + provider.key
    payload = {"model":provider.model, "messages":messages, "stream":True,
               "temperature":0.35, "max_tokens":512}
    if provider.name == "openai":
        payload.pop("max_tokens")
        payload["max_completion_tokens"] = 128
        payload["store"] = False
    if provider.name == "gemini" and provider.model != "gemini-3.5-flash-lite":
        payload["reasoning_effort"] = "low"
    # Flash-Lite defaults to minimal thinking. Let the model use that lower-latency default.
    emitted = 0
    completed = False
    async with asyncio.timeout(25 if provider.external else 45):
        async with httpx.AsyncClient(timeout=httpx.Timeout(12 if provider.external else 20,connect=4)) as client:
            async with client.stream("POST",provider.base_url+"/chat/completions",headers=headers,json=payload) as response:
                response.raise_for_status()
                async for line in response.aiter_lines():
                    if not line.startswith("data:"):
                        continue
                    data = line[5:].strip()
                    if data=="[DONE]":
                        completed = True
                        break
                    obj = json.loads(data)
                    if obj.get("error"):
                        raise RuntimeError("Provider stream error")
                    choices = obj.get("choices") or []
                    if not choices:
                        continue
                    choice = choices[0]
                    token = choice.get("delta",{}).get("content")
                    if isinstance(token,str) and token:
                        token = token[:1400-emitted]
                        emitted += len(token)
                        yield token
                    if choice.get("finish_reason") == "length":
                        raise RuntimeError("Provider response reached token limit")
                    if choice.get("finish_reason") == "stop":
                        completed = True
                        break
                    if emitted >= 1400:
                        completed = True
                        break
    if not emitted or not completed:
        raise RuntimeError("Provider returned no complete spoken response")

def response_budget(provider, has_fallback):
    # One short sentence is much cheaper than an unbounded wait for a spoken reply.
    if not provider.external:
        return 45.0
    if provider.name == "openai":
        return 4.0 if has_fallback else 7.0
    if provider.name == "gemini":
        return 3.5 if has_fallback else 7.0
    return 5.0

async def stream_routed(messages, routes=None):
    routes = configured() if routes is None else routes
    for index, p in enumerate(routes):
        parts = []
        started = time.monotonic()
        budget = response_budget(p, index < len(routes)-1)
        stream = stream_one(p,messages)
        try:
            # The sales prompt requests one short sentence. Buffer this small reply
            # until the provider confirms completion, so a failed partial response
            # never gets spoken and fallback remains safe.
            async with asyncio.timeout(budget):
                async for token in stream:
                    if not parts:
                        log.info("VoiceMint LLM first token: provider=%s elapsed_ms=%d",p.name,round((time.monotonic()-started)*1000))
                    parts.append(token)
            answer = "".join(parts).strip()
            if not answer:
                raise RuntimeError("Empty model response")
        except Exception as exc:
            log.warning("VoiceMint LLM failed: provider=%s elapsed_ms=%d reason=%s status=%s",
                        p.name,round((time.monotonic()-started)*1000),type(exc).__name__,
                        getattr(getattr(exc,"response",None),"status_code",None))
            continue
        finally:
            await stream.aclose()
        log.info("VoiceMint LLM selected: provider=%s elapsed_ms=%d",p.name,round((time.monotonic()-started)*1000))
        yield answer
        return
    raise RuntimeError("No configured provider returned a complete response")
