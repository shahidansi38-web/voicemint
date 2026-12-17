"""Run in the lab container, after installing the configured Ollama model."""
import base64
import json
import os
import time
import urllib.request
import wave
import io

base = "http://127.0.0.1:8000/api/"
auth = "Basic " + base64.b64encode(
    (os.environ["LAB_USERNAME"] + ":" + os.environ["LAB_PASSWORD"]).encode()
).decode()

def request(path, body=None, mime="application/json"):
    if isinstance(body, dict):
        body = json.dumps(body).encode()
    req = urllib.request.Request(base + path, data=body, headers={"Authorization": auth, "Content-Type": mime})
    started = time.monotonic()
    with urllib.request.urlopen(req, timeout=900) as response:
        result = response.read()
    print(f"{path}: {time.monotonic() - started:.2f}s", flush=True)
    return result

for attempt in range(30):
    try:
        health = json.loads(request("health"))
        break
    except OSError:
        if attempt == 29:
            raise
        time.sleep(2)
assert health["telephone_enabled"] is False
audio = request("speak", {"voice":"warm","text":"Hello. This is a VoiceMint test. Microsoft Dynamics business central."})
with wave.open(io.BytesIO(audio)) as wav:
    assert wav.getnframes() > 1000 and wav.getframerate() == 24000
transcript = json.loads(request("transcribe", audio, "audio/wav"))["text"]
print("STT transcript:", transcript, flush=True)
assert len(transcript.strip()) > 10, "Missing transcript"
turn = json.loads(request("turn", {"market":"IN","message":"We use a legacy ERP and want to migrate."}))
print("LLM response:", turn["text"], flush=True)
assert turn["text"].strip() and not turn["ended"]
stop = json.loads(request("turn", {"market":"IN","message":"Please stop calling me."}))
assert stop["ended"]
print("PASS: speech synthesis, transcription, local LLM, stop handling; telephone disabled.", flush=True)
