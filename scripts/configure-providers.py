#!/usr/bin/env python3
"""Install tested Gemini/OpenRouter config into the existing lab; no image rebuild."""
import getpass
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time

ROOT = Path(__file__).resolve().parents[1]
LAB = "voicemint-lab-1"
TARGET = "/app/.provider-config.json"
LOCAL = ROOT / ".provider-config.json"
FILES = ("providers.py", "agent.py", "main.py")
PROBE = """
import asyncio,json,sys,time
sys.path.insert(0,'/tmp')
import voicemint_providers_probe as p

async def main():
    routes=p.from_config(json.load(sys.stdin))
    messages=[{"role":"system","content":"You are an AI business development assistant. Return one short natural spoken question only."},{"role":"user","content":"This is synthetic test data. We currently use Dynamics NAV and are evaluating an ERP upgrade."}]
    for route in routes:
        start=time.monotonic()
        chunks=[]
        try:
            async with asyncio.timeout(25):
                async for token in p.stream_routed(messages,[route]):
                    if not chunks:
                        print(route.name,"first token:",round(time.monotonic()-start,2),"seconds",flush=True)
                    chunks.append(token)
            print(route.name,"PASS total:",round(time.monotonic()-start,2),"seconds",flush=True)
            print("Synthetic reply:","".join(chunks),flush=True)
        except Exception as exc:
            status=getattr(getattr(exc,"response",None),"status_code",None)
            print(route.name,"FAIL:",type(exc).__name__,status or "",flush=True)
            return 1
    return 0
sys.exit(asyncio.run(main()))
"""

def run(*args, **kw):
    return subprocess.run(args, check=True, **kw)

def docker(*args, **kw):
    return run("docker", *args, **kw)

def main():
    if not sys.stdin.isatty():
        raise SystemExit("Run directly in your VPS terminal (not through a pipe).")
    state = docker("inspect", "--format", '{{.State.Running}} {{index .Config.Labels "com.docker.compose.project"}}', LAB, capture_output=True, text=True).stdout.strip()
    if state != "true voicemint":
        raise SystemExit("Existing VoiceMint lab is not running. No changes made.")
    print("Private Gemini primary / OpenRouter free fallback configuration")
    print("Use synthetic test data only. Provider requests may consume quota or incur Gemini charges depending on your account.")
    gm = input("Gemini model [gemini-3.5-flash-lite]: ").strip() or "gemini-3.5-flash-lite"
    gk = getpass.getpass("Gemini API key (hidden): ").strip()
    if not gk:
        raise SystemExit("Gemini key is required.")
    routes = [{"name":"gemini","model":gm,"key":gk}]
    ok = getpass.getpass("NEW OpenRouter API key (hidden; Enter to skip): ").strip()
    if ok:
        om = input("OpenRouter model [openrouter/free]: ").strip() or "openrouter/free"
        if om != "openrouter/free" and not om.endswith(":free"):
            raise SystemExit("Only free OpenRouter models are enabled.")
        routes.append({"name":"openrouter","model":om,"key":ok})
    if input("Run synthetic provider tests and activate if successful? [y/N]: ").lower() != "y":
        raise SystemExit("Cancelled; no changes.")
    payload = json.dumps({"providers":routes})
    docker("cp", str(ROOT/"backend/app/providers.py"), LAB+":/tmp/voicemint_providers_probe.py")
    try:
        docker("exec", "-i", LAB, "python", "-c", PROBE, input=payload, text=True, timeout=70)
    except (subprocess.CalledProcessError, subprocess.TimeoutExpired):
        raise SystemExit("Provider preflight failed. Existing lab unchanged; keys not saved.")
    finally:
        docker("exec", LAB, "rm", "-f", "/tmp/voicemint_providers_probe.py")
    backup = ROOT/".runtime-backups"/("providers-"+time.strftime("%Y%m%d-%H%M%S"))
    backup.mkdir(mode=0o700,parents=True)
    for f in FILES:
        if subprocess.run(["docker","exec",LAB,"test","-f","/app/app/"+f]).returncode == 0:
            docker("cp",LAB+":/app/app/"+f,str(backup/f))
    previous = subprocess.run(["docker","exec",LAB,"test","-f",TARGET]).returncode == 0
    if previous:
        docker("cp",LAB+":"+TARGET,str(backup/"config.json"))
        (backup/"config.json").chmod(0o600)
    fd, tmp = tempfile.mkstemp(prefix=".provider-config.json.",dir=ROOT)
    try:
        with os.fdopen(fd,"w") as output:
            output.write(payload)
        # Set the key via stdin, not shell arguments or Docker environment metadata.
        docker("exec","-i",LAB,"python","-c",
               "import os,sys; p='/app/.provider-config.json'; fd=os.open(p+'.tmp',os.O_WRONLY|os.O_CREAT|os.O_TRUNC,0o600); os.fchmod(fd,0o600); os.write(fd,sys.stdin.buffer.read()); os.close(fd); os.replace(p+'.tmp',p)",
               input=payload,text=True)
        for f in FILES:
            docker("cp",str(ROOT/"backend/app"/f),LAB+":/app/app/"+f)
        docker("restart",LAB,timeout=45)
        for i in range(15):
            time.sleep(2)
            result=subprocess.run(["docker","exec",LAB,"python","-c",
                "import urllib.request; print(urllib.request.urlopen('http://127.0.0.1:8000/api/health',timeout=3).read().decode())"],capture_output=True,text=True)
            if result.returncode==0:
                health=json.loads(result.stdout)
                if health.get("version")=="0.3.1" and health.get("llm_model")==gm and not health.get("telephone_enabled"):
                    break
        else:
            raise RuntimeError("Health verification failed")
        os.replace(tmp,LOCAL)
    except Exception:
        print("Activation failed; restoring previous application files.")
        for f in FILES:
            if (backup/f).exists():
                docker("cp",str(backup/f),LAB+":/app/app/"+f)
            else:
                docker("exec",LAB,"rm","-f","/app/app/"+f)
        if previous:
            docker("cp",str(backup/"config.json"),LAB+":"+TARGET)
        else:
            docker("exec",LAB,"rm","-f",TARGET)
        docker("restart",LAB,timeout=45)
        raise SystemExit("Previous lab restored. Backup: "+str(backup))
    finally:
        if os.path.exists(tmp):
            os.unlink(tmp)
    print(json.dumps(health))
    print("Activated. Private host config:",LOCAL)
    print("No Ollama startup, no image rebuild, no telephone calls enabled.")
    print("Backup:",backup)
    print("If the lab container is recreated, re-run this setup; regular restarts retain config.")
if __name__=="__main__":
    main()
