"""Lazy-loading, self-hosted speech recognition and synthesis."""
import io
import os
import threading
import wave
import tempfile
from .agent import VOICES

_lock = threading.RLock()
_whisper = None
_tts = {}

def loaded_models():
    return {"whisper_loaded": _whisper is not None, "tts_loaded": bool(_tts)}

def transcribe(audio: bytes) -> str:
    global _whisper
    from faster_whisper import WhisperModel
    with _lock:
        if _whisper is None:
            device = os.getenv("WHISPER_DEVICE", "cpu")
            _whisper = WhisperModel(os.getenv("WHISPER_MODEL", "small.en"), device=device,
                                    compute_type=os.getenv("WHISPER_COMPUTE_TYPE", "int8"))
        with tempfile.NamedTemporaryFile(suffix=".audio") as file:
            file.write(audio)
            file.flush()
            segments, _ = _whisper.transcribe(file.name, language="en", vad_filter=True,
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
