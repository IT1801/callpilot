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
| `GET /api/escalations` | cookie | inbox cards (waiting and callback needed), longest wait first |
| `GET /api/escalations/{id}` | cookie | one card plus `handoverSummary`; 404 when unknown |
| `GET /api/events` | cookie | Server-Sent Events stream; an open stream marks the supervisor as free |
| `GET /api/demo/config` | none | `{fakeProviders}` |
| `GET /api/demo/customers` | none | `[{id, name, maskedPhone}]` |
| `POST /api/demo/tickets` `{customerId}` | none | `{ticket}`, valid 30 s, single use |

## SSE events (`/api/events`)

Each event has `event: <type>` and JSON `data` with `type` and `callId`. Types: `call.updated`
(new call, consent decided, call ended), `turn.added`, `turn.timed`, plus `escalation.created`
(`escalationId`, `callId`, `customerName`) and `escalation.updated` (`escalationId`, `callId`,
`status`). Refetch the call list or detail on receipt. Keepalive comments are sent every 15 s.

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

## Escalation inbox and handover (Slice 4)

- Every route to a person creates one `Escalation` per call: consent refused, failed verification,
  `request_human` (reason `human_requested`, or `unresolved` when the caller accepts the agent's offer
  of a person after it declined a question). Reasons: `human_requested`, `consent_refused`,
  `verification_failed`, `unresolved`. Statuses: `waiting`, `taken_over`, `callback_needed`, `resolved`.
- `conversation/handover_flow.py::HandoverFlow` builds the `HandoverContext` (masked last 6 turns,
  verification timeline from the audit trail, what the agent did), asks `conversation/summary.py` for
  the AI-written reason, summary and next step (template in fake mode, Sarvam model otherwise, with the
  template as fallback), then stores the escalation through `escalation/service.py`.
- `escalation/presence.py::SupervisorPresence`: a supervisor is free when their session is valid, a
  dashboard `GET /api/events` stream is open, and they are not in a takeover. With nobody free, or when
  nobody accepts within 2 minutes (`HOLD_TIMEOUT`), the agent speaks `CALLBACK_PROMISE`, the call ends and
  the escalation becomes `callback_needed`. A caller who hangs up while waiting leaves the call
  `Abandoned` (a consent-refused call keeps `Consent refused`) and the escalation `callback_needed`.
- Silence: `conversation/silence.py::SilenceWatch` asks "Are you still there?" 10 s after the agent stops
  speaking, then ends the call as `Abandoned` 10 s later. It only runs while the agent expects the caller
  to speak, not while waiting for a person. Deadlines use the injected clock; `voice/call_watch.py`
  polls every 0.25 s.
- Audit kinds: `escalation.created` (`escalation_id`, `reason`, `reason_text`) and
  `escalation.callback_needed` (`escalation_id`, `cause`: `no_supervisor_free`, `timed_out`, `caller_left`).
- Tests can mark a supervisor free with `app.state.presence.dashboard_open(user_id, session_token)`.
