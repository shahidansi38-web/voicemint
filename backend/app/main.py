from pathlib import Path
from typing import Literal
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import Response, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
from starlette.concurrency import run_in_threadpool
import base64
import binascii
import hmac
import logging
import json
from urllib.parse import urlparse
import os
import time
from . import agent, speech, providers, cloud_speech, sarvam_speech

log = logging.getLogger("voicemint")
app = FastAPI(title="VoiceMint AI Lab", version="0.5.0")
@app.middleware("http")
async def protect_lab(request: Request, call_next):
    # Local developer mode may omit credentials; deployment requires both.
    username = os.getenv("LAB_USERNAME", "")
    password = os.getenv("LAB_PASSWORD", "")
    if request.url.path != "/api/health" and (username or password):
        expected = f"{username}:{password}".encode()
        try:
            scheme, value = request.headers.get("authorization", "").split(" ", 1)
            credential = base64.b64decode(value, validate=True) if scheme.lower() == "basic" else b""
        except (ValueError, binascii.Error):
            credential = b""
        if not username or not password or not hmac.compare_digest(credential, expected):
            return Response(status_code=401, headers={"WWW-Authenticate": 'Basic realm="VoiceMint Lab"', "Cache-Control": "no-store"})
    response = await call_next(request)
    response.headers["Cache-Control"] = "no-store"
    response.headers["X-Content-Type-Options"] = "nosniff"
    return response

MAX_AUDIO = 8 * 1024 * 1024
Market = Literal["IN", "US", "AE"]
Voice = Literal["warm", "executive", "british", "indian"]

class Message(BaseModel):
    role: Literal["user", "assistant"]
    content: str = Field(min_length=1, max_length=2000)

class Turn(BaseModel):
    market: Market = "IN"
    history: list[Message] = Field(default_factory=list, max_length=20)
    message: str = Field(min_length=1, max_length=2000)

class Speak(BaseModel):
    voice: Voice = "warm"
    text: str = Field(min_length=1, max_length=1500)

@app.get("/api/health")
def health():
    return {"status": "running", "version": app.version, "mode": "browser_lab",
            "telephone_enabled": False, "llm_model": providers.configured()[0].model,
            "speech_models": {**cloud_speech.public_config(), "indian_voice": sarvam_speech.public_config()},
            "note": "Process health only; run the model smoke test before accepting the deployment."}

@app.get("/api/readiness")
def readiness():
    import httpx
    primary = providers.configured()[0]
    base = primary.base_url
    headers = {}
    if primary.key:
        headers["Authorization"] = "Bearer " + primary.key
    try:
        with httpx.Client(timeout=3) as client:
            response = client.get(base + "/models", headers=headers)
            response.raise_for_status()
            names = {x["id"] for x in response.json()["data"]}
        llm_ready = primary.model in names
    except Exception:
        llm_ready = False
    loaded = speech.loaded_models()
    return {"llm_listed": llm_ready, **loaded,
            "note": "Model presence is not end-to-end validation; run smoke.py."}

@app.get("/api/config")
def config():
    routes = providers.public_config()
    return {"markets": agent.MARKETS, "voices": list(agent.VOICES) + (["indian"] if sarvam_speech.configured() else []), "opening": agent.OPENING,
            "market_openings": {"IN":agent.INDIA_OPENING,"US":agent.OPENING,"AE":agent.OPENING},
            "market_agents": {"IN":"Ananya","US":"Alex","AE":"Alex"},
            "indian_voice": sarvam_speech.public_config(),
            "external_inference": any(p["external"] for p in routes),
            "model": routes[0]["model"], "providers": routes, "speech": cloud_speech.public_config()}

@app.post("/api/turn")
def turn(body: Turn):
    started = time.monotonic()
    try:
        result, ended = agent.reply(body.market, [m.model_dump() for m in body.history], body.message)
    except Exception:
        log.exception("LLM request failed")
        raise HTTPException(503, "Language model unavailable. Check the configured provider and model name.")
    return {"text": result, "ended": ended, "llm_ms": round((time.monotonic()-started)*1000)}

