#!/usr/bin/env python3
"""Upgrade existing VoiceMint lab to opt-in Deepgram speech; no heavy model downloads."""
import getpass
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time

ROOT=Path(__file__).resolve().parents[1]
C="voicemint-lab-1"
FILES=("cloud_speech.py","main.py","agent.py","providers.py")
TARGET="/app/.speech-config.json"
LOCAL=ROOT/".speech-config.json"
PROBE="""
import asyncio,json,sys,time
sys.path.insert(0,'/tmp')
import voicemint_deepgram_probe as dg
async def main():
    cfg=json.load(sys.stdin)
    engine=dg.Deepgram(cfg['key'])
    start=time.monotonic()
    pcm=[]
    try:
        stream=await dg.open_stream(engine,"We currently use Microsoft Dynamics NAV.","warm")
        async for block in stream:
            if not pcm:
                print('Deepgram first audio:',round(time.monotonic()-start,2),'seconds',flush=True)
            pcm.append(block)
        audio=dg.wrap_wav(b''.join(pcm))
        print('Deepgram TTS total:',round(time.monotonic()-start,2),'seconds; audio duration:',round(dg.wav_duration(audio),2),flush=True)
        start=time.monotonic()
        text=await asyncio.to_thread(dg.transcribe,engine,audio)
        assert text.strip() and 'dynamics' in text.lower(), 'Unexpected transcription'
        print('Deepgram STT:',round(time.monotonic()-start,2),'seconds |',text,flush=True)
        print('PASS: streamed speech and recognition',flush=True)
    except Exception as exc:
        print('Deepgram preflight failed:',type(exc).__name__,getattr(getattr(exc,'response',None),'status_code',None),flush=True)
        sys.exit(1)
asyncio.run(main())
"""

def run(*args,**kw):
    return subprocess.run(args,check=True,**kw)

def docker(*args,**kw):
    return run("docker",*args,**kw)

def main():
    if not sys.stdin.isatty():
        raise SystemExit("Use an interactive VPS terminal.")
    state=docker("inspect","--format",'{{.State.Running}} {{index .Config.Labels "com.docker.compose.project"}}',C,capture_output=True,text=True).stdout.strip()
    if state!="true voicemint":
        raise SystemExit("Existing lab must be running; no changes made.")
    print("VoiceMint 0.4: Deepgram Nova-3 speech recognition and Aura-2 streaming voice.")
    print("Only synthetic preflight audio; your Deepgram account will be charged for API use.")
    key=getpass.getpass("Deepgram API key (hidden): ").strip()
    if not key: raise SystemExit("No key entered.")
    if input("Test speech and activate if successful? [y/N]: ").lower()!="y": return
    payload=json.dumps({"engine":"deepgram","key":key})
    docker("cp",str(ROOT/"backend/app/cloud_speech.py"),C+":/tmp/voicemint_deepgram_probe.py")
    try:
        docker("exec","-i",C,"python","-c",PROBE,input=payload,text=True,timeout=75)
    except (subprocess.CalledProcessError,subprocess.TimeoutExpired):
        raise SystemExit("Provider preflight failed; existing lab unchanged, key not saved.")
    finally:
        docker("exec",C,"rm","-f","/tmp/voicemint_deepgram_probe.py")
    # Build only the UI node stage. Never rebuild Python, Torch, or Ollama.
    stamp=time.strftime("%Y%m%d-%H%M%S")
    backup=ROOT/".runtime-backups"/("deepgram-"+stamp)
    backup.mkdir(mode=0o700,parents=True)
    image="voicemint-ui:0.4-"+stamp
    docker("build","--target","ui","-t",image,str(ROOT),timeout=240)
    ui=docker("create",image,capture_output=True,text=True).stdout.strip()
    try:
        (backup/"newdist").mkdir()
        docker("cp",ui+":/ui/dist/.",str(backup/"newdist"))
    finally:
        docker("rm",ui)
    for f in FILES:
        if subprocess.run(["docker","exec",C,"test","-f","/app/app/"+f]).returncode==0:
            docker("cp",C+":/app/app/"+f,str(backup/f))
    docker("cp",C+":/app/frontend/dist",str(backup))
    previous=subprocess.run(["docker","exec",C,"test","-f",TARGET]).returncode==0
    if previous:
        docker("cp",C+":"+TARGET,str(backup/"config.json"))
        (backup/"config.json").chmod(0o600)
    fd,tmp=tempfile.mkstemp(prefix=".speech-config.json.",dir=ROOT)
    try:
        with os.fdopen(fd,"w") as out: out.write(payload)
        docker("exec","-i",C,"python","-c",
               "import os,sys; p='/app/.speech-config.json'; fd=os.open(p+'.tmp',os.O_WRONLY|os.O_CREAT|os.O_TRUNC,0o600); os.fchmod(fd,0o600); os.write(fd,sys.stdin.buffer.read()); os.close(fd); os.replace(p+'.tmp',p)",
               input=payload,text=True)
        for f in FILES: docker("cp",str(ROOT/"backend/app"/f),C+":/app/app/"+f)
        docker("cp",str(backup/"newdist")+"/.",C+":/app/frontend/dist/")
        docker("restart",C,timeout=45)
        for i in range(15):
            time.sleep(2)
            response=subprocess.run(["docker","exec",C,"python","-c","import urllib.request; print(urllib.request.urlopen('http://127.0.0.1:8000/api/health',timeout=3).read().decode())"],capture_output=True,text=True)
            if response.returncode==0:
                h=json.loads(response.stdout)
                if h.get("version")=="0.4.3" and h["speech_models"]["engine"]=="deepgram" and (h["llm_model"].startswith("gemini") or h["llm_model"]=="gpt-4o-mini") and not h["telephone_enabled"]: break
        else: raise RuntimeError("Health check failed")
        os.replace(tmp,LOCAL)
    except Exception:
        print("Restoring existing app and UI.")
        for f in FILES:
            if (backup/f).exists(): docker("cp",str(backup/f),C+":/app/app/"+f)
            else: docker("exec",C,"rm","-f","/app/app/"+f)
        docker("cp",str(backup/"dist")+"/.",C+":/app/frontend/dist/")
        if previous: docker("cp",str(backup/"config.json"),C+":"+TARGET)
        else: docker("exec",C,"rm","-f",TARGET)
        docker("restart",C,timeout=45)
        raise SystemExit("Previous lab restored. Backup: "+str(backup))
    finally:
        if os.path.exists(tmp): os.unlink(tmp)
    print(json.dumps(h))
    print("Activated. Cloud speech key saved privately (mode 0600). Backup:",backup)
    print("Gemini/OpenRouter config and existing local speech files retained. No dialer or Ollama startup.")
    print("Hard-refresh your browser. To return to local speech, remove the container's private speech config and restart only VoiceMint.")

if __name__=="__main__": main()
