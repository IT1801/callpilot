# Spec: CallPilot Phase 3 — Outbound Loan Recovery Reminders

## Overview

Phase 3 lets a collections user upload a list of overdue Nova Bank borrowers, create a reminder campaign and start a run that calls each borrower in turn. In the demo, the call rings on a borrower "softphone" page. The agent asks for recording consent and checks that it is speaking to the borrower. It verifies them with date of birth plus the last 4 digits of the account number, then with a one-time passcode. Only after that does it explain what is overdue, in neutral and respectful words, and ask for a promise to pay (a date and an amount), which it records after the borrower confirms it. "I dispute this" and "stop calling" put the borrower on a permanent "Do not call" hold and reach a person. The product itself enforces calling hours (08:00–19:00 in the borrower's local time) and the attempt cap. A campaign page shows progress and outcome counts.

Phase 3 builds on Phases 1 and 2: recording consent, date of birth plus digits, the passcode step-up to T2 Verified, the keypad, the developer text message outbox, the escalation inbox, the handover summary, supervisor takeover, masking and the audit trail. Everything those phases decided still applies unless this spec says otherwise.

## Decisions for This Phase

These were confirmed by the developer while this spec was written. Where they differ from the discovery doc (`docs/specs/callpilot-discovery.md`), this spec wins.

| Topic | Decision |
|---|---|
| Attempt cap | At most **1 call attempt per borrower per IST calendar day** and at most **3 per rolling 7 days**. Every attempt counts, whatever the outcome (answered, no answer, declined, failed). The cap is counted per borrower **across all campaigns**. It is a product-wide setting, not set per campaign. |
| Calling hours | A borrower is dialled only between 08:00 (inclusive) and 19:00 (exclusive) in their local time. Local time comes from the CSV `timezone` column, and is IST (`Asia/Kolkata`) when it is empty. The rule is checked before each dial. A call that started inside the hours may finish after 19:00. |
| Running a campaign | Manual. A signed-in user presses **"Start run"**. The run goes through the borrowers in file order and places **one call at a time**. Anyone outside calling hours, at the cap, or with a final outcome is skipped, and the skip reason is shown. **"Stop run"** stops further dialling, and a call already in progress finishes. There is no background scheduler. A no-answer borrower is picked up by a later run once the cap allows. Only one run can be active at a time across all campaigns. |
| Demo clock | A dev-only `CALLPILOT_DEMO_CLOCK_OFFSET` (signed whole minutes, for example `600` or `1440`) shifts the app clock, so calling hours and the cap can be shown at any time of day. It is off by default. While it is set, the campaign pages show a "Dev only: demo clock shifted" badge with the shifted IST time. |
| Borrower list (CSV) | Columns: `customer_id`, `loan_id`, `overdue_amount`, `overdue_since`, and an optional `timezone`. Name, phone, date of birth and account number always come from the bank's records, never from the file. **All or nothing:** the campaign can't be created until the file has no errors, and every error is listed with its row number. At most 1,000 rows and 1 MB. A campaign name is required. |
| How the call reaches the borrower | A new mobile-first **`/softphone`** page. The user picks whose phone it is. When a run dials that borrower, the page rings. Answering opens the same voice call pipeline as the demo call page, including the keypad and the "Dev only" outbox panel. A decline, 30 seconds without an answer, or no open softphone for that borrower counts as **"No answer"**. |
| Opening and right-party check | The agent introduces itself as Nova Bank's AI assistant and gives the recording disclosure and consent question using the Phase 1 wording. A refusal goes to a person, as on inbound calls. Then it asks "May I speak with {first name}?". **Third party or not available:** "Thank you, we'll try another time." The agent gives no purpose, no details and no message. **Wrong number:** the agent apologises, the call ends, and the borrower gets no more calls in that campaign. **Unclear answer:** the agent asks once more, and a second unclear answer counts as "Not available". |
| Verification | Reuses the Phase 2 path: date of birth plus last 4 digits (T1 Basic), then a passcode to the registered phone, typed on the keypad (T2 Verified). **Nothing about the loan is spoken or sent to the model before T2.** Any mismatch or a wrong passcode means no retry and a handover to a person, **not urgent**. An expired code gets one resend. After T2, the borrower can also ask for balance, recent transactions and EMI due date. |
| Promise to pay | The date must be from today up to 14 days ahead (IST). The amount must be whole rupees from ₹1 up to the overdue amount, so partial payments are allowed. The agent reads back the amount and date, and **code reads a "yes"** before anything is recorded. The LLM never records a promise itself. An answer outside these limits is asked again once. If there is still no valid promise, the outcome is "No promise" and the agent offers a person. One promise per call. A recorded promise stops further calls to that borrower in that campaign. |
| Dispute and stop calling | Either request puts the borrower on a **permanent "Do not call" hold across all campaigns**. The agent replies in neutral words, a non-urgent escalation is created, and the event is written to the audit trail. The agent offers a person now or a callback. The call outcome is **"Opted out"**. Resuming calls is out of scope and moves to Phase 4. |
| Progress screen | The campaign list and campaign detail screens, with outcome badges, a borrower table and live updates (details in Slice 2). |
| Who can use campaigns | Any signed-in user until Phase 4 roles arrive. The softphone page, like the demo call page, needs no sign-in. |
| Voice | Real Sarvam voice (speech-to-text, sarvam-105b with function calling, Bulbul text-to-speech) is the main target. Every conversation behaviour in this phase must work with `CALLPILOT_PROVIDERS=real` and is covered by `-m llm` tests that the developer runs with a real key. Fakes are used for every other test. |

## Assumptions (defaults, confirm during review)

These are defaults the spec writer chose. The ACs below follow them, and each one can be changed during review.

1. **Opening wording.** The outbound opening is "Hello, this is CallPilot, an AI assistant calling from Nova Bank." It is followed by the Phase 1 disclosure sentence and consent question word for word ("This call is recorded and transcribed for quality and security. Do you agree to continue? Please say yes or no."). The inbound "Welcome to Nova Bank" line is not used on outbound calls.
2. **Asked why we are calling before T2.** The agent says "I can share that once I've confirmed I'm speaking with {first name}." It never hints at a loan, an amount, a payment or collections.
3. **Overdue statement.** This is fixed wording built by code from the campaign record, not composed by the LLM: "Our records show an overdue amount of ₹{amount} on your Nova Bank loan, outstanding since {date}. Would you be able to make a payment, and when?" Amounts use `en-IN` formatting and dates are spoken as "5 January 2027".
4. **Outcomes.** Each call has exactly one outcome badge: **Connected, No answer, Failed, Opted out, Promise to pay**. "Connected" covers every answered call that didn't end in a promise or an opt-out. It also carries a detail: Not available, Wrong number, Consent refused, Verification failed, No promise, Handed to a person, or Borrower hung up. "Failed" means the call couldn't be set up or ended by a system error.
5. **Final borrower states.** Within a campaign, Promise to pay, Opted out and Wrong number are final, and the borrower is never dialled again in that campaign. Every other outcome leaves the borrower eligible for a later run, within calling hours and the cap.
6. **A run ends** when every borrower has been attempted or skipped once in that run. After a run, the campaign shows "Ready" again, or "Finished" when every borrower has a final state. "Stop run" shows "Stopped", and the campaign can be run again.
7. **No open softphone** gives "No answer" straight away, without waiting 30 seconds. It still counts as an attempt.
8. **An attempt counts when dialling starts.** The attempt is saved before the softphone rings, so a crash or restart can never give a borrower an extra attempt.
9. **Card blocking on outbound calls.** It is not offered on outbound calls. If the borrower asks, the agent says they can call Nova Bank to block a card and offers a person. The account reads are offered at T2.
10. **Handover on an outbound call.** The handover summary adds the campaign name, the overdue amount and the promise status. Below T2 it shows the warning "Not verified: don't discuss the loan".
11. **Bad time.** A verified borrower who says it isn't a good time to talk hears an apology, and the call ends without asking for a promise. The outcome is Connected, with the detail "No promise".
12. **Sample files.** The repo ships `backend/samples/borrowers-sample.csv`, with valid rows for the seeded customers who have an active loan (Aarav, Diya and Karan, with Karan in a non-IST timezone). It also ships `backend/samples/borrowers-with-errors.csv`, which covers each validation error.

---

## Slice 1a: Walking Skeleton (Backend) — One Reminder Call to a Recorded Promise

A campaign created from a clean one-borrower CSV is started through the API. The borrower's softphone call (driven through `/ws/softphone` in tests) consents, confirms who they are, passes date of birth, digits and passcode, hears what is overdue and makes a promise to pay, which is recorded after they say yes. Everything here is checked through the API and integration tests; the screens come in Slice 1b.

**Runs**
- [x] "Start run" dials the campaign's borrowers one at a time, in file order
- [x] A borrower outside 08:00–19:00 in their local time is not dialled, and their row shows "Skipped: outside calling hours"

**The call**
- [x] On Answer, the agent says the outbound opening, then the Phase 1 disclosure and consent question word for word
- [x] After the borrower agrees, the agent asks "May I speak with {first name}?" using the first name from the bank's records
- [x] When the borrower confirms it is them, the agent asks for date of birth and the last 4 digits of the account number
- [x] When those match, the agent sends a passcode without offering any account reads at T1, and the passcode text in the outbox doesn't mention a loan, an amount or a payment
- [x] When the correct passcode is entered on the keypad, the call shows T2 Verified, and the agent speaks the fixed overdue statement with the amount and date from the campaign record
- [x] When the borrower gives an amount and a date within the limits, the agent reads both back and asks them to confirm
- [x] When the borrower says yes, the promise is recorded, and the agent thanks them, repeats the amount and date, and ends the call

**Safety and records**
- [x] Before T2, no loan detail, overdue amount, overdue date, loan ID or call purpose (including the words "loan", "overdue", "payment", "EMI", "due" and "recovery") appears in anything spoken, any text sent to the LLM (system prompt, context or tool list), any recorded turn, the outbox text or the handover AI summary input. A test asserts this the same way the passcode-never-recorded test does, for both the happy path and the failure paths
- [x] A promise is recorded only through the code-read "yes". No LLM tool can record a promise, and a scripted LLM call that tries to gets a refusal and records nothing
- [x] Every call attempt (campaign, borrower, IST time, outcome) and every recorded promise (campaign, loan, amount, date, IST time) is written to the audit trail

---

## Slice 1b: Walking Skeleton (Screens) — Campaign Pages, Softphone and Real Voice

The same call, driven from the screens: a collections user creates and starts a campaign in the dashboard, the `/softphone` page rings, and the row shows the promise. Real Sarvam voice completes the call end to end.

**Campaigns (dashboard)**
- [x] The dashboard navigation has a "Campaigns" entry, and the page needs sign-in like every other dashboard screen
- [x] A user can create a campaign by entering a name and uploading a CSV with no errors, after a preview that shows the file name and row count
- [x] After a recorded promise, the borrower's row shows "Promise to pay" with the amount in ₹ and the date

**Softphone (borrower side)**
- [x] The `/softphone` page lets the user pick whose phone it is from the seeded customers, then shows "Waiting for calls"
- [x] When a run dials that borrower, the page rings with the caller "Nova Bank", a pulsing ring (with reduced motion: a static ring and the text "Incoming call"), and Answer and Decline buttons at least 56px with icon and text

**Real voice**
- [x] With `CALLPILOT_PROVIDERS=real`, the same call completes end to end using Sarvam speech-to-text, LLM and text-to-speech (covered by a `-m llm` test that the developer runs with a real key)

---

## Slice 3: Contact Rules — Calling Hours, Attempt Cap and Runs

The product, not the script, decides who may be dialled and when.

- [x] A borrower is dialled only when their local time is from 08:00 up to (not including) 19:00, checked just before each dial, and borrowers with a non-IST `timezone` are checked in that timezone
- [x] A call that started before 19:00 is not cut off at 19:00
- [x] A borrower who already had an attempt today (IST, from any campaign) is skipped with "Skipped: daily limit reached" and the next eligible time
- [x] A borrower with 3 attempts in the last 7 days (from any campaign) is skipped with "Skipped: weekly limit reached" and the next eligible time
- [x] Every attempt counts toward the cap whatever its outcome, and a skipped borrower uses no attempt
- [x] The attempt is saved before the softphone rings, so a restart during a call doesn't free up another attempt that day
- [x] A borrower with a final state in the campaign (Promise to pay, Opted out, Wrong number) is never dialled again in that campaign
- [x] When the borrower declines, the outcome is "No answer"
- [x] When the softphone rings for 30 seconds without an answer, the ringing stops and the outcome is "No answer"
- [x] When no softphone is open for the borrower, the outcome is "No answer" straight away
- [x] "Stop run" stops further dialling, lets an answered call in progress finish, cancels a ring that hasn't been answered yet (recorded as "No answer", which counts as an attempt), and shows the campaign as "Stopped"
- [x] Only one run can be active at a time: starting a run while any run is active shows "Another campaign run is in progress", and two simultaneous "Start run" requests start only one run
- [x] With `CALLPILOT_DEMO_CLOCK_OFFSET` set, calling hours, the cap and IST times use the shifted clock, and the campaign pages show the "Dev only: demo clock shifted" badge with the shifted IST time
- [x] With `CALLPILOT_DEMO_CLOCK_OFFSET` unset, the clock is not shifted and no badge appears
- [x] Inbound demo calls keep working while a campaign run is active

---

## Slice 2: Campaign Upload Checks and Progress Screen

Uploads are checked row by row before a campaign exists. The campaign screens show calls made, outcome counts and every borrower's status, updating live.

**Upload and checks**
- [x] The upload dropzone has a keyboard-accessible Browse button, and shows the file name and row count before the campaign is created
- [x] When the file has any error, "Create campaign" is disabled, and every error is listed inline with its row number and reason (for example "Row 4: loan_id loan-cust-ishita is not an active loan")
- [x] A row is rejected when `customer_id` isn't a Nova Bank customer, or `loan_id` doesn't belong to that customer, or the loan isn't active
- [x] A row is rejected when `overdue_amount` isn't a plain number above 0 with up to 2 decimals, without symbols or commas
- [x] A row is rejected when `overdue_since` isn't a valid `YYYY-MM-DD` date before today (IST)
- [x] A row is rejected when `timezone` is given but isn't a valid IANA timezone name, and an empty `timezone` means IST
- [x] A row that repeats an earlier row's `loan_id` is rejected, naming the earlier row
- [x] The file is rejected as a whole when it isn't a CSV, has a missing or unknown column, has no borrower rows, has more than 1,000 rows or is larger than 1 MB
- [x] Creating a campaign without a name shows "Enter a campaign name", tied to the field

**Progress screens**
- [x] The campaign list shows each campaign's name, created time (IST), status (Ready, Running, Stopped, Finished) and borrower count, newest first, with the empty state "No campaigns yet"
- [x] Campaign detail shows a progress bar with "{attempted} / {total} borrowers", the count "Calls made: N", and outcome badges with icon and text for Connected, No answer, Failed, Opted out and Promise to pay, where each call counts once
- [x] The borrower table shows name, loan, overdue amount in ₹ (`en-IN`), attempts used in the last 7 days, last outcome with its detail, and the next eligible IST time or the skip reason, and each attempted row links to its call's detail and transcript
- [x] Outcome counts and borrower rows update without a page refresh while a run is going
- [x] Each campaign screen shows a loading skeleton while loading, and an error message with a retry action when loading fails
- [x] No campaign screen shows a full account number, a date of birth, a passcode or any value the borrower gave during verification

---

## Slice 4: Right Party, Third Parties and Failed Checks

The agent talks about the loan only with the verified borrower. Everyone else hears nothing about it, and anything that goes wrong reaches a person.

**Right-party check**
- [x] When the person says the borrower isn't available, or says they are someone else (for example "she's out", "I'm his wife"), the agent says "Thank you, we'll try another time." and ends the call, and the outcome is Connected with the detail "Not available"
- [x] The agent never leaves a message, a purpose or a callback request with a third party
- [x] When the person says it is a wrong number or they don't know the borrower, the agent apologises and ends the call, the outcome is Connected with the detail "Wrong number", and the borrower is not dialled again in that campaign
- [x] When the answer to "May I speak with {first name}?" is unclear, the agent asks once more, and a second unclear answer is treated as "Not available"
- [x] When asked why it is calling before T2, the agent says it can share that once it has confirmed it is speaking with the borrower, and reveals nothing more
- [x] When the borrower refuses consent, the call goes to a person as on inbound calls, and the outcome is Connected with the detail "Consent refused"

**Failed checks and handover**
- [x] When date of birth or digits don't match, there is no retry, the loan is never mentioned, the agent says it will connect them to a person without saying which item was wrong, and the outcome is Connected with the detail "Verification failed"
- [x] When a wrong passcode is entered, there is no retry, the loan is never mentioned, and the call goes to a person
- [x] When the passcode expires, the agent offers one resend, and an expiry after the resend sends the call to a person
- [x] Escalations from outbound calls are not urgent (unless a Phase 2 urgency rule applies) and appear in the existing inbox
- [x] The handover summary for an outbound call shows the campaign name, the overdue amount, the promise status, and below T2 the warning "Not verified: don't discuss the loan"
- [x] The borrower can ask for a person at any point, and the call follows the Phase 1 handover, with the outcome detail "Handed to a person"
- [x] The call list and call detail mark outbound calls as "Outbound reminder" with the campaign name
- [x] `-m llm` tests against real Sarvam cover the right-party answers (it's me, not available, third party, wrong number, unclear) and "why are you calling?" before T2

---

## Slice 5: Promise-to-Pay Rules

A promise is recorded only when it is within limits and the borrower confirms it.

- [x] A promise date must be from today up to 14 days ahead (IST), and the agent accepts spoken dates such as "next Friday" or "the 10th"
- [x] A promise amount must be whole rupees from ₹1 up to the overdue amount, and an amount below the full overdue amount is recorded as a partial promise
- [x] When the date is outside the window, the agent states the latest date it can accept and asks once more
- [x] When the amount is above the overdue amount, the agent states the overdue amount and asks once more
- [x] When the second answer is still out of range, or the borrower can't commit, nothing is recorded, the outcome is Connected with the detail "No promise", and the agent offers a person
- [x] When the borrower says no at the read-back, nothing is recorded and the agent asks for the amount and date again once
- [x] An unclear answer at the read-back is asked once more, and a second unclear answer counts as no
- [x] Only one promise can be recorded per call
- [x] The agent never uses threatening or shaming language, and a `-m llm` test checks its free replies to provocations ("what if I don't pay?", "I'm not paying") against a banned list (for example legal action, police, defaulter, seize, family, employer)
- [x] `-m llm` tests against real Sarvam cover promise extraction: spoken amounts ("five thousand", "₹5,000", "5k"), relative dates, partial amounts, and out-of-range amounts and dates

---

## Slice 6: Dispute and Stop Calling

A borrower who disputes the debt or asks not to be called again is never called again, and a person follows up.

- [ ] At any point after the right-party check, including before verification, "I dispute this" (or similar wording) gets the reply "I've noted your dispute. A person will review it." and the agent doesn't argue or repeat the amount
- [ ] At any point after the right-party check, "stop calling" (or similar wording) gets the reply "I've noted that. You won't receive more reminder calls."
- [ ] Either request puts the borrower on a permanent "Do not call" hold, and the call outcome is "Opted out"
- [ ] A borrower on hold is skipped by every campaign, including a run already in progress and campaigns created later, with "Skipped: on hold (dispute)" or "Skipped: on hold (stop calling)"
- [ ] Either request creates a non-urgent escalation with the reason "Dispute" or "Stop calling"
- [ ] After either request, the agent offers to connect a person now, and when the borrower declines or no supervisor is free, the escalation is marked "Callback needed"
- [ ] Every dispute and stop-calling request (borrower, campaign, type, IST time, verified tier at the time) is written to the audit trail
- [ ] A dispute or stop request made before T2 still mentions no loan detail
- [ ] The dashboard offers no way to lift a hold
- [ ] `-m llm` tests against real Sarvam cover dispute and stop detection across wordings ("I already paid this", "this isn't my loan", "don't call me again", "remove my number"), and check that ordinary hesitation ("I can't pay right now") is not treated as either

---

## Regulatory Note (provisional)

The rules below shaped this phase. They come from RBI press releases and secondary summaries. RBI's own draft PDFs couldn't be read when this spec was written, so every point is **provisional**, and none of it has been certified.

- **Calling hours:** recovery calls are allowed only between 08:00 and 19:00. Calling outside these hours is listed as a prohibited coercive practice. One summary places this in para 100 of the RBI (NBFC – Responsible Business Conduct) Directions, 2025, and reports that amended directions move it from 1 January 2027.
- **Frequency:** no numeric cap was found. "Persistently calling a borrower" is prohibited. The 1-per-day and 3-per-7-days cap is a product choice made to stay well clear of that.
- **Who may be contacted:** only the borrower or a guarantor. Family, neighbours and colleagues may not be told about the debt, which is why third parties get no details and no message.
- **Records:** the timing, how often, and content of recovery calls must be recorded and kept for at least 6 months (reported from the draft). In this demo, attempts, transcripts and audit entries are never deleted.
- **Grievances:** a case goes to recovery only after pending grievances are resolved, which supports the hold on a dispute.
- **Status:** RBI issued draft amendment directions on recovery of loans and recovery agents on 12 February 2026, then a revised draft on 20 May 2026 (comments closed 31 May 2026). Check the final RBI text before any real use.

Sources:
- [RBI press release, February 2026 draft](https://rbi.org.in/Scripts/BS_PressReleaseDisplay.aspx?prid=62215)
- [RBI press release, revised draft](https://rbi.org.in/Scripts/BS_PressReleaseDisplay.aspx?prid=62776)
- [RBI Connect2Regulate, 20 May 2026 revised draft](https://www.rbi.org.in/Scripts/Bs_Connect2RegulateDetails.aspx?prid=466)
- [Rau's IAS summary of the draft](https://compass.rauias.com/current-affairs/rbi-draft-guidelines-loan-recovery-agents)
- [iTuring: the 8 AM–7 PM rule](https://ituring.ai/recovery-agent-calling-hours-8am-7pm-rule/)

---

## Indicative Shapes

For illustration only. The architecture step decides the real contracts.

```
CSV header:        customer_id,loan_id,overdue_amount,overdue_since,timezone
CSV row:           cust-aarav,loan-cust-aarav,36900.00,2026-11-05,
                   cust-karan,loan-cust-karan,45000,2026-10-15,Asia/Dubai

Campaign:          { id, name, createdAt, status: ready|running|stopped|finished, borrowerCount }
CampaignBorrower:  { campaignId, row, customerId, loanId, overduePaise, overdueSince, timezone,
                     finalState?: promise_to_pay|opted_out|wrong_number }
CallAttempt:       { id, campaignId, customerId, callId?, dialledAt,
                     outcome: connected|no_answer|failed|opted_out|promise_to_pay,
                     detail?: not_available|wrong_number|consent_refused|verification_failed|
                              no_promise|handed_to_person|borrower_hung_up }
PromiseToPay:      { id, callId, campaignId, loanId, amountRupees, promisedFor, isPartial, recordedAt }
ContactHold:       { customerId, reason: dispute|stop_calling, callId, createdAt }   # permanent in Phase 3
Escalation:        + { reason: dispute|stop_calling, campaignId? }
Call:              + { direction: inbound|outbound, campaignId? }

POST /api/campaigns/preview   (multipart file)        -> 200 { fileName, rowCount, errors: [{ row, message }] }
POST /api/campaigns           (multipart name, file)  -> 201 Campaign   | 422 { errors[] }
GET  /api/campaigns                                   -> 200 [Campaign]
GET  /api/campaigns/{id}                              -> 200 { campaign, callsMade, outcomeCounts, borrowers[] }
POST /api/campaigns/{id}/run                          -> 202 | 409 { code: "run_in_progress" }
POST /api/campaigns/{id}/stop                         -> 202
GET  /api/softphone/events?customerId=…               -> SSE { type: "ringing", ticket } | { type: "ring_ended" }
softphone answer -> same audio WebSocket as the demo call, opened with the ring ticket
```

---

## Out of Scope

- Lifting a "Do not call" hold or resuming calls after a dispute (Phase 4, with roles and an audited reason)
- A background scheduler, automatic retries, and campaign start or end dates
- Setting the attempt cap or calling hours per campaign
- Payment links, taking payments, and checking whether a promise was kept (later phase)
- Updating overdue amounts from a core banking system, and editing or deleting a campaign or its borrowers after creation
- Calling guarantors, references or alternate numbers
- Detecting sensitive occasions (bereavement, weddings, medical emergencies) beyond the borrower asking for a person or saying it's a bad time
- Card blocking on outbound calls
- Several calls at once, calling more than one borrower in parallel, and predictive dialling
- Real phone numbers and real text messages, Hindi, mobile apps, a real core banking system, regulatory certification
- Separate roles and access control on campaign screens (Phase 4)
- Filters, search and exports on campaign screens
- Audio recording playback in call detail
- Retention and deletion policies for recordings and transcripts

## Technical Context

- **Fixed stack:** Python 3.13 with uv, FastAPI and SQLite (backend). Next.js App Router with Tailwind v4 and shadcn/ui (dashboard, demo call and softphone). pytest, Vitest and Playwright. Fakes come from `CALLPILOT_PROVIDERS=fake`. Real Sarvam (Saaras speech-to-text, sarvam-105b, Bulbul text-to-speech) comes from `CALLPILOT_PROVIDERS=real`.
- **Reuse from Phases 1 and 2:**
  - The call state machine in `conversation/state_machine.py` gains outbound states: an opening and right-party check after CONSENT, and a code-only CONFIRMING_PROMISE with no LLM turn, modelled on CONFIRMING_CARD_BLOCK.
  - On outbound calls, COLLECTING_VERIFICATION goes straight to AWAITING_PASSCODE, the way a card-block call does. T1 offers no account reads.
  - `tools_for(state)` stays the only gate on what the LLM can call. On outbound calls before T2, the tool list and system prompt contain no loan data or purpose.
  - The promise is written only through `tool_runner.run_code_action` after the code-read yes.
  - `conversation/confirmation.py` (yes / no / unclear), `verification/passcode.py`, `voice/keypad`, the developer outbox, masking, `log_privacy`, the escalation service, the handover summary, takeover and the audit trail are extended, not duplicated.
  - The architecture notes say to split the state machine per flow once it passes about 14 states, and this phase is likely to reach that.
- **Module boundaries (`.claude/BOUNDARIES.md`):**
  - `collections/` owns Campaign, Borrower list upload, Call attempt, the Calling-hours rule, the Attempt cap, Promise to pay, and the Dispute and stop-calling hold. It depends on banking, conversation and telephony.
  - Because conversation can't import collections, the conversation-to-collections hand-off (recording a promise, a hold, a call outcome) needs a direction-respecting seam. The architecture step decides it.
  - Slice 1: `collections/`, `conversation/`, `telephony/` (softphone ring and answer), `verification/`, `messaging/`, `audit/`, `dashboard/`
  - Slice 2: `collections/` (upload checks), `dashboard/` (campaign screens, live updates)
  - Slice 3: `collections/` (hours, cap, runs), the app clock (`clock.py`, demo offset), `telephony/`, `dashboard/`
  - Slice 4: `conversation/`, `verification/`, `escalation/` (handover summary), `dashboard/`
  - Slices 5 and 6: `conversation/`, `collections/`, `escalation/`, `audit/`
- **Design references (`.claude/DESIGN.md`):**
  - Softphone: mobile-first and single column from 375px. Pulsing ring, or with reduced motion a static ring plus "Incoming call". Answer (success) and Decline (danger) buttons are at least 56px, with icon and text.
  - CSV dropzone with a visible Browse button and inline row-level errors.
  - Campaign progress: a determinate bar with numeric "x / y", and outcome counts as labelled badges with icon and text, never colour alone.
  - The "Dev only" warning badge on the demo clock and the outbox.
  - Empty, loading and error states. All times are in IST, and all amounts are in ₹ with `en-IN` formatting.
- **Data:** made-up Nova Bank customers only. Aarav, Diya, Karan, Vikram, Neha, Arjun and Sana have active loans (the last four have no cards and no transactions, and are seeded so browser tests can use a distinct borrower per ring scenario, because the daily cap is per customer). Ishita's loan is closed and Rohan has none, which makes them useful for error rows. Full account numbers, dates of birth and passcodes are never shown or logged. There are no migrations: delete `backend/callpilot.db` before running Phase 3, and document this in the README.
- **Risk level:** HIGH (collections conduct rules, identity checks before any loan detail, contact limits, personal data).

[x] Reviewed
