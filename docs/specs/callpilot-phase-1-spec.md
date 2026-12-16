# Spec: CallPilot Phase 1 — Incoming Account Queries with Human Handover

## Overview

Phase 1 is CallPilot's walking skeleton. It opens with a time-boxed latency spike that tests the 800 ms conversational target. It then delivers a full incoming demo call against the fictional "Nova Bank": recording consent, verification by date of birth plus the last 4 digits of the account number, answers on balance, recent transactions and EMI due date, and a route to a human supervisor. The supervisor takes over live from the dashboard using a handover summary.

## Decisions for This Phase

These were confirmed by the developer while this spec was written. Where they differ from the discovery doc (`docs/specs/callpilot-discovery.md`), this spec wins.

| Topic | Decision |
|---|---|
| Latency target | Median under 800 ms **and** p95 under 1,200 ms. Measured from end-of-speech detection to the first agent audio playing in the caller's browser. |
| Latency spike | 30 turns over a normal home or office connection. Time-boxed to 2 days. If the target is still missed, the best result is recorded and Phase 1 proceeds with the miss documented. |
| Voice approach | A chain of speech-to-text, then language model, then text-to-speech, so each step can be timed and swapped. No single real-time speech-to-speech model. |
| Fixed stack | Python 3.13 backend managed with uv. Next.js dashboard and demo call screens following `.claude/DESIGN.md`. Everything else is decided at architecture time. |
| Consent wording | "Welcome to Nova Bank. I'm CallPilot, an AI assistant. This call is recorded and transcribed for quality and security. Do you agree to continue? Please say yes or no." |
| Consent refusal | A clear "no" goes to a human. An unclear answer gets asked once more, and if it is still unclear, the call goes to a human. The AI part of the call is not recorded after a refusal. The human part is recorded, and the supervisor tells the caller so. |
| Verification failure | **Supersedes discovery assumption 1 (3 tries).** If either item (date of birth or last 4 digits) doesn't match, the call goes to a human straight away with its context. No retries. The caller is not told which item was wrong. |
| No supervisor free | The agent promises a callback and ends the call politely. The escalation stays in the inbox marked "Callback needed". |
| Takeover | The supervisor speaks live through the browser microphone and the AI goes quiet. The call is not handed back to the AI. The supervisor ends the call. |
| Transactions | The agent reads the last 3 and offers to read up to 2 more. |
| Call detail | Transcript only. No audio player in Phase 1. |
| Verification tier | Passing date of birth plus last 4 digits gives tier **T1 Basic**. T2 (which adds a one-time passcode) arrives in Phase 2. |

---

## Slice 1: Latency Spike (go / no-go)

A throwaway experiment that answers one question: can the speech-to-text, language model, text-to-speech chain meet the latency target? It is not part of the product code that follows.

- [ ] A developer can run a bare voice loop in the browser that answers one hard-coded question with one hard-coded answer
- [x] Each turn records the time spent listening (speech-to-text), deciding (language model), speaking (text-to-speech, up to first audio) and on the network
- [x] Each turn records a total measured from end-of-speech detection to the first agent audio playing in the browser
- [x] Each turn records how long the agent takes to stop speaking after the caller starts talking over it (barge-in), with no pass/fail target
- [x] A run of 30 turns produces a report showing the median and p95 for each step and for the total
- [x] The report names the provider used for each step
- [x] The report states GO when the median total is under 800 ms and the p95 total is under 1,200 ms
- [x] The report states NO-GO otherwise, and names the step that contributes most to the miss
- [x] Turns where a provider errors or times out are counted and reported separately, never silently dropped
- [ ] Every fallback tried within the 2-day timebox (faster provider, streaming partial results, speaking before the full reply is ready, filler phrases) is listed in the report with its own median and p95
- [ ] If the result is still NO-GO after 2 days, the report names the best configuration and records the miss, and Phase 1 continues with that configuration

---

## Slice 2: Walking Skeleton — Demo Call, Consent, Call List

A customer starts a browser demo call, hears the recording disclosure and gives or refuses consent. The call then appears in a signed-in supervisor's call list with its transcript.

