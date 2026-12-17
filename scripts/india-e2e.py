"""One synthetic Indian-English audio-to-audio turn, no telephone calls."""
import base64
import io
import json
import os
import time
import urllib.request
import wave
BASE="http://127.0.0.1:8000"
AUTH="Basic "+base64.b64encode((os.environ["LAB_USERNAME"]+":"+os.environ["LAB_PASSWORD"]).encode()).decode()
def request(path,body=None,mime="application/json"):
    if isinstance(body,dict): body=json.dumps(body).encode()
    return urllib.request.urlopen(urllib.request.Request(BASE+path,data=body,headers={"Authorization":AUTH,"Content-Type":mime}),timeout=40)
def read(path,body=None,mime="application/json"):
    with request(path,body,mime) as response:return response.read()
health=json.loads(read("/api/health"))
assert not health["telephone_enabled"]
assert health["speech_models"]["indian_voice"]["provider"]=="sarvam"
print("CONFIG:",health,flush=True)
audio=read("/api/speak",{"voice":"indian","text":"We manufacture industrial equipment and use Tally for our accounts."})
with wave.open(io.BytesIO(audio)) as w:
    assert w.getframerate()==24000 and w.getnframes()>1000
start=time.monotonic()
result=json.loads(read("/api/transcribe",audio,"audio/wav"))
print("STT:",round(time.monotonic()-start,2),"seconds |",result["text"],flush=True)
assert result["text"].strip()
with request("/api/turn-stream",{"market":"IN","history":[],"message":result["text"]}) as response:
    events=[json.loads(x) for x in response]
assert events[-1]["event"]=="done" and not events[-1]["ended"]
text=" ".join(e["text"] for e in events if e["event"]=="speech")
assert text
print("ANANYA:",text,flush=True)
print("LLM:",events[-1]["llm_ms"]/1000,"seconds",flush=True)
with request("/api/speak-stream",{"voice":"indian","text":text}) as response:
    first=response.read(4800)
    print("FIRST AUDIO:",round(time.monotonic()-start,2),"seconds after synthetic speech input",flush=True)
    pcm=first+response.read()
    assert len(pcm)>1000 and len(pcm)%2==0 and any(pcm)
print("PASS: Indian voice, Deepgram recognition, OpenAI intelligence and Sarvam streaming output.")
print("Listen in browser to evaluate accent and voice naturalness. No calls made.")
