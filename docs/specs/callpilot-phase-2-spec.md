# Spec: CallPilot Phase 2 — Lost and Stolen Card Blocking

## Overview

Phase 2 lets a caller block a lost or stolen Nova Bank card, or a card they suspect is being used for fraud, during the browser demo call. The agent verifies the caller with date of birth plus the last 4 digits of the account number, then with a one-time passcode sent by text message to a developer outbox and typed on the keypad. When every check passes, it blocks the card and reads back a reference. When any check fails, the card stays active and the call goes to a supervisor as urgent. Fraud analysts get a "Card security" page that lists card blocks and failed verification attempts.

Phase 2 builds on the Phase 1 call flow: recording consent, the date of birth and digits check, the escalation inbox, the handover summary, supervisor takeover, masking and the audit trail. Everything Phase 1 decided still applies unless this spec says otherwise.

## Decisions for This Phase

These were confirmed by the developer while this spec was written. Where they differ from the discovery doc (`docs/specs/callpilot-discovery.md`), this spec wins.

| Topic | Decision |
|---|---|
| Block type | Permanent. CallPilot cannot undo a block. Ordering a replacement card is out of scope. |
| Cards | Each fictional customer has 1 or 2 cards (a debit card, and sometimes a credit card). After the passcode passes, the agent lists active cards by type and last 4 digits. The caller picks one or says "all". With a single active card, the agent confirms that card. |
| Verification tier | Passing date of birth plus last 4 digits gives **T1 Basic** (as in Phase 1). Passing the passcode as well gives **T2 Verified**. Blocking a card needs T2. |
| Passcode | 6 digits, valid for 5 minutes, single use. Sending a new code cancels the previous one. One resend is allowed per call. |
| Wrong passcode | **No retries** (same rule as Phase 1). The call goes straight to an urgent human, the card is not blocked, and the caller is not told why. |
| Expired or missing passcode | Not counted as a mismatch. The agent offers one resend. If the resend also expires without an entry, or a resend has already been used, the call goes to an urgent human. |
| Verification failure | Any mismatch on date of birth, digits or passcode during a card-block call sends the call to a human straight away, marked urgent. No retries. |
| Reference | `REF-` followed by 8 characters: uppercase letters and digits, leaving out the look-alikes 0, O, 1, I and L. The agent reads it in two groups of 4 and repeats it once if the caller asks. It also appears as an action card in the transcript, and a confirmation text goes to the outbox. |
| Suspected fraud | Uses the same verification and block flow, with the reason recorded as "suspected fraud". After the block, the agent offers a human to look at the transactions. If the caller accepts, the escalation is urgent. |
| Developer text message outbox | A panel on the demo call page with a "Dev only" badge. Text messages are always simulated in this demo, so the panel appears with both real Sarvam voice and the stand-in services. It is controlled by `CALLPILOT_DEV_OUTBOX` (on by default), and shows only texts sent to the customer selected in "Calling as". The whole card-block flow must work end to end with real Sarvam voice (speech-to-text, LLM and text-to-speech). |
| Keypad | Shown on the demo call page only while the agent is waiting for the passcode. A code the caller says aloud is masked, and the agent asks them to use the keypad instead. |
| Fraud analyst view | A "Card security" dashboard page with two tabs: card blocks, and failed verification attempts. Any signed-in user can open it until Phase 4 roles arrive. |
| No supervisor free | Same as Phase 1: the agent promises a callback, and the escalation is marked "Callback needed". Card-block escalations keep their urgent marker. |
| Consent | Same as Phase 1. |

## Assumptions (defaults, confirm during review)

These are defaults the spec writer chose. The ACs below follow them, and each one can be changed during review.

