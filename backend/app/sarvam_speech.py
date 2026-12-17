"""Optional Indian voice using Sarvam Bulbul, separate private configuration."""
import asyncio
import json
import logging
import os
import time
from dataclasses import dataclass, field
from pathlib import Path
import httpx
from app import cloud_speech

CONFIG="/app/.sarvam-config.json"
URL="https://api.sarvam.ai/text-to-speech/stream"
MODEL="bulbul:v4-flash"
SPEAKER="simran_en_customer"
RATE=24000
log=logging.getLogger("uvicorn.error")

@dataclass(frozen=True)
class Sarvam:
    key:str=field(repr=False)

def configured():
    path=Path(os.getenv("VOICE_SARVAM_CONFIG",CONFIG))
    if not path.is_file(): return None
    config=json.loads(path.read_text())
    if not isinstance(config.get("key"),str) or not config["key"].strip():
        raise ValueError("Invalid Sarvam configuration")
    return Sarvam(config["key"])

def public_config():
    return {"provider":"sarvam","model":MODEL,"speaker":SPEAKER,"locale":"en-IN"} if configured() else None

def args(engine,text):
    return dict(headers={"api-subscription-key":engine.key,"Accept":"audio/pcm"},
                json={"text":text,"language_code":"en-IN","model":MODEL,"speaker":SPEAKER,
                      "output_audio_codec":"linear16","speech_sample_rate":RATE,"pace":1.0})

def validate(response):
    response.raise_for_status()
    if "audio/pcm" not in response.headers.get("content-type","").lower():
        raise ValueError("Unexpected Sarvam audio format")

def synthesize(engine,text):
    with httpx.Client(timeout=httpx.Timeout(20,connect=5)) as client:
        response=client.post(URL,**args(engine,text))
        validate(response)
        return cloud_speech.wrap_wav(response.content)

async def open_stream(engine,text):
    for attempt in range(2):
        client=httpx.AsyncClient(timeout=httpx.Timeout(10,connect=4))
        response=None
        started=time.monotonic()
        try:
            response=await client.send(client.build_request("POST",URL,**args(engine,text)),stream=True)
            validate(response)
            iterator=response.aiter_bytes(chunk_size=4800)
            first=await anext(iterator)
            if not first: raise StopAsyncIteration()
            log.info("VoiceMint Sarvam first audio: attempt=%d elapsed_ms=%d",attempt+1,round((time.monotonic()-started)*1000))
        except BaseException as exc:
            if response is not None: await response.aclose()
            await client.aclose()
            if not isinstance(exc,Exception): raise
            log.warning("VoiceMint Sarvam failed: attempt=%d status=%s reason=%s",attempt+1,cloud_speech.error_status(exc),type(exc).__name__)
            if attempt==0 and cloud_speech.retryable(exc):
                delay=0.25
                if isinstance(exc,httpx.HTTPStatusError): delay=max(delay,float(exc.response.headers.get("Retry-After","0")))
                await asyncio.sleep(delay)
                continue
            raise
        async def stream():
            try:
                yield first
                async for chunk in iterator: yield chunk
            finally:
                await response.aclose()
                await client.aclose()
        return stream()
