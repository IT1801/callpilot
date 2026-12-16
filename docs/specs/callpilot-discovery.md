# Discovery: CallPilot

CallPilot is an AI voice calling agent for retail banks. It handles three kinds of routine call: outbound loan recovery reminders, inbound account queries (balance, recent transactions, EMI due date), and blocking lost or stolen cards. It also gives bank staff an operations dashboard where they can watch calls, take over escalated calls and review what the agent did.

This first version is a working demo. It runs against a fictional Indian bank, "Nova Bank", which uses made-up banking data. Rules for verification, fair-practice and consent are built into the product. They have not been certified by any regulator or auditor.

## Why

A bank receives and makes a large number of routine voice calls in three areas. Today people handle them all: contact-centre agents take incoming calls, and collections staff dial borrowers by hand. That process "does not scale, is inconsistent, and is not available at all hours." It leads to three problems:

- **Overdue loans are recovered late.** Manual dialling can't reach every overdue borrower at the right moment. Borrowers who are hard to reach, or who only call back at odd hours, often get missed. Tone, script and call-timing rules vary from agent to agent, which creates regulatory and conduct risk.
- **Customers wait too long for simple answers.** Many incoming calls ask the same few things: balance, recent transactions, EMI due date. These calls keep human agents busy and make the queue longer for customers with complex problems. Outside contact-centre hours, nobody answers at all.
- **Lost or stolen cards stay active too long.** Every minute a customer spends in a queue is a chance for unauthorised transactions. The bank absorbs the fraud losses, and the customer absorbs the stress.

Risk and compliance teams also have only a limited audit trail, and they find call-timing and consent rules hard to enforce by hand.

## Who

| Who | What they need from CallPilot |
|---|---|
| **Bank customers** (account holders, borrowers, cardholders) | Fast answers at any hour, immediate card blocking, and respectful reminders they can dispute |
| **Contact-centre supervisors** | A live view of calls, an escalation inbox, and a clear handover summary so they can take over a call without asking the customer to repeat themselves |
| **Collections teams** | Reminder campaigns that reach every overdue borrower inside permitted hours, with promises to pay recorded |
| **Fraud analysts** | Visibility of card-blocking calls and failed verification attempts |
| **Risk and compliance** | Consistent behaviour on every call, enforced call-timing and consent rules, and a full audit trail |
| **Admins** | Control over users, roles and the knowledge base the agent answers from |
| **The bank** | Higher recovery rates, lower operating cost, and smaller fraud losses from delayed card blocks |

## Success Criteria

These are the developer's chosen measures:

- **Routine calls handled with no human.** A rising share of balance, transaction, EMI-due-date and card-blocking calls finish without a person getting involved.
- **The agent feels conversational.** The time from the moment a caller stops speaking to the moment the agent starts replying stays under 800 milliseconds.

These guardrails were added during discovery. They are assumptions, not the developer's stated measures:

- No account-specific information is ever shared, and no card is ever blocked, before verification has passed.
- No collection call is placed outside 08:00–19:00 in the borrower's local time, and no borrower is called more often than the attempt cap allows.
- Every request for a human, every refusal to be recorded, every dispute and every "stop calling" request reaches a person or the audit log.

## Problem Statement

Customers can't reach the bank for simple answers outside contact-centre hours. Lost cards stay active while their owners wait in queues. Overdue borrowers are called late, inconsistently, or not at all. CallPilot takes on these routine calls at any hour, applying the same verification, fair-practice and consent rules on every call. Anything it can't resolve goes to a human supervisor along with the full call context.

## Key Decisions (from discovery)

| Topic | Decision |
|---|---|
| Target | A working demo against a fictional bank, using made-up banking data. Compliance rules are built in but not certified. |
| Region | India: the Indian banking regulator's rules, Indian Rupees (₹), Indian Standard Time. "Nova Bank" is only the example bank. |
| Phone calls | Simulated at first: a call in the browser, a customer "softphone" screen, and a developer-only text message outbox for one-time passcodes. Real phone numbers come in a later phase. |
| Verification: incoming account queries | Date of birth plus the last 4 digits of the account number |
| Verification: incoming card blocking | Date of birth, last 4 digits of the account number, and a one-time passcode sent by text message |
| Verification: outgoing collection calls | One-time passcode, date of birth, and last 4 digits of the account number |
| Lost card when verification fails | Urgent handover to a human. The card is not blocked. |
| Collection rules | Calls only between 08:00 and 19:00 in the borrower's local time; a cap on attempts per borrower; no threatening or shaming language; "I dispute this" and "stop calling" are logged and escalated |
| Collection outcome | The agent records a promise to pay (a date and an amount). Sending a payment link is a later phase. |
| Caller refuses recording | The call is transferred to a human. It does not continue unrecorded. |
| Human handover | A supervisor takes over in the dashboard by choosing "Accept and take over" in the escalation inbox, and sees the transcript and a handover summary |
| Languages | English first. Hindi in a later phase. |

## Hypotheses

