import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { OutboundMarker } from "./outbound-marker";

describe("OutboundMarker", () => {
  it("shows 'Outbound reminder' with the campaign name", () => {
    render(<OutboundMarker campaignName="December reminders" />);

    expect(screen.getByText("Outbound reminder · December reminders")).toBeInTheDocument();
  });

  it("holds the full text in a title, so a long campaign name can be read when it is cut short", () => {
    const longName = "A very long campaign name that will be truncated on a narrow screen";

    render(<OutboundMarker campaignName={longName} />);

    expect(screen.getByText(`Outbound reminder · ${longName}`)).toHaveAttribute(
      "title",
      `Outbound reminder · ${longName}`,
    );
  });

  it("keeps the full text in the page, not only in the title", () => {
    const { container } = render(<OutboundMarker campaignName="December reminders" />);

    expect(container).toHaveTextContent("Outbound reminder · December reminders");
  });

  it("has an icon hidden from assistive technology", () => {
    const { container } = render(<OutboundMarker campaignName="December reminders" />);

    expect(container.querySelector("svg")).toHaveAttribute("aria-hidden", "true");
  });
});