1. **Step-up for callers already verified.** A caller who already reached T1 Basic on this call (for example, after asking for their balance) and then asks to block a card is sent the passcode straight away. They are not asked for date of birth and digits again.
2. **Before verification.** A caller who asks to block a card is told the agent must verify them first. Before verification the agent never confirms or denies that the caller has any card.
3. **Inbox order.** Urgent escalations are listed above non-urgent ones. Within each group, the longest wait comes first. Urgent escalations use the URGENT badge, the 2-second urgent tint flash and the "New urgent escalation from {customer}" announcement from the design brief.
4. **Urgent covers every handover on an unfinished card-block call.** Once a caller has asked to block a card, any escalation before the block completes is urgent. That includes asking for a human, not just failed checks.
5. **Card-block handover summary.** It adds the card-block intent (lost, stolen or suspected fraud), the passcode step in the verification timeline, and the card status "Card not blocked".
6. **Nothing to block.** If the customer has no active card, or the card the caller names is already blocked, the agent says so, changes nothing and offers a human.
7. **Block that fails partway.** If the block can't be completed, no card changes, no reference is read out, and the call goes to an urgent human.
8. **Passcode privacy.** The passcode is never written to the transcript, the handover summary, application logs or the audit trail. The audit trail records only the passcode outcome: sent, passed, wrong or expired.
9. **"All" means one reference.** When the caller blocks all their cards at once, one reference covers every card blocked in that request.
10. **A cancelled code counts as wrong.** Once a resend cancels a code, entering the old code is treated as a wrong code.

---

## Slice 1: Walking Skeleton — Block a Lost Card

A caller with one active card reports it lost, passes date of birth plus digits and then the passcode from the outbox, and hears the agent block the card and read back a reference.

**Demo call (customer side)**
- [x] When the caller says their card is lost or stolen, the agent says it will verify them and then block the card
- [x] When date of birth and digits match on a card-block call, the agent says it is sending a 6-digit code by text message, and the call shows tier T1 Basic
- [x] The passcode text appears in the "Dev only" outbox panel on the demo call page, with its body in monospace and its IST time
- [x] The outbox panel appears whenever `CALLPILOT_DEV_OUTBOX` is on (the default), with real Sarvam voice and with the stand-in services alike, and shows only texts sent to the customer selected in "Calling as"
- [x] With `CALLPILOT_PROVIDERS=real`, the same lost-card call completes end to end using Sarvam speech-to-text, LLM and text-to-speech (covered by a `-m llm` test that the developer runs with a real key)
- [x] The keypad appears only while the agent is waiting for the passcode, and shows 6 boxes that each mask their digit after 1 second
- [x] The keypad works with on-screen keys and with physical number keys, Backspace and Enter, announces "3 of 6 digits entered" as digits go in, and shows "DTMF sent" after submission
- [x] When the caller enters the correct code within 5 minutes, the agent says they are verified, and the call shows tier T2 Verified
- [x] With one active card, the agent names it by type and last 4 digits ("your debit card ending 4821") and asks the caller to confirm before blocking
- [x] When the caller confirms, the card is blocked and stays blocked for every later call
- [x] The agent reads the reference in two groups of 4 characters, and repeats it once when the caller asks
- [x] The transcript shows a "Card blocked" action card with the masked card, the `REF-…` reference with a copy button, and a result badge
- [x] When the caller says the passcode aloud, the spoken digits are masked (`••••`) in the transcript, and the agent asks them to use the keypad

**Records**
- [x] Every card block (customer, card type and last 4, reason lost or stolen, reference, IST time) is written to the audit trail
- [x] The passcode never appears in the transcript, application logs or audit trail, and the audit trail records only "sent" and "passed" outcomes for it

---

## Slice 2: Failed Checks and Urgent Handover

Any failed check leaves the card active and puts the caller in front of a supervisor as urgent, with a handover summary that shows how far the card block got.

