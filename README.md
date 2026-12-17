# VoiceMint AI — ANSI Technologies
Version 0.3.0 | Authenticated hands-free voice laboratory

Self-hosted browser voice agent using React, Python/FastAPI, Faster-Whisper, local Ollama and Kokoro. No commercial AI voice-agent subscription and no outbound telephony capability.

## Isolated Linux VPS pilot

Requires Docker Compose v2, Python 3, internet access for downloads and adequate resources. On a shared VPS the deployment script refuses to proceed if less than 10 GB RAM is currently available, 20 GB Docker storage free, or fewer than 4 CPU cores. These are conservative thresholds, not measured production sizing. The two services each have 4 GB RAM and 2 CPU limits; they do not restart automatically. Run only if the host has adequate reserve for existing production services.

```bash
git clone https://github.com/shahidansi38-web/voicemint.git
cd voicemint
bash scripts/deploy-pilot.sh
```

The script creates random credentials in a private .env file if missing, builds isolated containers, pulls the configured local language model and runs an actual audio/model smoke test. First downloads may take minutes. If the smoke test fails, the deployment is not accepted.

From your own computer use an authenticated SSH tunnel:

```bash
ssh -N -L 18080:127.0.0.1:18080 user@your-server
```

Open http://localhost:18080 and authenticate using LAB_USERNAME and LAB_PASSWORD from the server's .env. Do not share credentials. Port 18080 is bound only to loopback. Do not expose this lab through a public reverse proxy. Microphone permissions require localhost or HTTPS. On the server, stop the pilot without deleting models using `docker compose -p voicemint stop` from the repository. No other Docker projects are touched.

## Test the lab
Select India, US or UAE and an English voice profile. Agree to microphone processing. Hear the introduction, record a response (up to 30 seconds) or type one. The backend transcribes, calls the local LLM, and synthesizes WAV speech. Interrupt audio or record to stop playback. Hands-free turn detection, interruption and incremental playback are available, with push-to-talk fallback. Audio is not persisted by the application; temporary transcription input is deleted. The transcript remains in browser memory until reset/reload.

American and British English voice profiles are provided; Indian-English voice quality requires further evaluation. Models may be configured. The health endpoint reports process availability. Authenticated /api/readiness reports model listing/load flags but does not guarantee inference. The smoke script performs synthesis, transcription, local LLM and opt-out tests and prints actual latency.

## Local tests

```bash
cd backend
python -m pip install fastapi uvicorn httpx
python -m unittest discover -s tests -v
```

API tests mock models. For real-model smoke after deployment: `docker compose -p voicemint exec -T lab python /app/smoke.py`.

## Boundaries
Internal operator pilot only. Basic authentication over localhost/SSH tunnel, not a public production authorization system. PostgreSQL persistence, streaming partial STT and SIP full-duplex telephony, compliant dialing, lead imports, CRM and meeting scheduling remain development milestones. No real customer calls can be placed. See docs/roadmap.md.

## Optional external language model (separate profile)

For the browser pilot, use only synthetic or explicitly authorized test dialogue. With external inference, text transcripts and the conversation history are sent to the configured provider; raw audio remains on the local speech engine. Confirm provider data terms first. No provider is configured by default.

Set `LLM_BASE_URL` (approved OpenAI-compatible /v1 endpoint), `LLM_MODEL` (provider-supported model), and `LLM_API_KEY` in the private .env file, not Git or chat. Keep `VOICE_PORT` and lab login unchanged. Run only after verifying adequate disk space and the build window:

```bash
docker compose -p voicemint stop ollama
docker compose -p voicemint -f compose.external.yaml up -d --build lab
```

This keeps the existing project speech model volume and does not require Ollama for the external mode. Stop only the lab when finished. The Dockerfile installs the non-transformer English spaCy model and removes the incompatible optional curated transformer extension, following the successful existing-container diagnostic; fresh image build and speech inference still need to be validated.

## Upgrade existing pilot to v0.3

If you already have a working lab container, pull the source and execute `bash scripts/upgrade-voice-lab.sh`. This updates only the existing VoiceMint lab container after building the frontend stage and backing up app/UI files. It does not recreate containers or pull additional language models. See [voice pilot validation](docs/voice-lab-v0.3.md). This is a browser-only incremental speech pilot. Latency and real-device microphone tests are not yet certified.

### v0.3.1 — Gemini primary, optional OpenRouter free fallback

For an existing running v0.3 lab, run `python3 scripts/configure-providers.py` interactively in the VPS terminal. It prompts privately for keys, tests both providers with synthetic messages before activation, and patches only the existing lab container with a rollback backup. No Ollama startup or Docker rebuild is needed. The host config is mode 0600 and ignored by Git/Docker. A container recreation requires rerunning setup; normal restarts retain it. OpenRouter fallback only occurs before any text is emitted; no paid fallback model is selected. External inference sends text to the configured provider, so use synthetic data until privacy and calling compliance are approved. Quotas, model availability and costs depend on provider/account.

