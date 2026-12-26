import { render, screen, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { anEscalationDetail } from "./escalation-fixtures";
import type { OutboundHandover } from "@/lib/api-schemas";
import {
  AgentActions,
  AiSummary,
  CardBlockSection,
  LastTurns,
  OutboundReminderSection,
  PacketSection,
  VerificationTimeline,
} from "./packet-sections";

const summary = anEscalationDetail().handoverSummary;

describe("AI summary", () => {
  it("is labelled as written by CallPilot AI", () => {
    render(<AiSummary summary="The caller wants a person." />);

    expect(screen.getByText("Written by CallPilot AI")).toBeInTheDocument();
    expect(screen.getByText("The caller wants a person.")).toBeInTheDocument();
  });
});

describe("packet section", () => {
  it("puts its content under a heading", () => {
    render(
      <PacketSection title="Suggested next step">
        <p>Do this first.</p>
      </PacketSection>,
    );

    expect(screen.getByRole("heading", { name: "Suggested next step" })).toBeInTheDocument();
    expect(screen.getByText("Do this first.")).toBeInTheDocument();
  });
});

describe("verification timeline", () => {
  it("lists each check with its result and its IST time", () => {
    render(<VerificationTimeline entries={summary.verificationTimeline} />);

    const [entry] = screen.getAllByRole("listitem");
    expect(entry).toHaveTextContent("Date of birth and last 4 digits of account number");
    expect(entry).toHaveTextContent("Passed");
    expect(entry).toHaveTextContent("15:30:00 IST");
  });

  it("shows a failed check as Failed", () => {
    render(
      <VerificationTimeline
        entries={[{ check: "Date of birth and last 4 digits", result: "failed", atIst: "2026-03-02T15:31:00+05:30" }]}
      />,
    );

    expect(screen.getByText("Failed")).toBeInTheDocument();
    expect(screen.queryByText("Passed")).not.toBeInTheDocument();
  });

  it("shows the time in IST even when the timestamp carries another offset", () => {
    render(
      <VerificationTimeline entries={[{ check: "Check", result: "passed", atIst: "2026-03-02T10:00:00Z" }]} />,
    );

    expect(screen.getByText("15:30:00 IST")).toBeInTheDocument();
  });

  it("keeps several checks in the order given", () => {
    render(
      <VerificationTimeline
        entries={[
          { check: "First check", result: "failed", atIst: "2026-03-02T15:30:00+05:30" },
          { check: "Second check", result: "passed", atIst: "2026-03-02T15:31:00+05:30" },
        ]}
      />,
    );

    const items = screen.getAllByRole("listitem");
    expect(items[0]).toHaveTextContent("First check");
    expect(items[1]).toHaveTextContent("Second check");
  });

  it("says so when no verification checks were made", () => {
    render(<VerificationTimeline entries={[]} />);

    expect(screen.getByText("No verification checks were made on this call.")).toBeInTheDocument();
    expect(screen.queryByRole("list")).not.toBeInTheDocument();
  });
});

describe("what the agent tried", () => {
  it("lists every action", () => {
    render(<AgentActions actions={summary.agentActions} />);

    const items = screen.getAllByRole("listitem").map((item) => item.textContent);
    expect(items).toEqual(["Asked for verification details", "Told the caller their available balance"]);
  });

  it("says so when the agent took no actions", () => {
    render(<AgentActions actions={[]} />);

    expect(screen.getByText("The agent didn't take any actions before handing over.")).toBeInTheDocument();
    expect(screen.queryByRole("list")).not.toBeInTheDocument();
  });
});

describe("last turns", () => {
  it("shows each turn with who said it, in order", () => {
    render(<LastTurns turns={summary.lastTurns} />);

    const log = screen.getByRole("log", { name: "Call transcript" });
    const items = within(log).getAllByRole("listitem");
    expect(items[0]).toHaveTextContent("Customer");
    expect(items[0]).toHaveTextContent("a person please");
    expect(items[1]).toHaveTextContent("CallPilot AI");
    expect(items[1]).toHaveTextContent("Of course. I'll connect you to a person now.");
  });

  it("says so when the caller has not said anything yet", () => {
    render(<LastTurns turns={[]} />);

    expect(screen.getByText("The caller hasn't said anything yet.")).toBeInTheDocument();
    expect(screen.queryByRole("log")).not.toBeInTheDocument();
  });
});

describe("card block section", () => {
  it.each([
    ["lost", "Lost"],
    ["stolen", "Stolen"],
    ["suspected_fraud", "Suspected fraud"],
  ] as const)("names the %s intent as %s", (intent, label) => {
    render(<CardBlockSection cardBlock={{ intent, statusLabel: "Card not blocked" }} />);

    expect(screen.getByRole("heading", { name: "Card block" })).toBeInTheDocument();
    expect(screen.getByText(label)).toBeInTheDocument();
  });

  it("shows Card not blocked as a danger badge", () => {
    render(<CardBlockSection cardBlock={{ intent: "lost", statusLabel: "Card not blocked" }} />);

    const badge = screen.getByText("Card not blocked");
    expect(badge).toHaveClass("text-danger");
    expect(badge).not.toHaveClass("text-success");
  });

  it("shows Card blocked as a success badge", () => {
    render(<CardBlockSection cardBlock={{ intent: "stolen", statusLabel: "Card blocked" }} />);

    const badge = screen.getByText("Card blocked");
    expect(badge).toHaveClass("text-success");
    expect(badge).not.toHaveClass("text-danger");
  });
});

describe("passcode entries in the verification timeline", () => {
  const at = "2026-03-02T15:30:00+05:30";
  const passcode = (result: string) => ({ check: "One-time passcode", result, atIst: at });

  it("shows a sent passcode as a neutral badge, not a danger one", () => {
    render(<VerificationTimeline entries={[passcode("sent")]} />);

    const badge = screen.getByText("Sent");
    expect(badge).toHaveClass("text-muted-foreground");
    expect(badge).not.toHaveClass("text-danger");
  });

  it("shows a passed passcode as a success badge", () => {
    render(<VerificationTimeline entries={[passcode("passed")]} />);

    expect(screen.getByText("Passed")).toHaveClass("text-success");
  });

  it.each([
    ["wrong", "Wrong code"],
    ["expired", "Expired"],
  ])("shows a %s passcode as the danger badge %s", (result, label) => {
    render(<VerificationTimeline entries={[passcode(result)]} />);

    expect(screen.getByText(label)).toHaveClass("text-danger");
  });

  it("lists two sent entries when the code was resent, in order", () => {
    render(<VerificationTimeline entries={[passcode("sent"), passcode("expired"), passcode("sent"), passcode("passed")]} />);

    const items = screen.getAllByRole("listitem").map((item) => item.textContent ?? "");
    expect(items.map((text) => text.match(/Sent|Expired|Passed/)?.[0].toLowerCase())).toEqual(["sent", "expired", "sent", "passed"]);
    items.forEach((text) => expect(text).toContain("One-time passcode"));
  });
});

const WARNING = "Not verified: don't discuss the loan";

function anOutbound(overrides: Partial<OutboundHandover> = {}): OutboundHandover {
  return {
    campaignName: "December reminders",
    overdueAmountLabel: "₹36,900",
    promiseStatusLabel: "No promise yet",
    isVerifiedForLoan: true,
    notVerifiedWarning: null,
    ...overrides,
  };
}

describe("outbound reminder section", () => {
  it("shows the campaign, the overdue amount and the promise status", () => {
    render(<OutboundReminderSection outbound={anOutbound({ promiseStatusLabel: "Promised ₹5,000 by 31 Dec 2026" })} />);

    expect(screen.getByRole("heading", { name: "Outbound reminder" })).toBeInTheDocument();
    expect(screen.getByText("Campaign").nextElementSibling).toHaveTextContent("December reminders");
    expect(screen.getByText("Overdue").nextElementSibling).toHaveTextContent("₹36,900");
    expect(screen.getByText("Promise").nextElementSibling).toHaveTextContent("Promised ₹5,000 by 31 Dec 2026");
  });

  it("shows no warning when the borrower is verified for the loan", () => {
    render(<OutboundReminderSection outbound={anOutbound({ isVerifiedForLoan: true })} />);

    expect(screen.queryByText(WARNING)).not.toBeInTheDocument();
  });

  it("warns not to discuss the loan, with an icon and text, when the borrower is not verified", () => {
    render(<OutboundReminderSection outbound={anOutbound({ isVerifiedForLoan: false })} />);

    const warning = screen.getByText(WARNING);
    expect(warning).toBeVisible();
    expect(warning.querySelector("svg")).toHaveAttribute("aria-hidden", "true");
  });

  it("still shows the campaign and amount beside the warning", () => {
    render(<OutboundReminderSection outbound={anOutbound({ isVerifiedForLoan: false })} />);

    expect(screen.getByText("December reminders")).toBeInTheDocument();
    expect(screen.getByText("₹36,900")).toBeInTheDocument();
  });

  it("shows the backend's own warning text when it sends one", () => {
    render(<OutboundReminderSection outbound={anOutbound({ isVerifiedForLoan: false, notVerifiedWarning: "Not verified: keep the loan private" })} />);

    expect(screen.getByText("Not verified: keep the loan private")).toBeInTheDocument();
    expect(screen.queryByText(WARNING)).not.toBeInTheDocument();
  });
});