**Failed and expired checks**
- [x] When date of birth or digits don't match on a card-block call, no passcode is sent, the card is not blocked, and the agent says it will connect the caller to a person without saying which item was wrong
- [x] When the caller enters a wrong passcode, the card is not blocked, there is no retry, and the agent says it will connect the caller to a person without saying why
- [x] When the passcode expires or isn't entered within 5 minutes, the agent offers to send a new code
- [x] When the caller says the code didn't arrive, the agent sends a new code, and the old code no longer passes
- [x] Only one resend is allowed per call, and a passcode that expires after the resend has been used sends the call to a person
- [x] After any failed check, the agent blocks no card and shares no account or card information for the rest of the call
- [x] When the block can't be completed, no card changes, no reference is read out, and the call goes to a person
- [x] Every passcode outcome (sent, passed, wrong, expired) is written to the audit trail with its IST time and without the code

**Urgent escalation (supervisor side)**
- [x] Every escalation on a card-block call where the block hasn't completed is marked urgent, including when the caller asks for a human
- [x] Urgent escalations show the URGENT badge (siren icon and text) on the inbox card and in the handover summary
- [x] The inbox lists urgent escalations above non-urgent ones, and sorts each group by longest wait first
- [x] A new urgent escalation flashes in the urgent tint for 2 seconds, and a polite screen-reader announcement says "New urgent escalation from {customer}"
- [x] The handover summary for a card-block call shows the intent (lost, stolen or suspected fraud), the passcode step in the verification timeline, and "Card not blocked"
- [x] When no supervisor is free, the agent promises a callback, and the escalation is marked "Callback needed" and stays urgent

---

## Slice 3: More Cards and Edge Cases

Callers with two cards, callers already verified, callers reporting suspected fraud, and cards that can't be blocked.

- [x] With more than one active card, the agent lists each one by type and last 4 digits after the passcode passes, and asks which to block
- [x] When the caller picks one card, only that card is blocked
- [x] When the caller says "all", every active card is blocked, and one reference covers them all
- [x] When the caller names a card the agent can't match, the agent says so and lists the active cards again
- [x] When the caller names a card that is already blocked, the agent says it is already blocked and changes nothing
- [x] When the customer has no active card, the agent says there is no active card to block, changes nothing and offers a human
- [x] When the caller doesn't confirm the card, nothing is blocked, and the agent asks what else it can help with
- [x] A caller already at T1 Basic on this call who asks to block a card is sent the passcode without being asked for date of birth and digits again
- [x] Before verification, the agent never confirms or denies that the caller has any card
- [x] When the caller reports suspected fraud, the same flow blocks the card, and the reason is recorded as "suspected fraud"
- [x] After a suspected-fraud block, the agent offers a human to look at the transactions, and accepting creates an urgent escalation
- [x] After every block, a confirmation text with card type, last 4 digits, reference and IST time appears in the outbox, with no full card number
- [x] After a block, a T2 Verified caller can still ask for balance, recent transactions and EMI due date

---

## Slice 4: Card Security Page for Fraud Analysts

A dashboard page that lists every card block and every failed verification attempt, each linked to its call.

- [x] The dashboard navigation has a "Card security" entry, and the page needs sign-in like every other dashboard screen
- [x] Any signed-in user can open the page (Phase 4 restricts it to the Fraud analyst role)
- [x] The "Card blocks" tab lists each block with customer name, card type and last 4 digits, reason (lost, stolen, suspected fraud), reference and IST time, newest first
- [x] The "Failed verification attempts" tab lists every failed attempt (account query and card-block calls alike) with customer name, call type, failed step ("Date of birth and digits", "Passcode wrong" or "Passcode expired") and IST time, newest first
- [x] Every row on both tabs opens the call's detail and transcript
- [x] The page never shows a full card or account number, a passcode, or any value the caller gave
- [x] Each tab shows an empty state ("No card blocks yet", "No failed verification attempts") when it has no rows
- [x] Each tab shows a loading skeleton while loading, and an error message with a retry action when loading fails

---

## Indicative Shapes

For illustration only. The architecture step decides the real contracts.

