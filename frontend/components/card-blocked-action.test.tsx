import { act, render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { CardBlockedAction } from "@/lib/api-schemas";
import { CardBlockedActionCard } from "./card-blocked-action";
import { Transcript } from "./transcript";

const action: CardBlockedAction = {
  kind: "card_blocked",
  reference: "REF-YRSMHQ2A",
  cards: [{ type: "debit", lastFour: "6183" }],
};

describe("CardBlockedActionCard", () => {
  it("is titled 'Card blocked' with a Blocked result badge", () => {
    render(<CardBlockedActionCard action={action} />);

    const card = screen.getByTestId("card-blocked-action");
    expect(within(card).getByText("Card blocked")).toBeVisible();
    expect(within(card).getByText("Blocked")).toBeVisible();
  });

  it("names the card by type and last four digits only", () => {
    render(<CardBlockedActionCard action={action} />);

    expect(screen.getByText("Debit card ending 6183")).toBeVisible();
  });

  it("describes a credit card as credit", () => {
    render(<CardBlockedActionCard action={{ ...action, cards: [{ type: "credit", lastFour: "4821" }] }} />);

    expect(screen.getByText("Credit card ending 4821")).toBeVisible();
  });

  it("lists every card when several were blocked under one reference", () => {
    render(
      <CardBlockedActionCard
        action={{
          ...action,
          cards: [
            { type: "debit", lastFour: "6183" },
            { type: "credit", lastFour: "4821" },
          ],
        }}
      />,
    );

    expect(screen.getAllByRole("listitem").map((item) => item.textContent)).toEqual([
      "Debit card ending 6183",
      "Credit card ending 4821",
    ]);
  });

  describe("when two cards were blocked under one reference", () => {
    const twoCardAction: CardBlockedAction = {
      kind: "card_blocked",
      reference: "REF-K3M9Q2XA",
      cards: [
        { type: "debit", lastFour: "3052" },
        { type: "credit", lastFour: "7716" },
      ],
    };

    it("shows the reference once and gives it a single copy button", () => {
      render(<CardBlockedActionCard action={twoCardAction} />);

      const card = screen.getByTestId("card-blocked-action");
      expect(within(card).getAllByText("REF-K3M9Q2XA")).toHaveLength(1);
      expect(within(card).getAllByRole("button")).toHaveLength(1);
      expect(within(card).getByRole("button", { name: "Copy reference REF-K3M9Q2XA" })).toBeVisible();
    });

    it("copies the one reference", async () => {
      const writeText = vi.fn().mockResolvedValue(undefined);
      Object.defineProperty(navigator, "clipboard", { value: { writeText }, configurable: true });
      render(<CardBlockedActionCard action={twoCardAction} />);

      await userEvent.click(screen.getByRole("button", { name: /Copy reference/ }));

      expect(writeText).toHaveBeenCalledExactlyOnceWith("REF-K3M9Q2XA");
    });

    it("renders one action card inside the transcript line, listing both cards", () => {
      render(
        <Transcript
          lines={[
            { speaker: "ai", text: "Done. Your debit card ending 3052 and credit card ending 7716 are now blocked.", action: twoCardAction },
            { speaker: "ai", text: "Is there anything else I can help you with?" },
          ]}
        />,
      );

      const card = screen.getByTestId("card-blocked-action");
      expect(screen.getAllByTestId("card-blocked-action")).toHaveLength(1);
      expect(within(card).getAllByRole("listitem").map((item) => item.textContent)).toEqual([
        "Debit card ending 3052",
        "Credit card ending 7716",
      ]);
      expect(card).toHaveTextContent("REF-K3M9Q2XA");
    });

    it("renders no full card number", () => {
      render(<CardBlockedActionCard action={twoCardAction} />);

      expect(screen.getByTestId("card-blocked-action").textContent).not.toMatch(/\d{7,}/);
    });
  });

  it("shows the reference in monospace", () => {
    render(<CardBlockedActionCard action={action} />);

    expect(screen.getByText("REF-YRSMHQ2A")).toHaveClass("font-mono");
  });

  it("gives the copy button a name that includes the reference", () => {
    render(<CardBlockedActionCard action={action} />);

    expect(screen.getByRole("button", { name: "Copy reference REF-YRSMHQ2A" })).toBeVisible();
  });

  it("renders no full card number anywhere", () => {
    render(<CardBlockedActionCard action={action} />);

    expect(screen.getByTestId("card-blocked-action").textContent).not.toMatch(/\d{7,}/);
  });

  describe("copying the reference", () => {
    let writeText: ReturnType<typeof vi.fn>;

    beforeEach(() => {
      writeText = vi.fn().mockResolvedValue(undefined);
      Object.defineProperty(navigator, "clipboard", { value: { writeText }, configurable: true });
    });
    afterEach(() => vi.useRealTimers());

    it("writes the reference to the clipboard", async () => {
      render(<CardBlockedActionCard action={action} />);

      await userEvent.click(screen.getByRole("button", { name: /Copy reference/ }));

      expect(writeText).toHaveBeenCalledExactlyOnceWith("REF-YRSMHQ2A");
    });

    it("announces 'Reference copied' after copying", async () => {
      render(<CardBlockedActionCard action={action} />);
      expect(screen.getByRole("status")).toBeEmptyDOMElement();

      await userEvent.click(screen.getByRole("button", { name: /Copy reference/ }));

      expect(await screen.findByText("Reference copied")).toBeInTheDocument();
      expect(screen.getByRole("status")).toHaveTextContent("Reference copied");
    });

    it("waits for the clipboard write to finish before announcing", async () => {
      let finishWrite: () => void = () => {};
      writeText.mockReturnValue(new Promise<void>((resolve) => (finishWrite = resolve)));
      render(<CardBlockedActionCard action={action} />);

      await userEvent.click(screen.getByRole("button", { name: /Copy reference/ }));
      expect(screen.getByRole("status")).toBeEmptyDOMElement();

      await act(async () => finishWrite());
      expect(screen.getByRole("status")).toHaveTextContent("Reference copied");
    });

    it("clears the announcement after 2 seconds", async () => {
      vi.useFakeTimers({ shouldAdvanceTime: true });
      render(<CardBlockedActionCard action={action} />);
      await userEvent.setup({ advanceTimers: vi.advanceTimersByTime }).click(
        screen.getByRole("button", { name: /Copy reference/ }),
      );
      expect(screen.getByRole("status")).toHaveTextContent("Reference copied");

      await act(() => vi.advanceTimersByTimeAsync(2001));

      expect(screen.getByRole("status")).toBeEmptyDOMElement();
    });

    describe("when the clipboard refuses", () => {
      const unhandled = vi.fn();
      beforeEach(() => {
        unhandled.mockClear();
        process.on("unhandledRejection", unhandled);
      });
      afterEach(() => void process.off("unhandledRejection", unhandled));

      async function copyAndSettle() {
        await userEvent.click(screen.getByRole("button", { name: /Copy reference/ }));
        await new Promise((resolve) => setTimeout(resolve, 0));
      }

      it("announces the failure, not success, without an unhandled rejection", async () => {
        writeText.mockRejectedValue(new Error("denied"));
        render(<CardBlockedActionCard action={action} />);

        await copyAndSettle();

        expect(screen.getByRole("status")).toHaveTextContent("Couldn't copy the reference");
        expect(screen.queryByText("Reference copied")).not.toBeInTheDocument();
        expect(unhandled).not.toHaveBeenCalled();
      });

      it("announces the failure when there is no clipboard at all", async () => {
        Object.defineProperty(navigator, "clipboard", { value: undefined, configurable: true });
        render(<CardBlockedActionCard action={action} />);

        await copyAndSettle();

        expect(screen.getByRole("status")).toHaveTextContent("Couldn't copy the reference");
        expect(unhandled).not.toHaveBeenCalled();
      });

      it("keeps the reference visible and does not switch to the copied icon", async () => {
        writeText.mockRejectedValue(new Error("denied"));
        render(<CardBlockedActionCard action={action} />);

        await copyAndSettle();

        expect(screen.getByText("REF-YRSMHQ2A")).toBeVisible();
        expect(screen.getByRole("button", { name: /Copy reference/ })).toBeEnabled();
      });
    });

    it("can be pressed with the keyboard", async () => {
      render(<CardBlockedActionCard action={action} />);

      await userEvent.tab();
      expect(screen.getByRole("button", { name: /Copy reference/ })).toHaveFocus();
      await userEvent.keyboard("{Enter}");

      expect(writeText).toHaveBeenCalledWith("REF-YRSMHQ2A");
    });
  });
});
