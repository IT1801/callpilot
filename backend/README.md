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
  change delete the old SQLite file (`callpilot.db`) before starting. This round added
  `escalation.wait_stopped_at`, so an existing `callpilot.db` must be deleted.
- **Phase 2 changes the schema (no migrations): delete `backend/callpilot.db` before starting.** It adds cards, card
  blocks, passcodes (unique per call and send number), turn actions, tier T2, `escalation.is_urgent`,
  `escalation.card_block_intent`, new escalation reasons and `call.card_block_intent` (set when a card block is requested;
  it makes a call a "Card block" call on the Card security page). Seeded cards: Diya and Karan one active debit card,
  Aarav an active debit and credit card, Ishita an active debit card and a blocked credit card, Rohan only a blocked
  debit card.
- `CALLPILOT_DEV_OUTBOX` (default `true`, independent of `CALLPILOT_PROVIDERS`) serves the simulated text-message
  outbox. Texts are always simulated; the one-time passcode for a card block is sent there.
- **Warning: `/api/dev/outbox` needs no sign-in, is on by default, and returns live one-time passcodes for any
  `customerId`.** Anyone who can reach the backend can read a customer's passcode and get past the passcode step. Set
  `CALLPILOT_DEV_OUTBOX=false` (the route then answers 404) for any shared or deployed instance.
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
| `POST /api/auth/sign-in` `{email, password}` | none | 200 sets the HttpOnly `callpilot_session` cookie; 401 `{detail: "Incorrect email or password."}` for any failure; 429 `{detail: "Too many sign-in attempts. Try again in 15 minutes."}` with a `Retry-After` header after 5 failures in 15 minutes for one email or 20 for one client address (a success resets that email's count) |
| `POST /api/auth/sign-out` | cookie | 204, clears cookie |
| `GET /api/auth/me` | cookie | current user, 401 when signed out |
| `GET /api/calls` | cookie | call summaries, newest first |
| `GET /api/calls/{id}` | cookie | summary plus `turns[]` with masked text, `timings` and a nullable `action` (see below) |
| `GET /api/escalations` | cookie | inbox cards, sorted by `(not isUrgent, isCallbackNeeded, longest wait, waitingSince, id)`: urgent escalations first; within the urgent and the non-urgent group alike, `waiting` before `callback_needed`, then longest wait first. Each card has `waitSeconds` and a nullable `waitStoppedAt` (for `callback_needed` the wait is frozen at `waitStoppedAt`), `isUrgent` and a nullable `cardBlockIntent` (`lost`, `stolen`, `suspected_fraud`) |
| `GET /api/escalations/{id}` | cookie | one card plus `handoverSummary` (`cardBlock` is `{intent, statusLabel}`, with `statusLabel` `"Card not blocked"` or `"Card blocked"`, or `null` on a call with no card-block request); 404 when unknown |
| `GET /api/card-security/blocks` | cookie | Card security page, "Card blocks" tab. One row per blocked card, newest first then by reference (a block of "all" gives several rows with one reference): `[{callId, customerName, cardType, lastFour, reason, reference, blockedAtIst}]`. Any signed-in user; 401 when signed out |
| `GET /api/card-security/failed-verifications` | cookie | "Failed verification attempts" tab, newest first: `[{callId, customerName, callType: "Card block" or "Account query", failedStep: "Date of birth and digits" or "Passcode wrong" or "Passcode expired", atIst}]`. A passcode expiry counts only when it ended verification. Any signed-in user; 401 when signed out |
| `GET /api/events` | cookie | Server-Sent Events stream; an open stream marks the supervisor as free |
| `GET /api/demo/config` | none | `{fakeProviders, devOutbox}` |
| `GET /api/demo/customers` | none | `[{id, name, maskedPhone}]` |
| `GET /api/dev/outbox?customerId=` | none | `[{id, toMaskedPhone, body, sentAt}]`, newest first, at most 50 per customer, in memory only. The route does not exist (404) when `CALLPILOT_DEV_OUTBOX` is off |
| `POST /api/demo/tickets` `{customerId}` | none | `{ticket}`, valid 30 s, single use |

### Sign-in throttle

The client address comes from `request.client.host`. Behind a reverse proxy every request looks like
it comes from the proxy, so run uvicorn with `--proxy-headers --forwarded-allow-ips=<proxy address>`
to use the forwarded address instead. Failure counts are held in memory, so a restart clears them.

## SSE events (`/api/events`)

Each event has `event: <type>` and JSON `data` with `type` and `callId`. Types: `call.updated`
(new call, consent decided, call ended), `turn.added`, `turn.timed`, plus `escalation.created`
(`escalationId`, `callId`, `customerName`, `isUrgent`) and `escalation.updated` (`escalationId`, `callId`,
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
  - `{"type":"call_state","tier":"T0"|"T1"|"T2","awaitingPasscode":bool}` sent when the call starts and each time either value changes; `awaitingPasscode` is true while the keypad should show
  - A `transcript` message may carry `"action":{"kind":"card_blocked","reference":"REF-XXXXXXXX","cards":[{"type":"debit","lastFour":"6183"}]}`; the same object is stored on the turn and returned as `action` by `GET /api/calls/{id}`
- Browser to server:
  - `{"type":"ping","id":...}` and `{"type":"rtt","ms":N}` (measured round trip)
  - `{"type":"dtmf","digits":"482193"}` the passcode typed on the keypad, sent once. Anything other than exactly 6 digits is dropped. It is never echoed, logged or transcribed (the transcript shows "Entered the code on the keypad")
  - `{"type":"playback_started","turn_id":N,"delay_ms":N}` when that turn's first audio plays
  - `{"type":"fake_utterance","text":"..."}` only when `fakeProviders` is true: simulates the caller speaking
- Hang up by closing the socket.

## Identity gating

- Two verified tiers. **T1** is date of birth plus last four digits (`verification.check`). **T2** is T1 plus the
  one-time passcode; `verification/check.py::step_up` issues a T2 caller only for an issued T1 caller whose passcode
  passed. Only `verification.check` issues a `VerifiedCaller`; banking functions take one as an argument.
- `banking/verified_caller.py`: `require_verified` accepts T1 or T2 (account reads); `require_step_up` accepts only T2
  (card tools).
- `conversation/tools.py::tools_for(state)` decides which tools the model is offered. Before verification:
  `collect_verification`, `request_human`, `decline_out_of_scope`. Account tools appear only in `T1_VERIFIED`.
  The card functions `banking/cards.py::list_cards` and `banking/card_blocks.py::block_cards` need T2 (they call
  `require_step_up`), as does the `choose_card_to_block` tool; card data is never read before the passcode passes.
  `block_cards` rejects an empty card list and saves nothing.
- `block_card` is **code-only**: the model is never offered it. Code runs it through
  `tool_runner.py::run_code_action` after a clear yes (see below). `request_human` and `resend_passcode` are also run
  by code from fixed states.
- Every tool call goes through the catch-all handler to `conversation/tool_runner.py::run_tool`, which checks the
  offered tools and `verification.policy.allows(action, tier)`. The customer always comes from the call, never from
  model arguments.
- Verification outcomes (asking for items, "couldn't make that out", verified, failed, decline, connect to a person)
  are fixed wording from `conversation/lines.py`, spoken by code, not the model.
- Audit event `verification.result` carries `result` (`passed`/`failed`) and `items_checked`, never values.

## Card-block flow (Phase 2)

States: `T1_VERIFIED` -> (caller asks to block a lost, stolen or suspected-fraud card) -> `AWAITING_PASSCODE` (keypad
shows; passcode texted, 5-minute expiry, at most 2 sends per call) -> `T2_VERIFIED` -> `CONFIRMING_CARD_BLOCK` -> block
done (back to `T2_VERIFIED`). Any wrong passcode, expiry with no send left, or failed block goes to a person.

- **Card selection** (`conversation/card_selection.py`): with one active card the agent asks about it directly. With
  several it asks which. More than one card is chosen only for an all-word ("both", "all of them") naming no specific
  card, or for exactly two cards in a plain "X and Y" shape. Anything negated ("not the debit", "keep the credit"),
  ambiguous, or where the card type contradicts the spoken last four digits ("credit and 3052" when 3052 is a debit
  card) chooses nothing, and the agent lists the cards again. It never chooses more cards than were clearly named.
- **Confirmation rule** (`conversation/confirmation.py`, `every_card_confirmation.py`): the block runs only after a
  clear yes, read by code, never by the model. Negations in any form ("don't", "wouldn't", "can't", "cannot", "wouldnt",
  curly apostrophes, "nahi") are not a yes. Hesitations, questions, and anything with extra words are unclear: the agent
  asks once more, then blocks nothing. With several cards pending, the yes needs a real yes-word ("yes", "okay",
  "haan", ...) or "go ahead" / "please do"; a bare "do", "go", "ahead" or "them" does not count. A request for a person
  ("can I speak to someone") goes to a person.
- **Try it in fake mode** (`CALLPILOT_PROVIDERS=fake`): start a demo call as Aarav (two active cards) or Diya, and
  type "my card is lost" in the text box. Give a date of birth (`12 April 1988`) and the last 4 digits. A one-time
  passcode is texted; read it from `GET /api/dev/outbox?customerId=<id>` (needs `CALLPILOT_DEV_OUTBOX=true`) and type
  it on the on-screen keypad (spoken digits are refused). Then pick a card if asked and say "yes" to the confirmation.
  The reference is read out and shown on the transcript and the Card security page.
- **Alerting hook.** There is no metrics counter. `audit/trail.py` logs `event=card_block.failed` and
  `event=passcode.outcome ... result=wrong` at WARNING with those stable names; alert on them. Logged details are
  limited to `LOGGABLE_DETAILS` (`decision`, `result`, `cause`, `reason`, `reference`, `ends_verification`), never a
  passcode or card number.

## Escalation inbox and handover (Slice 4)

- Every route to a person creates one `Escalation` per call: consent refused, failed verification,
  `request_human` (reason `human_requested`, or `unresolved` when the caller accepts the agent's offer
  of a person after it declined a question). Reasons: `human_requested`, `consent_refused`,
  `verification_failed`, `unresolved`, `passcode_expired`, `card_block_failed`, `fraud_review`. Statuses: `waiting`, `taken_over`, `callback_needed`, `resolved`.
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
- Audit kinds: `escalation.created` (`escalation_id`, `reason`, `reason_text`, `is_urgent`) and
  `escalation.callback_needed` (`escalation_id`, `cause`: `no_supervisor_free`, `timed_out`, `caller_left`).
- Tests can mark a supervisor free with `app.state.presence.dashboard_open(user_id, session_token)`.

## Supervisor takeover (Slice 5)

HTTP (cookie auth, camelCase). Refusals are `409 {code, message, takenOverBy}`; unknown escalation is 404.

| Path | 200 body | 409 `code` |
|---|---|---|
| `POST /api/escalations/{id}/accept` | `{escalation, audioTicket, undoSeconds: 8, recordingReminder}` | `supervisor_in_takeover`, `already_taken_over` (with `takenOverBy`), `caller_left` (callback needed or call gone), `already_resolved` |
| `POST /api/escalations/{id}/undo` | `{escalation}` (status `waiting`) | `undo_window_closed`, `not_your_takeover`, `caller_left` |
| `POST /api/escalations/{id}/end-call` | `{escalation}` (status `resolved`; waits up to 5 s) | `not_your_takeover`, `caller_left` |

`escalation` is the detail shape plus `takenOverBy` (name) and `takenOverById`.

Supervisor audio: `ws://localhost:8000/ws/supervisor-call?ticket=<audioTicket>` (direct to the backend, Origin
must be allowed, ticket single use, 30 s, bound to the accepting supervisor; bad ticket closes with 1008).
Binary both ways is 16 kHz mono 16-bit PCM (caller to supervisor, supervisor mic to caller). Server text:
`{"type":"connected"}`, `{"type":"released"}` (after undo), `{"type":"call_ended","cause":"supervisor_ended"|"caller_disconnected"|"supervisor_left"}`; each is followed by a server close. Browser text: `{"type":"fake_utterance","text":...}` (fake providers only).

SSE `escalation.updated` gains `takenOverBy` (taken_over, resolved) and `cause` (resolved); statuses
`taken_over`, `waiting` (undo), `resolved`. Supervisor turns arrive as `turn.added` and as `transcript`
messages with `speaker: "supervisor"` on the caller socket.

Rules: Undo works for 8 s after accept and only for the taker. It detaches and closes the supervisor socket,
stops the supervisor speech-to-text, flushes queued audio, hands the call back to the hold state (recording
closes again after a consent refusal), the caller hears "Thank you for waiting. I'm still connecting you to a
person." and the 2-minute hold restarts. If the supervisor socket does not connect within 10 s of accept the
takeover is undone the same way. Closing the supervisor socket without undo or end-call ends the call. Any
takeover ends the call as `Completed` (even after a consent refusal) and the escalation as `resolved`.
Audit kinds: `takeover.started`, `takeover.undone`, `takeover.ended` (`cause`). Delete the SQLite file after
pulling: `escalation` gained `taken_over_by_id` and `taken_over_by_name`.

## Failed checks, passcode resend and urgent handover (Phase 2, Slice 2)

- **No retries.** A mismatch on date of birth, digits or the passcode ends verification at once
  (`verification_failed`, no passcode is sent after a date of birth or digits mismatch) and the agent says only
  that it will connect the caller to a person. A cancelled code counts as a wrong code.
- **Expired code.** `PasscodeExpiryWatch` (ticked by `voice/call_watch.py`) notices the 5-minute expiry. While a
  send is left the agent says "Shall I send you a new one?"; a plain yes (read by code, `conversation/confirmation.py`)
  sends it, a no goes to a person with reason `passcode_expired`, anything unclear goes to the model, which has
  `resend_passcode`. When both sends are used, the expiry goes straight to a person (`passcode_expired`). While the
  offer is open `call_state.awaitingPasscode` is false (the keypad hides) and the silence watch runs again.
- **Resend.** `resend_passcode` (model tool in `AWAITING_PASSCODE`, policy tier T1) cancels the pending code and
  sends a new one in one transaction. `verification/passcode.py::MAX_SENDS_PER_CALL = 2` sends per call; asking
  for a third sends the call to a person (`unresolved`).
- **Block failure.** A block that cannot complete changes nothing, reads no reference and goes to a person with
  reason `card_block_failed`.
- **Urgency.** `escalation/urgency.py::is_urgent(context)` is true for reason `fraud_review`, or for any handover
  on a call that asked to block a card and has not blocked it. `Escalation.is_urgent` and
  `Escalation.card_block_intent` are stored once and never cleared (callback needed keeps them). The inbox lists urgent
  escalations first. `escalation.created` (SSE and audit) carries `isUrgent` / `is_urgent`.
- **Handover summary.** `cardBlock {intent, statusLabel}` plus passcode entries in `verificationTimeline`:
  `{check: "One-time passcode", result: "sent" | "passed" | "wrong" | "expired", atIst}`. The passcode is never in the
  summary, the transcript, the logs or the audit trail.
- **Audit.** `passcode.outcome` carries `result` (`sent`, `passed`, `wrong`, `expired`), `send_number` and
  `ends_verification`. An expiry has `ends_verification=true` when no send is left, or when the caller turns down the
  new code and goes to a person (a second `expired` event for the same send).
