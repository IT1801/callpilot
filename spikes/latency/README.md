# Latency spike (Phase 1, Slice 1)

Throwaway experiment: can speech-to-text, language model and text-to-speech meet the latency target? GO means median total under 800 ms and p95 under 1,200 ms over 30 turns, measured from end-of-speech detection to the first agent audio playing in the browser.

This is its own uv project. Nothing in `backend/` imports it.

Pinned: `pipecat-ai[sarvam]==1.18.0`, Python 3.13.

## Setup (on the VM)

Use a cloud VM in an Indian region (for example Mumbai). Browser on a normal home or office connection.

```
cd spikes/latency
cp .env.example .env        # fill in SARVAM_API_KEY (and GROQ_API_KEY for fallback_llm)
uv sync
uv run python server.py     # listens on 127.0.0.1:8000 (set SPIKE_HOST to change)
```

The server binds to localhost only. Browsers only allow microphone access on `https` or `localhost`, so tunnel from your machine (recommended): `ssh -L 8000:localhost:8000 <vm>` and open `http://localhost:8000`. Only set `SPIKE_HOST=0.0.0.0` if the server sits behind HTTPS and a firewall.

## Run 30 turns per configuration

1. Open the page, pick a configuration, press Start, allow the microphone. Use headphones.
2. Ask: "What are your branch timings?" Wait for the answer. Repeat until the page shows 30 turns. A normal pause between turns keeps results independent.
3. To record barge-in, talk over the agent during a few answers.
4. Press Stop. Pick the next configuration and repeat.

Configurations are in `configs.toml`: `baseline`, `reasoning_default`, `conversations_model`, `tts_token_streaming` (speak before the full reply is ready), `filler`, `fallback_llm`. Each session writes `results/<config>-<timestamp>.jsonl` with one record per turn, error and barge-in (git-ignored raw data).

## Generate the report

```
uv run python report.py
```

Writes `docs/spikes/latency-report.md` from every file in `results/`. Delete result files from abandoned or test runs first.

## Notes on measurement

- End of speech is the Sarvam server-side speech-end signal (`vad_signals=True`), taken from the first `ProposedUserStoppedSpeakingFrame` (fallback `UserStoppedSpeakingFrame`).
- Network is half the ping round trip plus the browser's delay from first audio chunk arrival to playback.
- The silence window (caller's last voiced audio to the end-of-speech signal) is reported on its own line and is not part of the total.
- Unit tests (written separately) cover `report.py` and `turn_timing_observer.py`: `uv run pytest`.
