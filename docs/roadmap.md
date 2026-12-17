# Development roadmap
## M0 — Browser voice lab
- Python/FastAPI and React, three market-specific dialogue instructions.
- Local Whisper STT, Ollama/OpenAI-compatible language model, Kokoro speech synthesis.
- Push-to-talk playback interruption, model failure handling and opt-out response.
- Local-only Docker Compose access, no external calling.

## M1 — Real-time conversation engine
- Authenticate operators, PostgreSQL with migrations, session persistence only with consent and retention controls.
- Streaming audio pipeline (LiveKit/Pipecat), VAD, full-duplex interruption, latency and quality benchmarks.
- Evaluate commercially usable voice licenses and Indian-English pronunciation; no impersonation.

## M2 — Authorized telephony pilot
- Verify country-specific legal and carrier requirements; retain evidence of consent and eligibility.
- Implement verified caller ID, opt-out and suppression, timezone and retry rules, call disclosure and recording permission, fail-closed review, operator kill switch and per-call audit.
- Connect approved SIP carrier only after verified approval; test numbers only first.
- Separate human-assisted prospecting from authorized autonomous calls.

## M3 — Enterprise sales platform
- Prospect data sources with provenance, campaign controls, India/US/UAE policies, analytics, CRM/calendar integrations, RBAC and data isolation.
- Security reviews, operational monitoring, incident response, model evaluation and human transfer.
- Production release only after measured live-call quality, privacy and compliance acceptance.