@app.post("/api/turn-stream")
async def turn_stream(body: Turn, request: Request):
    def event(kind, **fields):
        return json.dumps({"event":kind, **fields}, ensure_ascii=False) + "\n"

    async def generate():
        started = time.monotonic()
        if agent.is_stop(body.message):
            yield event("speech", text=agent.STOP)
            yield event("done", ended=True, llm_ms=0)
            return
        chunker = agent.SpeechChunks()
        try:
            async for delta in agent.stream_reply(body.market, [m.model_dump() for m in body.history], body.message):
                if await request.is_disconnected():
                    return
                for chunk in chunker.feed(delta):
                    yield event("speech", text=chunk)
            final = chunker.finish()
            if final:
                yield event("speech", text=final)
            yield event("done", ended=False, llm_ms=round((time.monotonic()-started)*1000))
        except Exception:
            log.exception("Language model stream failed")
            yield event("error", message="Language model stream failed. Check the configured endpoint and model.")

    return StreamingResponse(generate(), media_type="application/x-ndjson",
                             headers={"Cache-Control": "no-store", "X-Accel-Buffering": "no"})

@app.post("/api/transcribe")
async def transcribe(request: Request):
    chunks = bytearray()
    async for chunk in request.stream():
        chunks.extend(chunk)
        if len(chunks) > MAX_AUDIO:
            raise HTTPException(413, "Audio exceeds 8 MB")
    if not chunks:
        raise HTTPException(400, "No audio")
    try:
        engine = cloud_speech.configured()
        if engine:
            result = await run_in_threadpool(cloud_speech.transcribe, engine, bytes(chunks))
        else:
            result = await run_in_threadpool(speech.transcribe, bytes(chunks))
    except Exception:
        log.warning("Speech recognition failed")
        raise HTTPException(503, "Speech recognition unavailable. Check speech provider and audio format.")
    return {"text": result}

@app.post("/api/speak")
def speak(body: Speak):
    if body.voice == "indian":
        indian = sarvam_speech.configured()
        if not indian: raise HTTPException(409,"Indian voice not configured")
        try:
            result = sarvam_speech.synthesize(indian, body.text)
        except Exception as exc:
            log.warning("Sarvam speech unavailable: status=%s reason=%s",cloud_speech.error_status(exc),type(exc).__name__)
            raise HTTPException(503,"Indian voice unavailable")
        return Response(result,media_type="audio/wav")
    try:
        engine = cloud_speech.configured()
        result = cloud_speech.synthesize(engine, body.text, body.voice) if engine else speech.synthesize(body.text, body.voice)
    except Exception:
        log.warning("Speech synthesis failed")
        raise HTTPException(503, "Speech synthesis unavailable. Check configured speech provider.")
    return Response(result, media_type="audio/wav", headers={"Cache-Control": "no-store"})

@app.post("/api/speak-stream")
async def speak_stream(body: Speak):
    if body.voice == "indian":
        indian = sarvam_speech.configured()
        if not indian: raise HTTPException(409,"Indian voice not configured")
        try:
            audio = await sarvam_speech.open_stream(indian,body.text)
        except Exception as exc:
            log.warning("Sarvam stream unavailable: status=%s reason=%s",cloud_speech.error_status(exc),type(exc).__name__)
            raise HTTPException(503,"Indian voice unavailable")
        return StreamingResponse(audio,media_type="application/octet-stream",headers={"X-Audio-Rate":"24000","X-Accel-Buffering":"no"})
    engine = cloud_speech.configured()
    if not engine:
        raise HTTPException(409, "Streaming cloud speech is not configured")
    try:
        audio = await cloud_speech.open_stream(engine,body.text,body.voice)
    except Exception as exc:
        log.warning("Cloud speech stream unavailable: status=%s reason=%s",cloud_speech.error_status(exc),type(exc).__name__)
        raise HTTPException(503,"Streaming speech unavailable")
    return StreamingResponse(audio,media_type="application/octet-stream",
                             headers={"X-Audio-Rate":"24000","X-Accel-Buffering":"no"})

# Intentionally no dialer, contact imports, third-party calls, or recording storage.
static = Path(os.getenv("STATIC_DIR", "/app/frontend/dist"))
if (static / "index.html").is_file():
    app.mount("/", StaticFiles(directory=static, html=True), name="frontend")
