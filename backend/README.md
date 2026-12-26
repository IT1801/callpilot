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
- Seeded "Calling as" customers: nine fictional Nova Bank customers (Vikram Sethi, Neha Joshi, Arjun Rao and Sana Qureshi each have an active loan and no cards or transactions, so each ring scenario can use its own borrower) (`GET /api/demo/customers`).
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

- **Phase 3 changes the schema (no migrations): delete `backend/callpilot.db` before starting.** It adds campaigns,
  borrowers, call attempts, promises to pay and contact holds, plus `call.direction` and `call.campaign_id`.
- `CALLPILOT_RING_TIMEOUT_SECONDS` (default `30`): how long a softphone rings before the attempt counts as "No answer".
- `CALLPILOT_DEMO_CLOCK_OFFSET` (dev only, signed whole minutes such as `600`; empty means off): shifts the clock of the
  whole app, so calling hours and attempt times can be shown at any time of day. Anything else stops startup.

## Outbound reminder call (Phase 3)

A signed-in user uploads a borrower list, creates a campaign and starts a run. The run dials the borrowers one at a time,
in file order. In the demo the call rings on a borrower "softphone"; answering opens the same voice pipeline as the demo
call. The agent asks for recording consent and "May I speak with {first name}?", verifies date of birth plus the last
4 digits, sends a passcode, and only after the keypad passcode passes does it say what is overdue. It then asks for an
amount and date, reads them back, and records the promise only after code hears a plain "yes".

Sample files: `samples/borrowers-sample.csv` (Aarav, Diya, and Karan in `Asia/Dubai`) and `samples/borrowers-with-errors.csv` (one row for each row-level error). **New customers were seeded, so delete `backend/callpilot.db` once more.** Columns: `customer_id`,
`loan_id`, `overdue_amount`, `overdue_since`, optional `timezone`. A borrower outside 08:00 to 19:00 in their own time is
skipped and the row says "Skipped: outside calling hours".

Play it in fake mode (`CALLPILOT_PROVIDERS=fake`):

1. Sign in, then `POST /api/campaigns` with a `name` and the sample `file` (multipart). Keep the returned `id`.
2. Play the borrower's softphone: open `GET /api/softphone/events?customerId=cust-aarav` (Server-Sent Events). It must
   stay open, or the run records "No answer" at once.
3. `POST /api/campaigns/{id}/run`. The stream sends `{"type":"ringing","ticket":"...","caller":"Nova Bank"}`.
4. Open `ws://localhost:8000/ws/softphone?ticket=<ticket>` (same frames as the demo call) and send `fake_utterance`
   messages: `yes`, `it's me`, `12 April 1988 and 4821`. Read the passcode from `GET /api/dev/outbox?customerId=cust-aarav`
   and send it as a `dtmf` message. Then say `5000 by 2027-01-10` (any date from today to 14 days ahead) and `yes`.
5. `GET /api/campaigns/{id}` shows the borrower row as `promise_to_pay` with the amount and date.

**Who answered (Slice 4).** After consent the agent asks "May I speak with {first name}?". "It's me" goes on to date of
birth and digits. "Not available" and a third party ("I'm his wife") hear "Thank you, we'll try another time." and the call
ends: no purpose, no message, no callback (outcome Connected, detail `not_available`). A wrong number hears an apology, the
call ends, and the borrower is never dialled again in that campaign (detail `wrong_number`; the row gets the final state at
once). An unclear answer is asked once more, and a second unclear answer is Not available. "Why are you calling?" before the
passcode gets the fixed line "I can share that once I've confirmed I'm speaking with {first name}." (a narrow phrase list in
code, plus the `ask_call_purpose` tool). Outcome details: `not_available`, `wrong_number`, `consent_refused`,
`verification_failed` (a wrong date of birth or digits, or a wrong passcode; the agent never says which), `no_promise`,
`handed_to_person`, `borrower_hung_up`. Outbound escalations are not urgent and use the existing inbox; the handover packet
(`handoverSummary.outbound`) has `campaignName`, `overdueAmountLabel`, `promiseStatusLabel`, `isVerifiedForLoan` and
`notVerifiedWarning` ("Not verified: don't discuss the loan" below T2, else null). The packet is for the supervisor only: the
summary writer never receives it.

