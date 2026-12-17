# VoiceMint 0.3 browser pilot

The existing local pilot can be upgraded with `bash scripts/upgrade-voice-lab.sh` after pulling main. The script builds only the Node frontend stage, backs up the existing app and UI, patches the running container without reinstalling speech packages or pulling language models, restarts only VoiceMint, and checks its process health. The live container patch must be retained until a full image rebuild is scheduled. No global Docker cleanup occurs. No automatic Ollama start.

The new frontend uses AudioWorklet microphone samples, client-side RMS/voice activity detection, pre-roll, automatic silence endpointing, a bounded recording limit, playback interruption when new speech starts, and an explicit push-to-talk fallback. Use headphones; acoustic echo cancellation and RMS-based detection are imperfect, and noisy environments need real validation.

The backend accepts streamed OpenAI-compatible chat responses and emits ordered NDJSON speech chunks with a terminal event. The frontend requests individual Kokoro WAV chunks and starts playback while the subsequent chunks are generated. This is incremental sentence-level speech, not token-level speech synthesis or streaming partial STT. The typed and microphone flows use the same authenticated API. The browser aborts stale requests and stops active audio immediately; a running CPU synthesis operation may finish server-side despite cancellation.

A local Ollama model or an explicitly configured external OpenAI-compatible provider is supported. If external inference is selected, transcript text and conversation history are sent to the provider; microphone audio stays local to VoiceMint speech processing. The UI discloses this before consent. Use only synthetic or authorized test data and verify retention terms. No keys in the repository.

## Acceptance checks
- Browser can grant microphone permission via localhost SSH tunnel.
- Agent greeting plays, silence automatically triggers transcription, agent responds without pressing a button.
- Headphone user interrupts agent during playback; old playback stops, new input is processed.
- End Session releases microphone and stops playback.
- Explicit opt-out results in goodbye and end.
- Typed and push-to-talk modes still work.
- Record first-audio latency and model duration over ten warm turns. Do not claim real-time throughput until measured.
- Test model outage and recoverable error, invalid audio, microphone permission rejection.
- Only browser lab: no SIP or telephone dialing has been integrated.

## Tests
```bash
cd backend && python -m unittest discover -s tests -v
cd ../frontend && node --test tests/voice.test.js && npm run build
```
Tests exercise the speech chunker, NDJSON routing (mocked LLM), opt-outs, VAD state, PCM WAV output, and limits. End-to-end microphone and actual provider testing are required on the deployed host.
