"""Local Chromium UI acceptance with mocked HTTP providers + synthetic microphone.
Requires installed Playwright Python and Chromium; run after npm run build.
No real API charges or external microphone access.
"""
import functools
import http.server
import json
import os
from pathlib import Path
import threading
from playwright.sync_api import sync_playwright, expect

DIST=Path(__file__).resolve().parents[1]/"dist"
handler=functools.partial(http.server.SimpleHTTPRequestHandler,directory=str(DIST))
server=http.server.ThreadingHTTPServer(("127.0.0.1",0),handler)
threading.Thread(target=server.serve_forever,daemon=True).start()
url=f"http://127.0.0.1:{server.server_port}"

with sync_playwright() as p:
    browser=p.chromium.launch(executable_path=os.getenv("CHROMIUM_PATH","/usr/bin/chromium"),
                              headless=True,args=["--no-sandbox","--autoplay-policy=no-user-gesture-required"])
    page=browser.new_page()
    errors=[]
    page.on("pageerror",lambda e:errors.append(str(e)))
    page.add_init_script("""navigator.mediaDevices.getUserMedia = async () => {
      const ctx = new AudioContext();
      const oscillator = ctx.createOscillator(), gain = ctx.createGain(), output = ctx.createMediaStreamDestination();
      oscillator.frequency.value=440;gain.gain.value=0;oscillator.connect(gain);gain.connect(output);oscillator.start();
      await ctx.resume();window.testMic={ctx,gain,stream:output.stream};return output.stream;
    };""")
    state={"transcriptions":0,"turns":0,"speech":0}
    def api(route):
        path=route.request.url.split("/api/")[1]
        if path=="config":
            route.fulfill(json={"opening":"Hello, I am Alex, an AI assistant.","model":"gpt-4o-mini","external_inference":True,"voices":["warm","executive","british"],
                                "speech":{"engine":"deepgram","external_audio":True,"streaming_tts":True}})
        elif path=="speak-stream":
            state["speech"]+=1
            route.fulfill(content_type="application/octet-stream",body=b"\x00\x00"*24000*3)
        elif path=="transcribe":
            state["transcriptions"]+=1
            route.fulfill(json={"text":"We use Dynamics NAV."})
        elif path=="turn-stream":
            state["turns"]+=1
            message=route.request.post_data_json["message"]
            stop=message=="Please stop calling me."
            events=[{"event":"speech","text":"Thank you, goodbye." if stop else "When are you planning your upgrade?"},
                    {"event":"done","ended":stop,"llm_ms":0 if stop else 150}]
            route.fulfill(content_type="application/x-ndjson",body="\n".join(json.dumps(x) for x in events)+"\n")
        else: route.fulfill(status=404)
    page.route("**/api/**",api)
    page.goto(url)
    expect(page.get_by_text("Microphone audio is sent to Deepgram",exact=False)).to_be_visible()
    page.get_by_role("checkbox").check()
    page.get_by_role("button",name="Start conversation").click()
    expect(page.locator(".status")).to_have_text("Speaking",timeout=10000)
    # Real AudioWorklet receives the synthetic microphone tone during active playback.
    page.evaluate("window.testMic.gain.gain.value=0.25")
    expect(page.locator(".status")).to_have_text("Listening",timeout=5000)
    page.evaluate("window.testMic.gain.gain.value=0")
    expect(page.get_by_text("When are you planning your upgrade?",exact=True)).to_be_visible(timeout=10000)
    expect(page.locator(".status")).to_have_text("Ready to listen",timeout=10000)
    assert state["transcriptions"]==1 and state["turns"]==1
    print("PASS: browser microphone worklet, hands-free endpointing, barge-in and progressive PCM playback")
    page.get_by_role("textbox",name="Type a response").fill("Please stop calling me.")
    page.get_by_role("button",name="Send").click()
    expect(page.get_by_text("Thank you, goodbye.",exact=True)).to_be_visible(timeout=10000)
    expect(page.locator(".status")).to_have_text("Ended",timeout=10000)
    assert page.evaluate("window.testMic.stream.getTracks().every(t=>t.readyState==='ended')")
    assert not errors,errors
    print("PASS: browser typed refusal, spoken goodbye, microphone released, no JS errors")
    browser.close()
server.shutdown()
