# CallPilot backend

FastAPI + Pipecat modular monolith for the Nova Bank demo. Module boundaries are in
`../.claude/BOUNDARIES.md` and enforced by import-linter.

## Run locally

```
cd backend
cp .env.example .env        # CALLPILOT_PROVIDERS=fake needs no API keys
uv sync
uv run uvicorn callpilot.app:create_app --factory --port 8000   # or: uv run python main.py
```

- OpenAPI schema: `http://localhost:8000/openapi.json` (docs UI at `/docs`).
- Seeded supervisors (password from `CALLPILOT_SEED_PASSWORD`): `priya.nair@novabank.example`,
  `meera.iyer@novabank.example`.
- Seeded "Calling as" customers: five fictional Nova Bank customers (`GET /api/demo/customers`).
- `CALLPILOT_PROVIDERS=real` needs `SARVAM_API_KEY`.
- The seeded customers have a date of birth, balance, transactions and EMI (see
  `src/callpilot/banking/seed.py`). Seeding only runs on an empty database, so after pulling a schema
  change delete the old SQLite file (`callpilot.db`) before starting.
- With `CALLPILOT_PROVIDERS=fake` the language model is a keyword-driven stand-in
  (`voice/fake_brain.py`), so typing into the demo-call text box plays the full flow: ask for the
  balance, give a date of birth such as `12 April 1988` and the last 4 digits, then ask for
  transactions, "more", or the EMI. Tests script it with `FakeLLMService(replies=[FakeToolCall(...), "text"])`.

## Checks

```
uv run lint-imports
uv run ruff check .
uv run pytest
```

## HTTP API (JSON, camelCase)

| Method and path | Auth | Purpose |
|---|---|---|
| `POST /api/auth/sign-in` `{email, password}` | none | 200 sets the HttpOnly `callpilot_session` cookie; 401 `{detail: "Incorrect email or password."}` for any failure |
| `POST /api/auth/sign-out` | cookie | 204, clears cookie |
| `GET /api/auth/me` | cookie | current user, 401 when signed out |
| `GET /api/calls` | cookie | call summaries, newest first |
| `GET /api/calls/{id}` | cookie | summary plus `turns[]` with masked text and `timings` |
| `GET /api/events` | cookie | Server-Sent Events stream |
| `GET /api/demo/config` | none | `{fakeProviders}` |
| `GET /api/demo/customers` | none | `[{id, name, maskedPhone}]` |
| `POST /api/demo/tickets` `{customerId}` | none | `{ticket}`, valid 30 s, single use |

## SSE events (`/api/events`)

Each event has `event: <type>` and JSON `data` with `type` and `callId`. Types: `call.updated`
(new call, consent decided, call ended), `turn.added`, `turn.timed`. Refetch the call list or detail
on receipt. Keepalive comments are sent every 15 s.

## Demo call WebSocket

`ws://localhost:8000/ws/demo-call?ticket=<ticket>` (connect directly to the backend, not through the
Next.js rewrite; the `Origin` header must be in `CALLPILOT_ALLOWED_ORIGINS`). A bad, used or expired
ticket is rejected with close code 1008.

- Binary frames both ways: raw PCM, 16 kHz, mono, 16-bit little-endian.
- Text frames are JSON. Server to browser:
  - `{"type":"transcript","speaker":"customer"|"ai"|"supervisor","text":"...","offset_ms":0}` (masked)
  - `{"type":"turn_start","turn_id":N}` sent when the first agent audio of a turn leaves the server
  - `{"type":"pong","id":...}`
  - `{"type":"clear_audio"}` stop and flush queued playback (interruption)
- Browser to server:
  - `{"type":"ping","id":...}` and `{"type":"rtt","ms":N}` (measured round trip)
  - `{"type":"playback_started","turn_id":N,"delay_ms":N}` when that turn's first audio plays
  - `{"type":"fake_utterance","text":"..."}` only when `fakeProviders` is true: simulates the caller speaking
- Hang up by closing the socket.

## Identity gating (Slice 3)

- Only `verification.check` issues a `VerifiedCaller`; banking read functions take one as an argument.
- `conversation/tools.py::tools_for(state)` decides which tools the model is offered. Before
  verification: `collect_verification`, `request_human`, `decline_out_of_scope`. Account tools appear
  only in `T1_VERIFIED`.
- Every tool call goes through the catch-all handler to `conversation/tool_runner.py::run_tool`, which
  checks the offered tools and `verification.policy.allows(action, tier)`. The customer always comes
  from the call, never from model arguments.
- Verification outcomes (asking for items, "couldn't make that out", verified, failed, decline,
  connect to a person) are fixed wording from `conversation/lines.py`, spoken by code, not the model.
- Audit event `verification.result` carries `result` (`passed`/`failed`) and `items_checked`, never values.