**Demo call (customer side)**
- [x] The demo call screen shows a "Calling as" selector listing fictional Nova Bank customers by name and masked phone number (`+91 ••••• 43210`)
- [x] "Start call" is disabled with a visible reason until a customer is chosen
- [x] Changing "Calling as" during a call is blocked with a visible reason
- [x] The agent opens every call by speaking the consent wording above, word for word
- [x] The demo call screen shows a live transcript where every bubble has a speaker label (Customer or CallPilot AI)
- [x] When the caller clearly says yes, the agent asks how it can help
- [x] When the caller's answer is unclear, the agent asks the consent question exactly once more
- [x] When the caller clearly says no, or the second answer is also unclear, the agent says it will connect them to a person, and nothing more from the AI part of the call is recorded or transcribed
- [x] Every consent decision (agreed, refused, or refused after an unclear answer) is written to the audit trail with its IST time

**Dashboard (supervisor side)**
- [x] A supervisor must sign in with email and password before seeing any dashboard screen
- [x] A failed sign-in shows one error message that doesn't say whether the email or the password was wrong
- [x] The call list shows every call with customer name, masked account (`XXXX 4821`), IST start time, duration and status (LIVE, Completed, Consent refused, Abandoned)
- [x] Opening a call shows its full transcript, with account numbers masked
- [x] Every agent turn stores its step timings (listening, deciding, speaking, network, total), and these can be retrieved for each call (charts are Phase 4)

---

## Slice 3: Verification and Account Answers

The agent verifies the caller with date of birth plus the last 4 digits of the account number, then answers balance, recent transaction and EMI due date questions from the made-up Nova Bank data.

- [x] Before verification, the agent declines every account-specific question and offers to verify the caller
- [x] Before verification, the agent never confirms or denies that an account exists
- [x] The agent asks for date of birth and the last 4 digits of the account number, and collects both before checking either
- [x] When the agent can't make out an answer (as opposed to a wrong answer), it asks the caller to repeat it, and this doesn't count as a failure
- [x] When both items match, the agent tells the caller they are verified and the call shows tier T1 Basic
- [x] When either item doesn't match, the agent says it couldn't verify them and will connect them to a person, without saying which item was wrong
- [x] After a failed verification, the agent shares no account information for the rest of the call
- [x] Every verification result (passed or failed, which items were checked, the IST time) is written to the audit trail without the values the caller gave
- [x] The date of birth and digits the caller says are masked (`••••`) in the stored transcript
- [x] Once verified, the agent states the available balance in Indian Rupees from the customer's Nova Bank account
- [x] Once verified, the agent reads the last 3 transactions (date, description, amount, debit or credit) and offers to read up to 2 more
- [x] When the customer has fewer than 3 transactions, the agent reads the ones that exist, and when there are none, it says so
- [x] Once verified, the agent states the next EMI due date and amount, or says there is no EMI due when the customer has no active loan
- [x] For any question outside balance, transactions and EMI due date, the agent says it can't help with that and offers a human

---

## Slice 4: Escalation Inbox and Handover Summary

Every route to a human creates an escalation that appears in the supervisor's inbox, with a handover summary that should spare the customer from repeating themselves.

- [ ] The caller can ask for a human at any point (before or after verification), and the agent acknowledges and escalates
- [ ] An escalation is also created when consent is refused, when verification fails, and when the caller accepts the agent's offer of a human for a question it can't answer
- [ ] A new escalation appears in the inbox without a page refresh, and a polite screen-reader announcement names the customer
- [ ] Each inbox card shows customer name, tier badge, wait time ("Waiting 02:14") and the AI-written reason, and the list is sorted by longest wait first
- [ ] The handover summary shows the customer, masked account, tier badge, wait time and reason
- [ ] The handover summary shows an AI summary of 2 to 3 sentences labelled "Written by CallPilot AI"
- [ ] The handover summary shows a verification timeline (each check, its result, its IST time), what the agent tried, the last 6 transcript turns with an "Open full transcript" link, and a one-sentence suggested next step
- [ ] The handover summary never shows a full account number or the date of birth or digits the caller said
- [ ] While the caller waits, the agent tells them it is connecting them to a person
- [ ] When no supervisor is free (signed in, dashboard open, not already in a takeover), the agent promises a callback, ends the call politely, and the escalation is marked "Callback needed"
- [ ] When supervisors are free but none accepts within 2 minutes, the call follows the same callback path
- [ ] When the caller hangs up while waiting, the call is marked Abandoned and the escalation stays in the inbox marked "Callback needed"
- [ ] After 10 seconds of caller silence, the agent asks "Are you still there?", and after 10 more seconds it ends the call and marks it Abandoned
- [ ] Every escalation and its reason is written to the audit trail

---

## Slice 5: Supervisor Takeover

The supervisor accepts the escalation and continues the call live by voice until they end it.