```
Card:          { id, accountId, type: debit|credit, lastFour,
                 status: active|blocked, blockedAt?, blockReference? }
CardBlock:     { reference: "REF-XXXX-XXXX", callId, customerId, cardIds[],
                 reason: lost|stolen|suspected_fraud, blockedAt }
Passcode:      { callId, customerId, sentAt, expiresAt,
                 status: pending|passed|wrong|expired|cancelled }   # code value is never stored in readable form or returned
OutboxMessage: { id, customerId, toMaskedPhone, body, sentAt }
Escalation:    + { isUrgent, cardBlockIntent?: lost|stolen|suspected_fraud }
Call:          tier: T0|T1|T2

Keypad entry (demo call):  { type: "dtmf", digits: "6 digits" }   # never echoed, logged or transcribed
GET /api/dev/outbox?customerId=…              -> 200 [OutboxMessage]   (404 when CALLPILOT_DEV_OUTBOX is off)
GET /api/card-security/blocks                 -> 200 [CardBlockRow]
GET /api/card-security/failed-verifications   -> 200 [FailedAttemptRow]
```

---

## Out of Scope

- Lifting a block, temporary freezes, and ordering or sending replacement cards
- Blocking cards from the dashboard. Supervisors in a takeover use their normal bank process outside CallPilot.
- Disputing or reversing individual transactions
- Fraud scoring or prediction
- Separate roles (Admin, Supervisor, Fraud analyst) and access control on the Card security page (Phase 4)
- Filters, search, exports and live updates on the Card security page
- Lockouts that carry across calls after a failed verification
- Customers with more than one account, and cards linked to other customers
- Real text messages, real phone numbers, outbound calls and campaigns (Phase 3), Hindi, mobile apps, a real core banking system, regulatory certification
- Audio recording playback in call detail

## Technical Context

- **Fixed stack:** Python 3.13 with uv, FastAPI and SQLite (backend); Next.js App Router with Tailwind v4 and shadcn/ui (dashboard and demo call); pytest, Vitest and Playwright. Fakes via `CALLPILOT_PROVIDERS=fake`.
- **Reuse from Phase 1:** the call state machine (CONSENT → T0_OPEN → COLLECTING_VERIFICATION → T1_VERIFIED / VERIFICATION_FAILED → AWAITING_HUMAN → HANDED_OVER) gains passcode and T2 states. `tools_for(state)` stays the only gate on which tools the agent can call, and `verification/policy.allows` gains a T2 tier and a block-card action that needs it. `tool_runner`, `banking/verified_caller.py`, `conversation/masking.py`, `log_privacy.py`, the escalation service, the handover summary and the takeover flow are extended rather than duplicated. The architecture notes already plan to move the state machine into its own module once the passcode states arrive.
- **Module boundaries (`.claude/BOUNDARIES.md`):**
  - Slice 1: `banking/` (Card, card-block action), `messaging/` (outgoing text, developer outbox), `verification/` (passcode creation, expiry, T2 rule), `conversation/`, `telephony/` (keypad entry), `audit/`, `dashboard/` (demo call outbox panel and keypad)
  - Slice 2: `verification/`, `conversation/`, `escalation/` (urgency, handover summary), `dashboard/`, `audit/`
  - Slice 3: `banking/`, `conversation/`, `messaging/`, `escalation/`
  - Slice 4: `dashboard/` (read-only), `audit/`, `banking/`
- **Design references (`.claude/DESIGN.md`):** keypad (56px keys, 6 masked boxes, `aria-label="Digit 5"`, "DTMF sent" line), SMS outbox panel ("Dev only" warning badge, monospace body, IST time), transcript action card with `REF-…` and copy button, T2 Verified badge (`shield-check`, teal), URGENT badge (`siren`, rose), urgent inbox flash and announcement, empty, loading and error states. All times are in IST and all amounts in ₹ using `en-IN` formatting.
- **Data:** made-up Nova Bank customers, accounts and cards only. Full card and account numbers and passcodes are never shown or logged.
- **Risk level:** HIGH (an irreversible action on a customer's card, step-up verification, one-time passcodes, fraud visibility).

[x] Reviewed
