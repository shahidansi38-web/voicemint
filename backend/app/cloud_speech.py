"""Opt-in Deepgram speech engine. Secrets stay server-side; no silent cloud fallback."""
import io
import asyncio
import logging
import time
import json
import os
from dataclasses import dataclass, field
from pathlib import Path
import wave
import httpx

CONFIG = "/app/.speech-config.json"
BASE = "https://api.deepgram.com/v1"
VOICES = {"warm":"aura-2-thalia-en","executive":"aura-2-orion-en","british":"aura-2-pandora-en"}
RATE = 24000
log = logging.getLogger("uvicorn.error")

@dataclass(frozen=True)
class Deepgram:
    key: str = field(repr=False)

def configured():
    path = Path(os.getenv("VOICE_SPEECH_CONFIG",CONFIG))
    if not path.is_file():
        return None
    config = json.loads(path.read_text())
    if config.get("engine") != "deepgram" or not str(config.get("key","")).strip():
        raise ValueError("Invalid speech configuration")
    return Deepgram(config["key"])

def headers(engine):
    return {"Authorization":"Token "+engine.key}

def public_config():
    if configured():
        return {"engine":"deepgram","stt":"nova-3","tts":"Aura-2","external_audio":True,"streaming_tts":True}
    return {"engine":"local","stt":os.getenv("WHISPER_MODEL","small.en"),"tts":"Kokoro-82M","external_audio":False,"streaming_tts":False}

def wav_duration(data):
    with wave.open(io.BytesIO(data)) as audio:
        if audio.getnchannels()!=1 or audio.getsampwidth()!=2 or audio.getframerate() not in (8000,16000,22050,24000,32000,44100,48000,96000):
            raise ValueError("Expected mono PCM16 WAV")
        duration=audio.getnframes()/audio.getframerate()
        if not 0 < duration <=35:
            raise ValueError("Expected between zero and 35 seconds of audio")
        if len(audio.readframes(audio.getnframes()))!=audio.getnframes()*2:
            raise ValueError("Incomplete WAV")
        return duration

def transcribe(engine, audio):
    wav_duration(audio)
    with httpx.Client(timeout=httpx.Timeout(20,connect=5)) as client:
        response=client.post(BASE+"/listen", params={"model":"nova-3","language":"en","smart_format":"true"},
                             headers={**headers(engine),"Content-Type":"audio/wav"},content=audio)
        response.raise_for_status()
        return response.json()["results"]["channels"][0]["alternatives"][0]["transcript"].strip()

def tts_args(engine,text,profile):
    return dict(params={"model":VOICES[profile],"encoding":"linear16","container":"none","sample_rate":RATE},
                headers=headers(engine),json={"text":text})

def wrap_wav(pcm):
    if not pcm or len(pcm)%2:
        raise ValueError("Invalid PCM response")
    out=io.BytesIO()
    with wave.open(out,"wb") as audio:
        audio.setnchannels(1); audio.setsampwidth(2); audio.setframerate(RATE); audio.writeframes(pcm)
    return out.getvalue()

def synthesize(engine,text,profile):
    with httpx.Client(timeout=httpx.Timeout(25,connect=5)) as client:
        response=client.post(BASE+"/speak",**tts_args(engine,text,profile))
        response.raise_for_status()
        return wrap_wav(response.content)

def retryable(exc):
    if isinstance(exc,httpx.HTTPStatusError):
        if exc.response.status_code not in {408,429,500,502,503,504}:
            return False
        try:
            return float(exc.response.headers.get("Retry-After","0")) <= 1.0
        except ValueError:
            return False
    return isinstance(exc,(httpx.TransportError,TimeoutError)) or isinstance(exc,StopAsyncIteration)

def error_status(exc):
    return getattr(getattr(exc,"response",None),"status_code",None)

async def open_stream(engine,text,profile):
    # Retry at most once, only before the browser receives any audio.
    for attempt in range(2):
        client=httpx.AsyncClient(timeout=httpx.Timeout(8,connect=4))
        response=None
        started=time.monotonic()
        try:
            req=client.build_request("POST",BASE+"/speak",**tts_args(engine,text,profile))
            response=await client.send(req,stream=True)
            response.raise_for_status()
            iterator=response.aiter_bytes(chunk_size=4800)
            first=await anext(iterator)
            if not first:
                raise StopAsyncIteration()
            log.info("VoiceMint Deepgram TTS first audio: attempt=%d elapsed_ms=%d",
                     attempt+1,round((time.monotonic()-started)*1000))
        except BaseException as exc:
            if response is not None:
                await response.aclose()
            await client.aclose()
            if not isinstance(exc,Exception):
                raise
            log.warning("VoiceMint Deepgram TTS failed: attempt=%d status=%s reason=%s elapsed_ms=%d",
                        attempt+1,error_status(exc),type(exc).__name__,round((time.monotonic()-started)*1000))
            if attempt==0 and retryable(exc):
                delay=0.25
                if isinstance(exc,httpx.HTTPStatusError):
                    delay=max(delay,float(exc.response.headers.get("Retry-After","0")))
                await asyncio.sleep(delay)
                continue
            raise
        async def stream():
            try:
                yield first
                async for chunk in iterator:
                    yield chunk
            finally:
                await response.aclose()
                await client.aclose()
        return stream()
