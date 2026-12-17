"""Lazy-loading, self-hosted speech recognition and synthesis."""
import io
import os
import threading
import wave
import subprocess
from .agent import VOICES

_lock = threading.RLock()
_whisper = None
_tts = {}

def loaded_models():
    return {"whisper_loaded": _whisper is not None, "tts_loaded": bool(_tts)}

def decode_pcm(audio: bytes):
    """Normalize browser and WAV audio without depending on PyAV's changing API."""
    import numpy as np
    result = subprocess.run(
        ["ffmpeg", "-nostdin", "-hide_banner", "-loglevel", "error",
         "-protocol_whitelist", "pipe", "-threads", "1", "-i", "pipe:0",
         "-map", "0:a:0", "-vn", "-ac", "1", "-ar", "16000",
         "-t", "36", "-c:a", "pcm_f32le", "-f", "f32le", "pipe:1"],
        input=audio, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
        timeout=30, check=False,
    )
    if result.returncode or not result.stdout:
        raise ValueError("Invalid or unsupported audio input")
    pcm = np.frombuffer(result.stdout, dtype="<f4").copy()
    if pcm.size > 35 * 16000:
        raise ValueError("Audio exceeds the 35-second lab limit")
    return pcm

def transcribe(audio: bytes) -> str:
    global _whisper
    from faster_whisper import WhisperModel
    pcm = decode_pcm(audio)
    with _lock:
        if _whisper is None:
            device = os.getenv("WHISPER_DEVICE", "cpu")
            _whisper = WhisperModel(os.getenv("WHISPER_MODEL", "small.en"), device=device,
                                    compute_type=os.getenv("WHISPER_COMPUTE_TYPE", "int8"),
                                    cpu_threads=2, num_workers=1)
        segments, _ = _whisper.transcribe(pcm, language="en", vad_filter=True,
                                           beam_size=1)
        return " ".join(s.text.strip() for s in segments).strip()

def synthesize(text: str, profile: str) -> bytes:
    import numpy as np
    from kokoro import KPipeline
    voice = VOICES[profile]
    lang = "b" if voice.startswith("b") else "a"
    with _lock:
        if lang not in _tts:
            _tts[lang] = KPipeline(lang_code=lang, repo_id="hexgrad/Kokoro-82M")
        samples = [np.asarray(audio, dtype=np.float32) for _, _, audio in
                   _tts[lang](text, voice=voice, speed=1.0) if audio is not None]
    if not samples:
        raise RuntimeError("No speech audio generated")
    pcm = (np.clip(np.concatenate(samples), -1, 1) * 32767).astype("<i2")
    out = io.BytesIO()
    with wave.open(out, "wb") as wav:
        wav.setnchannels(1)
        wav.setsampwidth(2)
        wav.setframerate(24000)
        wav.writeframes(pcm.tobytes())
    return out.getvalue()
