"""Private provider configuration and bounded OpenAI-compatible streaming."""
import asyncio
import json
import logging
import os
from dataclasses import dataclass, field
from pathlib import Path
from urllib.parse import urlparse
import httpx

log = logging.getLogger("voicemint.providers")
ENDPOINTS = {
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
    if not isinstance(entries, list) or not entries or len(entries) > 2:
        raise ValueError("Select one or two approved providers")
    for e in entries:
        name, model, key = e["name"], e["model"], e["key"]
        if name not in ENDPOINTS or not isinstance(model,str) or not model.strip() or not isinstance(key,str) or not key.strip():
            raise ValueError("Invalid provider configuration")
        if name == "openrouter" and not (model == "openrouter/free" or model.endswith(":free")):
            raise ValueError("OpenRouter fallback must use a free model in this pilot")
        result.append(Provider(name, model.strip(), ENDPOINTS[name], key.strip()))
    if [p.name for p in result] not in [["gemini"], ["gemini","openrouter"]]:
        raise ValueError("Gemini must be primary; OpenRouter is optional fallback")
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
    if provider.name == "gemini":
        payload["reasoning_effort"] = "low"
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

async def stream_routed(messages, routes=None):
    routes = configured() if routes is None else routes
    for p in routes:
        sent = False
        stream = stream_one(p,messages)
        try:
            async with asyncio.timeout(8 if p.external else 25):
                first = await anext(stream)
            sent = True
            log.info("LLM provider selected: %s",p.name)
            yield first
            async for token in stream:
                yield token
            return
        except Exception as exc:
            # Never send a second provider the turn once text was emitted.
            log.warning("LLM provider %s failed: %s (HTTP status: %s)", p.name, type(exc).__name__, getattr(getattr(exc, "response", None), "status_code", None))
            if sent:
                raise RuntimeError("Provider interrupted an active response") from None
        finally:
            await stream.aclose()
    raise RuntimeError("No configured provider returned a response")
