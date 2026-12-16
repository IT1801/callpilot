import { render, screen, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { anEscalationDetail } from "./escalation-fixtures";
import { AgentActions, AiSummary, LastTurns, PacketSection, VerificationTimeline } from "./packet-sections";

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
