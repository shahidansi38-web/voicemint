"""Synthetic end-to-end check for deployed VoiceMint. Run inside existing lab.
Exercises the browser HTTP API and audio artifacts, not a physical microphone.
No calling, no persistent recordings, no new models or container changes requested.
"""
import base64
import concurrent.futures
import io
import json
import os
import re
import statistics
import time
import urllib.request
import wave

BASE = "http://127.0.0.1:8000"
AUTH = "Basic " + base64.b64encode(
    (os.environ["LAB_USERNAME"] + ":" + os.environ["LAB_PASSWORD"]).encode()
).decode()

def request(path, body=None, mime="application/json"):
    if isinstance(body, dict):
        body = json.dumps(body).encode()
    return urllib.request.urlopen(urllib.request.Request(
        BASE + path, data=body,
        headers={"Authorization": AUTH, "Content-Type": mime}), timeout=90)

def get(path):
    with request(path) as response:
        return response.read()

def post(path, body, mime="application/json"):
    with request(path, body, mime) as response:
        return response.read()

def speak(text, streaming=False):
    start = time.monotonic()
    if streaming:
        with request("/api/speak-stream", {"voice":"warm","text":text}) as response:
            first = response.read(4800)
            ready = time.monotonic()
            if not first: raise RuntimeError("Empty PCM stream")
            pcm = first + response.read()
        out = io.BytesIO()
        with wave.open(out,"wb") as audio:
            audio.setnchannels(1); audio.setsampwidth(2); audio.setframerate(24000); audio.writeframes(pcm)
        data = out.getvalue()
    else:
        data = post("/api/speak", {"voice":"warm", "text":text})
        ready = time.monotonic()
    with wave.open(io.BytesIO(data)) as audio:
        if audio.getnframes() < 1000 or audio.getframerate() != 24000 or audio.getnchannels() != 1:
            raise RuntimeError("Invalid synthesized WAV")
        duration = audio.getnframes() / audio.getframerate()
    return data, time.monotonic()-start, duration, ready

def check():
    health = json.loads(get("/api/health"))
    assert health["telephone_enabled"] is False, "Telephone must stay disabled"
    config = json.loads(get("/api/config"))
    assert config["providers"][0]["name"] in ("openai","gemini"), "Approved primary LLM is not configured"
    print("CONFIG:", config["providers"], config.get("speech"), flush=True)
    streaming = bool(config.get("speech",{}).get("streaming_tts"))
    html = get("/").decode()
    assert "VoiceMint" in html and b"registerProcessor" in get("/capture-worklet.js")
    scripts = re.findall(r'<script[^>]+src="([^"]+)"', html)
    scripts = [path for path in scripts if path.startswith("/") and not path.startswith("//")]
    assert scripts and all(len(get(path)) > 1000 for path in scripts), "Frontend asset missing"
    print("PASS: authenticated frontend and microphone worklet served", flush=True)
    history = []
    print("Warming current voice via the opening greeting...", flush=True)
    _, elapsed, duration, _ = speak(config["opening"])
    print(f"GREETING: generated {duration:.2f}s audio in {elapsed:.2f}s", flush=True)
    history.append({"role":"assistant","content":config["opening"]})
    latencies = []
    for index, prospect in enumerate([
        "We currently use Microsoft Dynamics NAV and want to upgrade.",
        "Our finance team wants better reporting and fewer manual processes."
    ], 1):
        print(f"\nTURN {index}: {prospect}", flush=True)
        audio, _, _, _ = speak(prospect)
        started = time.monotonic()
        recognized = json.loads(post("/api/transcribe", audio, "audio/wav"))["text"]
        assert recognized.strip(), "Empty transcription"
        stt = time.monotonic()-started
        print(f"STT: {stt:.2f}s | {recognized}", flush=True)
        model_started = time.monotonic()
        chunks, jobs = [], []
        ended = None
        with concurrent.futures.ThreadPoolExecutor(max_workers=1) as pool:
            with request("/api/turn-stream", {"market":"US","history":history,"message":recognized}) as response:
                for line in response:
                    event = json.loads(line)
                    if event["event"] == "error":
                        raise RuntimeError(event["message"])
                    if event["event"] == "speech":
                        if not chunks:
                            print(f"FIRST SPEECH CHUNK: {time.monotonic()-model_started:.2f}s", flush=True)
                        chunks.append(event["text"])
                        jobs.append(pool.submit(speak,event["text"],streaming))
                    if event["event"] == "done":
                        ended = event["ended"]
                        print(f"LLM COMPLETE: {event['llm_ms']/1000:.2f}s", flush=True)
            assert ended is False and chunks, "Incomplete normal conversation turn"
            for i, job in enumerate(jobs):
                _, elapsed, duration, ready = job.result(timeout=100)
                if i == 0:
                    latency = ready-started
                    latencies.append(latency)
                    print(f"FIRST AUDIO READY after speech input: {latency:.2f}s", flush=True)
                print(f"TTS chunk {i+1}: {elapsed:.2f}s for {duration:.2f}s of audio", flush=True)
        reply = " ".join(chunks)
        print("ALEX:", reply, flush=True)
        history.extend([{"role":"user","content":recognized},{"role":"assistant","content":reply}])
    with request("/api/turn-stream", {"market":"US","history":history,"message":"Please stop calling me."}) as response:
        stop = [json.loads(line) for line in response]
    assert any(e.get("event")=="done" and e.get("ended") is True and e.get("llm_ms")==0 for e in stop)
    goodbye = " ".join(e["text"] for e in stop if e.get("event")=="speech")
    assert goodbye
    speak(goodbye)
    print("PASS: explicit opt-out produced spoken goodbye without provider inference", flush=True)
    print(f"PASS: two synthetic audio-to-audio turns; median first audio readiness {statistics.median(latencies):.2f}s", flush=True)
    print("Still required: real browser microphone, playback, barge-in and resource check.", flush=True)

if __name__ == "__main__":
    check()
