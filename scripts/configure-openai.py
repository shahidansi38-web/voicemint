#!/usr/bin/env python3
"""Privately activate explicitly approved direct GPT-4o Mini; keep existing backups."""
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
LOCAL=ROOT/".provider-config.json"
TARGET="/app/.provider-config.json"
FILES=("providers.py","main.py","agent.py")
PROBE="""
import asyncio,json,sys,time
sys.path.insert(0,'/tmp')
import voicemint_openai_probe as p
async def main():
    route=p.from_config(json.load(sys.stdin))[0]
    assert route.name=='openai' and route.model=='gpt-4o-mini'
    messages=[{'role':'system','content':'You are an AI business development assistant for ANSI Technologies. Ask one natural and specific ERP qualification question, under 18 words.'},{'role':'user','content':'Synthetic scenario: We currently use Microsoft Dynamics NAV and want to upgrade.'}]
    started=time.monotonic()
    parts=[]
    try:
        async with asyncio.timeout(10):
            async for token in p.stream_one(route,messages):
                if not parts: print('OpenAI first token:',round(time.monotonic()-started,2),'seconds',flush=True)
                parts.append(token)
        assert ''.join(parts).strip()
        print('OpenAI complete:',round(time.monotonic()-started,2),'seconds',flush=True)
        print('Synthetic reply:',''.join(parts),flush=True)
        print('PASS: direct GPT-4o Mini',flush=True)
    except Exception as exc:
        print('OpenAI preflight failed:',type(exc).__name__,getattr(getattr(exc,'response',None),'status_code',None),flush=True)
        sys.exit(1)
asyncio.run(main())
"""

def run(*args,**kw): return subprocess.run(args,check=True,**kw)
def docker(*args,**kw): return run("docker",*args,**kw)

def main():
    if not sys.stdin.isatty(): raise SystemExit("Run in your interactive VPS terminal.")
    state=docker("inspect","--format",'{{.State.Running}} {{index .Config.Labels "com.docker.compose.project"}}',C,capture_output=True,text=True).stdout.strip()
    if state!="true voicemint": raise SystemExit("Existing VoiceMint lab must be running.")
    if not LOCAL.is_file(): raise SystemExit("Previous private provider configuration missing; no changes made.")
    old=json.loads(LOCAL.read_text())
    # Never replace or ask the user to re-enter Gemini and OpenRouter credentials.
    fallback=[e for e in old["providers"] if e["name"] in ("gemini","openrouter")]
    if [e["name"] for e in fallback] not in (["gemini"],["gemini","openrouter"]):
        raise SystemExit("Unexpected previous configuration; no changes made.")
    print("VoiceMint 0.4.4: Direct OpenAI GPT-4o Mini primary; Gemini and OpenRouter fallback.")
    print("One paid synthetic preflight request. Existing Deepgram configuration remains unchanged.")
    key=getpass.getpass("OpenAI API key (hidden): ").strip()
    if not key: raise SystemExit("No key entered.")
    if input("Test paid GPT-4o Mini and activate if successful? [y/N]: ").lower()!="y": return
    payload=json.dumps({"providers":[{"name":"openai","model":"gpt-4o-mini","key":key},*fallback]})
    docker("cp",str(ROOT/"backend/app/providers.py"),C+":/tmp/voicemint_openai_probe.py")
    try:
        docker("exec","-i",C,"python","-c",PROBE,input=payload,text=True,timeout=25)
    except (subprocess.CalledProcessError,subprocess.TimeoutExpired):
        raise SystemExit("OpenAI preflight failed. Existing lab unchanged; key not saved.")
    finally:
        docker("exec",C,"rm","-f","/tmp/voicemint_openai_probe.py")
    backup=ROOT/".runtime-backups"/("openai-"+time.strftime("%Y%m%d-%H%M%S"))
    backup.mkdir(mode=0o700,parents=True)
    for f in FILES: docker("cp",C+":/app/app/"+f,str(backup/f))
    docker("cp",C+":"+TARGET,str(backup/"config.json"))
    (backup/"config.json").chmod(0o600)
    fd,tmp=tempfile.mkstemp(prefix=".provider-config.json.",dir=ROOT)
    try:
        with os.fdopen(fd,"w") as out: out.write(payload)
        docker("exec","-i",C,"python","-c",
               "import os,sys; p='/app/.provider-config.json'; fd=os.open(p+'.tmp',os.O_WRONLY|os.O_CREAT|os.O_TRUNC,0o600); os.fchmod(fd,0o600); os.write(fd,sys.stdin.buffer.read()); os.close(fd); os.replace(p+'.tmp',p)",
               input=payload,text=True)
        for f in FILES: docker("cp",str(ROOT/"backend/app"/f),C+":/app/app/"+f)
        docker("restart",C,timeout=45)
        for _ in range(15):
            time.sleep(2)
            result=subprocess.run(["docker","exec",C,"python","-c","import urllib.request; print(urllib.request.urlopen('http://127.0.0.1:8000/api/health',timeout=3).read().decode())"],capture_output=True,text=True)
            if result.returncode==0:
                h=json.loads(result.stdout)
                if h.get("version")=="0.4.4" and h["llm_model"]=="gpt-4o-mini" and h["speech_models"]["engine"]=="deepgram" and not h["telephone_enabled"]: break
        else: raise RuntimeError("Health check failed")
        os.replace(tmp,LOCAL)
    except Exception:
        print("Restoring previous provider configuration and app.")
        docker("cp",str(backup/"config.json"),C+":"+TARGET)
        for f in FILES: docker("cp",str(backup/f),C+":/app/app/"+f)
        docker("restart",C,timeout=45)
        raise SystemExit("Previous lab restored. Backup: "+str(backup))
    finally:
        if os.path.exists(tmp): os.unlink(tmp)
    print(json.dumps(h))
    print("Activated direct OpenAI primary. Existing Gemini, OpenRouter and Deepgram preserved.")
    print("Backup:",backup)
    print("No image rebuild, new models or telephone calls. Key saved privately (0600).")

if __name__=="__main__": main()
