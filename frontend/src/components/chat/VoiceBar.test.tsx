// @vitest-environment jsdom
import { render, screen } from "@testing-library/react";
import { axe } from "vitest-axe";
import { expect, it, vi } from "vitest";
import type { VoicePhase } from "@/lib/voice/session";
import VoiceBar from "./VoiceBar";

const bar = (phase: VoicePhase, muted = false, caption = "") => (
  <VoiceBar
    phase={phase} muted={muted} caption={caption} meterRef={{ current: null }}
    onInterrupt={vi.fn()} onFinishSpeaking={vi.fn()} onToggleMuted={vi.fn()} onEnd={vi.fn()}
  />
);

it("offers only the actions that make sense in each phase", () => {
  const { rerender } = render(bar("listening"));
  expect(screen.queryByRole("button", { name: "Stop answer" })).toBeNull();
  expect(screen.queryByRole("button", { name: "I'm done" })).toBeNull();
  rerender(bar("hearing"));
  expect(screen.getByRole("button", { name: "I'm done" })).toBeInTheDocument();
  for (const phase of ["thinking", "speaking"] as const) {
    rerender(bar(phase));
    expect(screen.getByRole("button", { name: "Stop answer" })).toBeInTheDocument();
  }
});

it("shows the sentence being spoken, and says when the microphone is muted", () => {
  const { rerender } = render(bar("speaking", false, "A heap is a tree."));
  expect(screen.getByText("A heap is a tree.")).toBeInTheDocument();
  rerender(bar("listening", true));
  expect(screen.getByText("Microphone muted")).toBeInTheDocument();
  expect(screen.getByRole("button", { name: "Mute" })).toHaveAttribute("aria-pressed", "true");
});

it("takes the keyboard focus and has no accessibility violations", async () => {
  const { container } = render(bar("speaking", false, "A heap is a tree."));
  expect(screen.getByRole("button", { name: "End voice mode" })).toHaveFocus();
  const results = await axe(container, { rules: { "color-contrast": { enabled: false } } });
  expect(results.violations).toEqual([]);
});