**Promise rules (Slice 5).** A promise needs a date from today up to 14 days ahead (IST, the app clock, so the demo clock
offset applies) and a whole-rupee amount from 1 up to the overdue amount; less than the full overdue amount is stored with
`isPartial: true` (campaign row `promise.isPartial`; the handover `promiseStatusLabel` ends with " (partial)"). The model
extracts the amount and date with `propose_promise`; code validates them. A date the caller named in their own words
("next Friday", "the 10th", "tomorrow", "10 January", "in 3 days") is resolved by code from what they said and wins over the
model's date (a weekday means its next occurrence, 1 to 7 days ahead; two different dates in one answer fall back to the
model). Fixed lines, in order of use:

- Date outside the window: "I can only take a promise for a date up to {latest date}. On which date, from today up to then,
  will you pay?"
- Amount above overdue: "The overdue amount is {amount}, so I can't take a promise for more than that. How much will you
  pay?"
- Both limits broken at once (counts as the single re-ask): "I can only take a promise for a date up to {latest date}, and
  the overdue amount is {amount}, so I can't take more than that. How much will you pay, and on what date?"
- Unreadable amount or date: "Sorry, I didn't get that. How much will you pay, and on what date?"
- A second answer still outside the limits: "I'm sorry, I couldn't take a promise with those details. Would you like me to
  connect you to a person?" (nothing recorded, Connected + `no_promise`). `decline_to_promise(cannot_commit)` says the same;
  `decline_to_promise(bad_time)` says "I'm sorry for the trouble. We'll try another time. Goodbye." and ends the call.
- Read-back: "Just to confirm: you will pay {amount} on {date}. Is that right? Please say yes or no." A no (or a second
  unclear answer) records nothing and says "No problem. How much will you pay, and on what date?" once; a second no gives the
  No-promise line. An unclear answer is read back once: "Sorry, I didn't catch that. ...". Yes is read by code
  ("yes", "that's right", "correct", "haan", "haan ji", "ji haan").
- Recorded: "Thank you. I've noted that you will pay {amount} on {date}. Goodbye."

Only one promise can be recorded per call. On outbound calls a free reply from the model is held one sentence at a time and
replaced by "I'm sorry, I can't help with that on this call. Would you like me to connect you to a person?" if it contains
threatening or shaming words (legal action, police, defaulter, seize, family, employer and similar); the original is never
spoken.

**Dispute and stop calling (Slice 6).** After the right-party check (verification, passcode and T2 states too), the
`record_contact_request(kind: dispute | stop_calling)` tool and a narrow, negation-aware phrase list in code ("I dispute",
"stop calling", "don't call me again", "remove my number", "never call me", "no more calls") catch the request; "I can't pay
right now" is neither, and "don't stop calling" or "I'm not disputing" do not match. The agent says, in one reply:

- dispute: "I've noted your dispute. A person will review it."
- stop calling: "I've noted that. You won't receive more reminder calls."
- then, for both: "Would you like me to connect you to a person now, or would you prefer a callback?"

The borrower gets a permanent `ContactHold` (reason `dispute` or `stop_calling`, the first one stays), the borrower's row in
this campaign becomes final (`opted_out`) and the attempt outcome is `opted_out` (no detail). Every other campaign, a run in
progress and campaigns created later skip the borrower with "Skipped: on hold (dispute)" or "Skipped: on hold (stop calling)".
Every request writes a `contact_hold.placed` audit event (`customer_id`, `campaign_id`, `reason`, `tier`) with the IST time.
A non-urgent escalation with the reason `dispute` or `stop_calling` is always created (even if the borrower hangs up). Yes (or
"now", or asking for a person): the Phase 1 handover. No, "callback" or "later": "Okay. I'll arrange for a person to call you
back." and then "Thank you for your time. Goodbye." and the escalation is `callback_needed` (`CallbackCause.CALLBACK_REQUESTED`).
With no supervisor free the existing callback path applies. Nothing before T2 mentions the loan, and after a request the model
no longer sees the overdue amount.