### VoiceMint 0.4 cloud speech pilot

Run `python3 scripts/configure-deepgram.py` in the existing VPS checkout after pulling main. It privately prompts for a Deepgram key, runs a synthetic cloud TTS/STT preflight, builds only the frontend stage, and patches the running lab with rollback backups. The provider keys remain separate; no Ollama startup or Python rebuild. Deepgram Nova-3 recognizes completed browser utterances; Aura-2 streams PCM audio for progressive playback. This is **not yet Flux continuous recognition**. Browser consent discloses that cloud speech sends audio and text to Deepgram. Use synthetic or authorized practice only; telephone stays disabled. To switch back to local speech, remove `/app/.speech-config.json` in the lab container and restart only the lab. Use the existing capped resources. Run `timeout 180s docker compose -p voicemint exec -T lab python - < scripts/browser-e2e.py` to measure live performance; actual browser audio and interruption still require manual acceptance.

### v0.4.1 fast routing (existing 0.4 Deepgram lab)
After pulling, run `bash scripts/upgrade-fast-routing.sh`. Patches the router only, preserving credentials and containers. Gemini gets 3.5 seconds to finish a short reply when a fallback is available; OpenRouter gets 5 seconds. Flash-Lite uses its default minimal reasoning. Partial responses remain buffered and are discarded safely before fallback. Audio still streams progressively. Use `docker compose -p voicemint logs --since=10m lab | grep 'VoiceMint LLM'` to inspect per-provider latency without logging conversation content or keys. This is a latency/availability tradeoff; fallback may use additional quota. Physical browser validation remains required.

### v0.4.2 Deepgram speech reliability
Existing v0.4.1 lab: `git pull --ff-only origin main && bash scripts/upgrade-speech-retry.sh`. Before sending initial audio, one bounded retry is allowed on transient transport errors or upstream 408/429/5xx; authentication/input errors are not retried and long Retry-After delays are honored by not retrying. Provider status and time are logged without keys or transcripts. No image rebuild. Run browser-e2e.py and inspect `docker compose -p voicemint logs --since=10m lab | grep 'VoiceMint'`.

### v0.4.3 direct paid OpenAI primary
Run `python3 scripts/configure-openai.py` interactively on the existing v0.4.2 VPS. It prompts privately for an OpenAI key and makes one synthetic paid preflight request to GPT-4o Mini. Only if successful, it updates the router and private configuration, preserving Gemini/OpenRouter fallback and Deepgram speech. GPT-4o Mini uses the OpenAI Chat Completions API with store disabled, short output cap, and a 4-second complete-reply deadline before fallback. No image build, no telephone integration. Short responses are buffered until complete; audio playback remains streamed. Run the browser end-to-end test to validate real performance and inspect provider logs. Costs are billed by OpenAI and other configured providers.

### v0.4.4 acceptance and opt-out regression
On an existing 0.4.3 OpenAI/Deepgram deployment: `bash scripts/upgrade-acceptance-fix.sh` (no builds or key changes). Then `timeout 300s docker compose -p voicemint exec -T lab python - < scripts/acceptance-live.py`. Ten synthetic normal turns across USA, India and UAE, five synthesized prospect utterances including refusal, plus deterministic opt-out and API guard checks. First audio, median and p95 are reported separately for typed and spoken input; no real customer data or calls. Human review is needed for naturalness, actual mic interruption, accuracy of service claims and objection-handling quality. The internal opt-out matcher no longer treats "stop using NAV" as a hang-up request. Optional mocked Chromium UI test: `cd frontend && npm run build && python tests/browser_mock.py` with Playwright and a working Chromium executable (CHROMIUM_PATH). The mock browser test was not executed to completion in the development environment because its Chromium executable was missing; do not treat it as a pass.

### v0.5 — India Edition voice pilot
On the existing GPT-4o Mini / Deepgram VPS lab, run `python3 scripts/configure-sarvam.py`. It prompts for the Sarvam key privately and validates one paid synthetic 24 kHz PCM stream. It builds only the frontend stage, backs up existing app/UI, and preserves all other provider credentials. India defaults to Ananya with `bulbul:v4-flash` / `simran_en_customer`, Indian English; other voices/markets remain selectable. Deepgram English recognition remains in use; Hindi/Hinglish accuracy and actual accent are not yet validated. The UI discloses audio/text provider processing. Run `timeout 90s docker compose -p voicemint exec -T lab python - < scripts/india-e2e.py`, then listen in the browser. No phone calls are enabled.
