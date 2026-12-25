import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import { IncomingCall } from "./incoming-call";

function renderRinging(overrides: Partial<Parameters<typeof IncomingCall>[0]> = {}) {
  const handlers = { onAnswer: vi.fn(), onDecline: vi.fn() };
  render(<IncomingCall caller="Nova Bank" errorMessage={null} {...handlers} {...overrides} />);
  return handlers;
}

const answerButton = () => screen.getByRole("button", { name: "Answer" });
const declineButton = () => screen.getByRole("button", { name: "Decline" });

describe("IncomingCall", () => {
  it("names the caller", () => {
    renderRinging();

    expect(screen.getByRole("heading", { name: "Nova Bank" })).toBeInTheDocument();
  });

  it("says 'Incoming call' in text, so the ring is not only a pulsing picture", () => {
    renderRinging();

    expect(screen.getByText("Incoming call")).toBeVisible();
  });

  it("announces the call to a screen reader with the caller", () => {
    renderRinging();

    expect(screen.getByRole("alert")).toHaveTextContent("Incoming call");
    expect(screen.getByRole("alert")).toHaveTextContent("Nova Bank");
  });

  it("hides the pulsing ring from assistive technology", () => {
    const { container } = render(<IncomingCall caller="Nova Bank" errorMessage={null} onAnswer={() => {}} onDecline={() => {}} />);

    expect(container.querySelector(".live-ring")?.closest('[aria-hidden="true"]')).not.toBeNull();
  });

  it.each([
    ["Answer", answerButton],
    ["Decline", declineButton],
  ])("makes %s at least 56px, with room for a thumb", (_name, button) => {
    renderRinging();

    expect(button()).toHaveClass("h-14", "min-w-14");
  });

  it.each([
    ["Answer", answerButton],
    ["Decline", declineButton],
  ])("shows %s with an icon as well as text", (name, button) => {
    renderRinging();

    expect(button().querySelector("svg")).toHaveAttribute("aria-hidden", "true");
    expect(button()).toHaveTextContent(name);
  });

  it("answers when Answer is pressed, and only answers", async () => {
    const { onAnswer, onDecline } = renderRinging();

    await userEvent.click(answerButton());

    expect(onAnswer).toHaveBeenCalledTimes(1);
    expect(onDecline).not.toHaveBeenCalled();
  });

  it("declines when Decline is pressed, and only declines", async () => {
    const { onAnswer, onDecline } = renderRinging();

    await userEvent.click(declineButton());

    expect(onDecline).toHaveBeenCalledTimes(1);
    expect(onAnswer).not.toHaveBeenCalled();
  });

  it("can be answered with the keyboard", async () => {
    const { onAnswer } = renderRinging();

    answerButton().focus();
    await userEvent.keyboard("{Enter}");

    expect(onAnswer).toHaveBeenCalledTimes(1);
  });

  it("shows a decline failure message", () => {
    renderRinging({ errorMessage: "Couldn't decline the call. Try again." });

    expect(screen.getByText("Couldn't decline the call. Try again.")).toBeInTheDocument();
  });

  it("announces a decline failure as an alert", () => {
    renderRinging({ errorMessage: "Couldn't decline the call. Try again." });

    expect(screen.getByText("Couldn't decline the call. Try again.")).toHaveAttribute("role", "alert");
  });

  it("shows no failure message when nothing went wrong", () => {
    renderRinging();

    expect(screen.queryByText(/Couldn't decline/)).not.toBeInTheDocument();
  });
});