- **H1:** The full spoken loop (the agent hears the caller, decides what to say, and speaks back) can reliably stay under 800 milliseconds. *If this proves false, the product's conversational feel is at risk, and the approach to voice has to change before later phases are built.*
- **H2:** Date of birth plus the last 4 digits of the account number is enough to share balance, recent transactions and EMI due date, while card blocking needs a one-time passcode on top. *Confirms a two-level check for incoming calls: lighter for information, stronger for actions.*
- **H3:** Most routine incoming calls can be resolved end-to-end by the agent. *If true, routine calls handled with no human becomes a meaningful number early on. If false, the knowledge base and the range of questions the agent can answer need to grow before collections work begins.*
- **H4:** A supervisor can take over a call from the handover summary and transcript without asking the customer to repeat anything. *Confirms that the handover summary contains the right information.*
- **H5:** Rules on call timing, attempt caps and language can be enforced by the product itself rather than left to agent discipline. *Confirms that call-timing rules belong inside campaign scheduling, not in the script.*
- **H6:** Borrowers will give a concrete promise to pay (a date and an amount) on an automated call. *If false, collections calls may need to hand over to humans more often, or the payment link may need to come sooner.*

## Out of Scope

- Connecting to a real core banking system. All account, loan and card data is made up.
- Taking payments during the call.
- Sending payment links. This comes in a later phase, after Phase 3.
- Contacting customers by WhatsApp or email.
- Fraud scoring or fraud prediction.
- Mobile apps. The dashboard is for desktop browsers, and the demo call and softphone screens work in a phone's web browser.
- Real phone numbers and real text messages. This comes in a later phase.
- Hindi and other languages. Hindi comes in a later phase.
- Regulatory certification or a formal compliance audit.

## Milestone Map

### Top risk: voice latency

The developer's biggest unknown is whether the spoken loop can stay under 800 milliseconds: turning the caller's speech into text, deciding the reply, then turning the reply into speech. Every phase depends on this, so it is tested first.

**How we reduce the risk early:** Phase 1 opens with a short, time-boxed latency spike. A spike is a small throwaway experiment built to answer one question. Here, the experiment is a bare voice loop with one hard-coded question and answer. It records how long each step takes (listening, deciding, speaking, network) as a typical figure and a worst-case figure (the slowest 5% of turns, called "p95"). It then compares those figures against the 800-millisecond target over a few dozen test turns. If it fails, the team tries alternatives before building anything else on top: faster providers, streaming partial results, starting to speak before the full reply is ready, or short filler phrases. Step timings are recorded on every call from this point on. Phase 4 adds the charts to display them.

### Phase 1: Incoming account queries with human handover (walking skeleton)

This is the thinnest complete path: a customer calls, gets verified, gets an answer, and can reach a human.

- **Latency spike** (see above). The result is a go or no-go against the 800-millisecond target.
- A customer starts a demo call in the browser and picks who they are "calling as" from a list of fictional customers.
- At the start of the call, the agent says the call is recorded and transcribed and asks for consent. If the caller refuses, the call goes to a human.
- The agent verifies the caller using date of birth and the last 4 digits of their account number.
- Once verified, the agent answers balance, recent transaction and EMI due date questions from the made-up bank data.
- Before verification, the agent refuses all account-specific questions.
- The caller can ask for a human at any point. The same happens when the agent can't resolve something.
- The escalation appears in the supervisor's inbox with a handover summary: who the caller is (account number masked), how far verification got, an AI-written summary, what the agent tried, the latest part of the transcript, and a suggested next step.
- The supervisor chooses "Accept and take over" and continues the call.
- Each call is listed with its full transcript. Sensitive digits (such as card numbers) are masked.
- Supervisors use one simple sign-in. Full roles come in Phase 4 (assumption).

### Phase 2: Lost and stolen card blocking

- A caller reports a lost or stolen card, or suspected fraud.
- The agent checks date of birth and the last 4 digits of the account number, then sends a one-time passcode by text message. In the demo, the message appears in the developer text message outbox. The caller types the code on the keypad.
- When all three checks pass, the agent blocks the card, reads back a reference number, and logs the action.
- If any check fails, the card is not blocked and the call goes straight to the supervisor inbox as urgent.
- One-time passcodes are never written into transcripts or logs.
- Fraud analysts can see card-blocking calls and failed verification attempts.

### Phase 3: Outbound loan recovery reminders

- A collections user uploads a list of overdue borrowers as a spreadsheet file (CSV). The upload checks each row and shows any errors.
- The campaign only calls between 08:00 and 19:00 in each borrower's local time, and never calls anyone more often than the attempt cap allows.
- When a borrower answers in the demo softphone, the agent confirms it is speaking to the right person before mentioning any loan. It then verifies them with a one-time passcode, date of birth and the last 4 digits of the account number.
- After verification, the agent explains what is overdue in neutral, respectful language and asks for a promise to pay (a date and an amount), which it records.
- If the borrower says "I dispute this" or "stop calling", the agent logs it, escalates it to a human, and stops further reminder calls to that borrower.
- The borrower can ask for a human at any time. The recording consent rule is the same as for incoming calls.
- Campaign progress shows calls made so far and outcome counts (connected, no answer, failed, opted out, promise to pay).

### Phase 4: Operations depth