**Contact rules (the product enforces them, not the script).** All times are the app clock (shifted by
`CALLPILOT_DEMO_CLOCK_OFFSET` when set). Before every dial the run engine checks, in this order: a final outcome in this
campaign (never dialled again), a contact hold, the attempt cap, then calling hours.

- Calling hours: 08:00 up to (not including) 19:00 in the borrower's timezone (`Asia/Kolkata` when empty). A call that
  started inside the hours is never cut off at 19:00.
- Cap, counted per borrower across all campaigns, every attempt whatever its outcome (answered, no answer, declined,
  failed, still pending): at most 1 per IST calendar day (frees up at the next IST midnight) and 3 in the last 7 x 24 hours
  (frees up when the third-newest attempt is 7 days old). A skipped borrower uses no attempt. The attempt is saved before the
  softphone rings.
- Skip labels on the borrower row: "Skipped: outside calling hours", "Skipped: daily limit reached", "Skipped: weekly limit
  reached". The row also carries `attemptsLast7Days` and `nextEligibleIst`, which is the later of the cap release and the next
  calling window in the borrower's timezone.

**Campaign detail rows** carry `skipReason` and `nextEligibleIst` from the same live decision (a borrower who could be dialled
now has neither), plus `attemptsLast7Days` and `lastCallId` (the call detail link). `GET /api/calls` and `GET /api/calls/{id}`
add `direction: "outbound"` and `campaignName` for outbound calls only; inbound calls omit both keys.

**Stop run.** `POST /api/campaigns/{id}/stop` answers 202, or 409 `{code: "not_running", message: "This campaign is not
running"}` (404 for an unknown id). No more borrowers are dialled, a call already answered finishes normally, and a ring
nobody has answered is cancelled and recorded as "No answer" (it still counts as an attempt). The campaign then shows
"Stopped" and can be run again. Only one run can be active across all campaigns: a second start gets 409 `run_in_progress`.

**Demo clock.** `GET /api/campaigns/clock` (signed in) returns `{isShifted, nowIst}`. `isShifted` is true whenever
`CALLPILOT_DEMO_CLOCK_OFFSET` is set. Inbound demo calls keep working while a run is active.

`POST /api/softphone/decline {ticket}` declines a ring. Declining, 30 s without an answer or no open softphone all give
"No answer". Only one run can be active at a time (409 `run_in_progress`).

- **Warning: `GET /api/softphone/events`, `POST /api/softphone/decline` and `/ws/softphone` need no sign-in.** Like the dev
  outbox, anyone who can reach the backend can listen for a borrower's ring and answer it with the single-use ticket. They
  would still have to pass date of birth, digits and the passcode before hearing anything about the loan, but the passcode is
  readable from the dev outbox. Do not expose these on a shared or deployed instance.
- Nothing about the loan is spoken, sent to the model, recorded or logged before the passcode passes.
- Not built yet: lifting a hold (Phase 4). No route or code path lifts or edits a `ContactHold`.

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
| `POST /api/campaigns/preview` (multipart `file`) | cookie | 200 `{fileName, rowCount, errors:[{row, message}]}`; show a row error as `Row {row}: {message}`. `row` is null for a whole-file error (show `message` alone); 413 over 1 MB |
| `POST /api/campaigns` (multipart `name`, `file`) | cookie | 201 campaign `{id, name, createdAtIst, status, borrowerCount}`; 422 `{errors, nameError?}` |
| `GET /api/campaigns`, `GET /api/campaigns/{id}` | cookie | list newest first; detail with `attempted`, `total`, `callsMade`, `outcomeCounts` and `borrowers[]` |
| `POST /api/campaigns/{id}/run` | cookie | 202; 409 `{code: "run_in_progress" or "campaign_finished", message}`; 404 |
| `POST /api/campaigns/{id}/stop` | cookie | 202; 409 `{code: "not_running", message}`; 404 |
| `GET /api/campaigns/clock` | cookie | `{isShifted, nowIst}` |
| `GET /api/softphone/events?customerId=` | none | SSE ring stream: `ringing {ticket, caller}` and `ring_ended` |
| `POST /api/softphone/decline` `{ticket}` | none | 204 |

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
