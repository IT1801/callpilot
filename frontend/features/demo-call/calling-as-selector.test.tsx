import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import type { DemoCustomer } from "@/lib/api-schemas";
import { CallingAsSelector } from "./calling-as-selector";
import { SELECTOR_LOCKED_REASON } from "./call-controls";

const customers: DemoCustomer[] = [
  { id: "cust-aarav", name: "Aarav Mehta", maskedPhone: "+91 ••••• 43210" },
  { id: "cust-diya", name: "Diya Kapoor", maskedPhone: "+91 ••••• 55678" },
];

function renderSelector(props: Partial<React.ComponentProps<typeof CallingAsSelector>> = {}) {
  const onChange = vi.fn();
  render(
    <CallingAsSelector customers={customers} value={null} onChange={onChange} lockedReason={null} {...props} />,
  );
  return { onChange };
}

describe("Calling as selector", () => {
  afterEach(() => vi.restoreAllMocks());

  it("does not warn about switching between uncontrolled and controlled when nothing is chosen", () => {
    const consoleProblems = [
      vi.spyOn(console, "error").mockImplementation(() => {}),
      vi.spyOn(console, "warn").mockImplementation(() => {}),
    ];

    renderSelector({ value: null });

    for (const problem of consoleProblems) expect(problem).not.toHaveBeenCalled();
  });

  it("does not warn when the value goes from none to a chosen customer", () => {
    const consoleProblems = [
      vi.spyOn(console, "error").mockImplementation(() => {}),
      vi.spyOn(console, "warn").mockImplementation(() => {}),
    ];
    const onChange = vi.fn();
    const { rerender } = render(
      <CallingAsSelector customers={customers} value={null} onChange={onChange} lockedReason={null} />,
    );

    rerender(
      <CallingAsSelector customers={customers} value="cust-aarav" onChange={onChange} lockedReason={null} />,
    );

    for (const problem of consoleProblems) expect(problem).not.toHaveBeenCalled();
    expect(screen.getByRole("combobox", { name: "Calling as" })).toHaveTextContent("Aarav Mehta");
  });

  it("shows a placeholder when no customer is chosen yet", () => {
    renderSelector();

    expect(screen.getByRole("combobox", { name: "Calling as" })).toHaveTextContent("Choose a customer");
  });

  it("lists every customer by name and masked phone number", async () => {
    renderSelector();

    await userEvent.click(screen.getByRole("combobox", { name: "Calling as" }));

    const options = await screen.findAllByRole("option");
    expect(options.map((option) => option.textContent)).toEqual([
      "Aarav Mehta+91 ••••• 43210",
      "Diya Kapoor+91 ••••• 55678",
    ]);
  });

  it("reports the customer the user picks", async () => {
    const { onChange } = renderSelector();

    await userEvent.click(screen.getByRole("combobox", { name: "Calling as" }));
    await userEvent.click(await screen.findByRole("option", { name: /Diya Kapoor/ }));

    expect(onChange).toHaveBeenCalledWith("cust-diya");
  });

  it("shows the chosen customer in the trigger", () => {
    renderSelector({ value: "cust-aarav" });

    expect(screen.getByRole("combobox", { name: "Calling as" })).toHaveTextContent("Aarav Mehta");
  });

  it("is usable and shows no lock message when no call is in progress", () => {
    renderSelector();

    expect(screen.getByRole("combobox", { name: "Calling as" })).toBeEnabled();
    expect(screen.queryByText(SELECTOR_LOCKED_REASON)).not.toBeInTheDocument();
  });

  describe("while a call is in progress", () => {
    it("is disabled and shows why", () => {
      renderSelector({ value: "cust-aarav", lockedReason: SELECTOR_LOCKED_REASON });

      expect(screen.getByRole("combobox", { name: "Calling as" })).toBeDisabled();
      expect(screen.getByText(SELECTOR_LOCKED_REASON)).toBeVisible();
    });

    it("ties the reason to the control for screen readers", () => {
      renderSelector({ value: "cust-aarav", lockedReason: SELECTOR_LOCKED_REASON });

      const trigger = screen.getByRole("combobox", { name: "Calling as" });
      const reasonId = trigger.getAttribute("aria-describedby");

      expect(reasonId).toBeTruthy();
      expect(document.getElementById(reasonId!)).toHaveTextContent(SELECTOR_LOCKED_REASON);
    });

    it("does not open the customer list", async () => {
      const { onChange } = renderSelector({ value: "cust-aarav", lockedReason: SELECTOR_LOCKED_REASON });

      await userEvent.click(screen.getByRole("combobox", { name: "Calling as" }));

      expect(screen.queryByRole("option")).not.toBeInTheDocument();
      expect(onChange).not.toHaveBeenCalled();
    });

    it("keeps showing the customer on the call", () => {
      renderSelector({ value: "cust-aarav", lockedReason: SELECTOR_LOCKED_REASON });

      expect(within(screen.getByRole("combobox")).getByText("Aarav Mehta")).toBeInTheDocument();
    });
  });
});