- Live latency charts for each step and in total, showing typical and worst-case (p95) figures against the 800-millisecond target.
- A knowledge base that admins can manage. The agent answers general bank questions from it.
- Users and roles: Admin, Supervisor, Fraud analyst, each with its own access.

### Later phases (rough)

- Real phone numbers and real text messages.
- Hindi.
- Payment links sent after a promise to pay.

## Module Structure

*(The project is starting from scratch. Each module owns one area of the business; dependencies point inward toward the most stable concepts.)*

- `banking/` -- owns: Customer, Account, Card, Loan, Transaction, EMI schedule (the made-up core banking data and the card-block action). Depends on: (none)
- `verification/` -- owns: Verification attempt, Verification method (date of birth, last 4 digits, one-time passcode), the rule for which checks each action needs, one-time passcode creation and expiry. Depends on: `banking`, `messaging`
- `messaging/` -- owns: Outgoing text message, the developer text message outbox. Depends on: (none)
- `consent/` -- owns: Recording disclosure, Consent decision, the consent rule (refusal leads to handover). Depends on: (none)
- `conversation/` -- owns: Call, Turn, Intent (balance, transactions, EMI due date, card block, promise to pay, dispute, stop calling, human request), agent actions, transcript with masking. Depends on: `banking`, `verification`, `consent`, `knowledge`, `escalation`
- `voice/` -- owns: the speech-in and speech-out loop, step timings (listening, deciding, speaking, network). Depends on: `conversation`
- `telephony/` -- owns: the call channel (browser demo call and customer softphone now, real phone lines later). Depends on: `voice`
- `escalation/` -- owns: Escalation, Urgency, Handover summary, takeover by a supervisor. Depends on: `banking`
- `collections/` -- owns: Campaign, Borrower list upload, Call attempt, Calling-hours rule, Attempt cap, Promise to pay, Dispute and stop-calling records. Depends on: `banking`, `conversation`, `telephony`
- `knowledge/` -- owns: Knowledge base article and the lookup the agent uses for general questions. Depends on: (none)
- `audit/` -- owns: the audit trail of verification results, consent decisions, card blocks, disputes and takeovers. Depends on: (none). Other modules write to it.
- `access/` -- owns: User, Role (Admin, Supervisor, Fraud analyst), sign-in. Depends on: (none)
- `dashboard/` -- owns: the operations screens (live calls, escalation inbox, call list and detail, campaigns, knowledge base, users, latency charts) as described in the existing design brief. Depends on: all of the above, read-only except for takeover and admin actions

## Assumptions (not confirmed by the developer)

1. **Failed verification attempts:** a caller gets 3 tries at a check. After that, the call is handed to a human, and the attempt is logged for fraud analysts.
2. **One-time passcodes:** 6 digits, valid for 5 minutes, single use.
3. **Attempt cap:** the developer confirmed there is a cap but not the number. We assume it can be configured per campaign, with a suggested default of no more than one connected call per borrower per day and no more than 3 attempts per week. The final figure should be checked against current guidance from the Indian banking regulator.
4. **Borrower-local time:** India uses a single time zone, so we assume borrower-local time is Indian Standard Time unless the borrower's record says otherwise.
5. **Talking to the right person on outgoing calls:** the agent asks for the borrower by name and does not mention the loan or amount to anyone until verification passes.
6. **When no supervisor is available:** the caller is told a human will call back. The escalation stays in the inbox, and it is marked urgent for card-blocking cases.
7. **Incoming hours:** the agent answers incoming calls at any hour. Handover to a human depends on supervisor availability (see 6).
8. **Data handling:** only made-up data is used. Sensitive values (one-time passcodes, full card and account numbers) are masked in the screens and kept out of logs. Recordings and transcripts are kept for a period that can be configured. A real bank's data-protection policy would set this period.
9. **Sign-in before Phase 4:** one simple supervisor sign-in. Separate roles arrive in Phase 4.
10. **Guardrail measures:** the "never before verification", "never outside permitted hours" and "every escalation reaches a person or the log" outcomes in Success Criteria were added during discovery.
11. **Design brief:** the existing design brief (Nova Bank operations dashboard, demo call, softphone, developer text message outbox) is taken as the agreed look and feel. Its screens are spread across the phases above rather than all built in Phase 1.

## Open Questions

- What exact attempt cap and contact-frequency limits should apply? These should be checked against the regulator's current fair-practice guidance.
- What should the recording disclosure and consent script say, word for word?
- After a dispute or a "stop calling" request, who decides whether calling resumes, and how is that recorded?
- What is the target for "routine calls handled with no human" (for example, 60% by the end of Phase 2)?
- Is the 800-millisecond target measured as a typical figure, a worst-case (p95) figure, or both? Is there a fallback target if the spike shows it can't be reached?
- Which fields must the borrower list (CSV) contain?
- Should a card block be temporary (and reversible), permanent, or chosen by the caller?
- How long should recordings and transcripts be kept in the demo?

## Revised Assessment
Size: EPIC
Risk: HIGH (identity checks, card blocking, collections conduct rules, personal data, voice latency)
Greenfield: yes

[x] Reviewed