- [ ] A supervisor can take over the selected escalation with the "Accept and take over" button or the `A` key
- [ ] On accept, the supervisor hears the caller and the caller hears the supervisor through the browser microphone
- [ ] On accept, the AI stops speaking and does not speak again for the rest of the call
- [ ] After accepting, a confirmation toast offers Undo for 8 seconds, and Undo disconnects the supervisor, returns the caller to the hold message and returns the escalation to the inbox
- [ ] When microphone permission is denied, the takeover doesn't start, an error explains why, and the escalation stays in the inbox
- [ ] During a takeover, the transcript continues with every supervisor turn labelled "Supervisor"
- [ ] For a consent-refusal escalation, the supervisor sees a visible reminder to tell the caller this part of the call is recorded, and the supervisor part is recorded and transcribed
- [ ] When two supervisors accept the same escalation, the first one gets the call and the second sees "Already taken over by {name}"
- [ ] A supervisor already in a takeover can't accept another escalation, and sees why
- [ ] "Accept and take over" is unavailable on "Callback needed" escalations, with the reason "Caller has left the call"
- [ ] When the supervisor ends the call, the call is marked Completed and the escalation is marked Resolved
- [ ] When the caller hangs up during a takeover, the supervisor sees "Caller disconnected" and the call ends
- [ ] Every takeover (supervisor, escalation, IST time) is written to the audit trail

---

## Indicative Shapes

For illustration only. The architecture step decides the real contracts.

```
Call:        { id, customerId, status: LIVE|Completed|Consent refused|Abandoned,
               tier: T0|T1, startedAt, endedAt, consent: agreed|refused|null }
Turn:        { callId, speaker: customer|ai|supervisor, text (masked), offsetMs,
               timings?: { listeningMs, decidingMs, speakingMs, networkMs, totalMs } }
Escalation:  { id, callId, reason: human requested|consent refused|verification failed|unresolved,
               status: waiting|taken over|callback needed|resolved,
               waitingSince, takenOverBy?, handoverSummary }
HandoverSummary: { customerName, maskedAccount, tier, aiSummary,
                   verificationTimeline[], agentActions[], lastTurns[6], suggestedNextStep }

POST /api/escalations/{id}/accept   -> 200 { escalation }  | 409 { takenOverBy }
POST /api/escalations/{id}/undo     -> 200 { escalation }
```

---

## Out of Scope

- Card blocking, one-time passcodes and the developer text message outbox (Phase 2)
- Outbound collection calls and campaigns (Phase 3)
- Latency charts, the live calls panel, the knowledge base, and separate roles (Admin, Fraud analyst) (Phase 4)
- Audio recording playback in call detail. Phase 1 has the transcript only.
- Handing a call back from the supervisor to the AI
- "Reassign" and "Dismiss" actions in the handover summary
- Placing callbacks from CallPilot. "Callback needed" escalations only stay visible in the inbox.
- Lockouts that carry across calls after a failed verification
- Urgency levels. All Phase 1 escalations have the same priority (urgent appears with card blocking in Phase 2).
- Customers with more than one account. Each fictional customer has a single account.
- General bank questions (branch hours, products, rates)
- Real phone numbers, real text messages, Hindi, mobile apps, connecting to a real core banking system, regulatory certification

## Technical Context

- **Fixed stack:** Python 3.13 with uv (backend), Next.js App Router with Tailwind v4 and shadcn/ui (dashboard and demo call screens), per `.claude/DESIGN.md`. Providers and transport are decided at architecture time, within the speech-to-text, language model, text-to-speech chain.
- **Module boundaries (`.claude/BOUNDARIES.md`):**
  - Slice 1: `voice/` (throwaway spike)
  - Slice 2: `telephony/`, `voice/`, `conversation/`, `consent/`, `banking/`, `access/`, `audit/`, `dashboard/`
  - Slice 3: `verification/`, `banking/`, `conversation/`, `audit/`
  - Slice 4: `escalation/`, `conversation/`, `dashboard/`, `audit/`
  - Slice 5: `escalation/`, `telephony/`, `dashboard/`, `audit/`
- **Design references:** inbox card, handover summary layout, transcript bubbles, status and tier badges, demo call "Calling as" selector, keyboard shortcut `A`, and the empty, loading and error states. All come from `.claude/DESIGN.md`. All times are in IST and all amounts in ₹ using `en-IN` formatting.
- **Data:** made-up Nova Bank customers, accounts, transactions and EMI schedules only. Full account numbers are never shown or logged.
- **Risk level:** HIGH (identity checks, personal data, live voice latency, real-time handover).

[x] Reviewed
