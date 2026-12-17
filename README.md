# VoiceMint AI — ANSI Technologies
Version 0.1.0 | Internal voice laboratory

A self-hosted, browser-based AI business development prototype. No ElevenLabs, Vapi, Retell or hosted voice-agent subscription required. No outbound telephone capability exists in this release.

## Run on an isolated Docker host

Requires Docker Compose, internet access to download dependencies and models, and sufficient resources. Start with 8–16 GB RAM for CPU experimentation; actual performance must be benchmarked. Do not deploy on an already resource-constrained production server.

```bash
docker compose up -d --build
docker compose exec ollama ollama pull qwen2.5:3b
docker compose logs -f lab
```

Open http://localhost:8000 on the same machine. For a dedicated remote server, use an authenticated SSH tunnel (substitute your server account/host):

```bash
ssh -L 8000:127.0.0.1:8000 user@your-server
```

Then open http://localhost:8000 in your local browser. Microphone permissions require localhost or HTTPS. The first speech request downloads model weights; it can take several minutes. The health endpoint reports process availability, not model readiness.

## Test the lab
Select India, US or UAE and an English voice profile. Agree to microphone processing and start. Hear the AI introduction, record a response (up to 30 seconds) or type one. The backend transcribes with Faster-Whisper, sends dialogue to local Ollama, and synthesizes WAV speech with Kokoro. Use Interrupt audio or Record response to stop playback. Click End session to clear the active session. This is push-to-talk, not full duplex. No audio is persisted by the application; temporary transcription input is deleted. The transcript remains in browser memory until reset/reload. Ollama and speech model servers are local in the compose configuration.

Models are configurable and the LLM uses an OpenAI-compatible endpoint. American and British English voices are provided; Indian-English voice quality is a future evaluation, not claimed here.

## Local API tests

```bash
cd backend
python -m pip install fastapi uvicorn httpx
python -m unittest discover -s tests -v
```

These verify validation, opt-out behavior, routing and fail-closed dialing. Speech/model calls are mocked in tests; real model audio quality and latency need validation on a suitable host.

## Important boundaries
This is a local development lab, **not production-ready**. It has no authentication, PostgreSQL persistence, SIP dialing, lead import, CRM, real meeting scheduling, or automatic call execution. Keep the service bound to loopback or access via authenticated SSH. Do not expose directly to the public Internet. No live call is possible. No claim of legal authorization is made. See docs/roadmap.md for release gates.
