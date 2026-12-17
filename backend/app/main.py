from pathlib import Path
from typing import Literal
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
from starlette.concurrency import run_in_threadpool
import logging
import os
import time
from . import agent, speech

log = logging.getLogger("voicemint")
app = FastAPI(title="VoiceMint AI Lab", version="0.1.0")
MAX_AUDIO = 8 * 1024 * 1024
Market = Literal["IN", "US", "AE"]
Voice = Literal["warm", "executive", "british"]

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
            "telephone_enabled": False, "llm_model": os.getenv("LLM_MODEL", "qwen2.5:3b"),
            "speech_models": {"stt": os.getenv("WHISPER_MODEL", "small.en"), "tts": "Kokoro-82M"},
            "note": "Process health only; models load on first use."}

@app.get("/api/config")
def config():
    return {"markets": agent.MARKETS, "voices": list(agent.VOICES), "opening": agent.OPENING}

@app.post("/api/turn")
def turn(body: Turn):
    started = time.monotonic()
    try:
        result, ended = agent.reply(body.market, [m.model_dump() for m in body.history], body.message)
    except Exception:
        log.exception("Local LLM request failed")
        raise HTTPException(503, "Language model unavailable. Check the local model server and model name.")
    return {"text": result, "ended": ended, "llm_ms": round((time.monotonic()-started)*1000)}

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
        result = await run_in_threadpool(speech.transcribe, bytes(chunks))
    except Exception:
        log.exception("Speech recognition failed")
        raise HTTPException(503, "Speech recognition unavailable. Check model installation and audio format.")
    return {"text": result}

@app.post("/api/speak")
def speak(body: Speak):
    try:
        result = speech.synthesize(body.text, body.voice)
    except Exception:
        log.exception("Speech synthesis failed")
        raise HTTPException(503, "Speech synthesis unavailable. Check Kokoro model installation.")
    return Response(result, media_type="audio/wav", headers={"Cache-Control": "no-store"})

# Intentionally no dialer, contact imports, third-party calls, or recording storage.
static = Path(os.getenv("STATIC_DIR", "/app/frontend/dist"))
if (static / "index.html").is_file():
    app.mount("/", StaticFiles(directory=static, html=True), name="frontend")
