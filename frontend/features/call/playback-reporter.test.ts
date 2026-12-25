import { describe, expect, it } from "vitest";
import type { ClientMessage } from "./messages";
import { createPlaybackReporter } from "./playback-reporter";

function setup() {
  const sent: ClientMessage[] = [];
  let now = 0;
  const reporter = createPlaybackReporter((message) => sent.push(message), () => now);
  return { sent, reporter, advance: (ms: number) => (now += ms) };
}

describe("playback reporter", () => {
  it("reports playback start for the turn the server announced", () => {
    const { sent, reporter } = setup();

    reporter.onTurnStart(4);
    reporter.onPlaybackStart(35);

    expect(sent).toEqual([{ type: "playback_started", turn_id: 4, delay_ms: 35 }]);
  });

  it("reports a turn only once even if playback starts again", () => {
    const { sent, reporter } = setup();
    reporter.onTurnStart(4);
    reporter.onPlaybackStart(35);

    reporter.onPlaybackStart(90);

    expect(sent).toHaveLength(1);
  });

  it("holds playback that began just before the server's announcement arrived", () => {
    const { sent, reporter, advance } = setup();
    reporter.onPlaybackStart(20);
    advance(300);

    reporter.onTurnStart(2);

    expect(sent).toEqual([{ type: "playback_started", turn_id: 2, delay_ms: 20 }]);
  });

  it("drops early playback that is too old to belong to the announced turn", () => {
    const { sent, reporter, advance } = setup();
    reporter.onPlaybackStart(20);
    advance(1000);

    reporter.onTurnStart(2);

    expect(sent).toEqual([]);
  });

  it("sends nothing when a turn is announced and playback never starts", () => {
    const { sent, reporter } = setup();

    reporter.onTurnStart(1);

    expect(sent).toEqual([]);
  });
});
