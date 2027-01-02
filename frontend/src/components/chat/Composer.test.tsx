// @vitest-environment jsdom
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { useState } from "react";
import { describe, expect, it, vi } from "vitest";
import { TooltipProvider } from "@/components/ui/tooltip";
import type { DomainInfo } from "@/lib/types";
import Composer, { domainsLabel, shouldSubmitOnKey } from "./Composer";

const DOMAINS: DomainInfo[] = [
  { id: "dsa", display_name: "Data Structures & Algorithms", description: "" },
  { id: "databases", display_name: "Databases", description: "" },
  { id: "caching", display_name: "Caching & Redis", description: "" },
];

function Harness({ streaming = false, onSubmit = vi.fn(), onStop = vi.fn(), onStartVoice = vi.fn(), initial = "" }: { streaming?: boolean; onSubmit?: () => void; onStop?: () => void; onStartVoice?: () => void; initial?: string }) {
  const [value, setValue] = useState(initial);
  const [selected, setSelected] = useState<string[]>([]);
  return (
    <TooltipProvider>
      <Composer
        value={value} onChange={setValue} onSubmit={onSubmit} onStop={onStop} streaming={streaming}
        domains={DOMAINS} selectedDomains={selected} onDomainsChange={setSelected} onStartVoice={onStartVoice}
      />
    </TooltipProvider>
  );
}

describe("keyboard", () => {
  it("Enter sends", async () => {
    const onSubmit = vi.fn();
    render(<Harness onSubmit={onSubmit} />);
    await userEvent.type(screen.getByLabelText("Ask a question"), "what is a heap{Enter}");
    expect(onSubmit).toHaveBeenCalledTimes(1);
  });

  it("Shift+Enter inserts a newline and does not send", async () => {
    const onSubmit = vi.fn();
    render(<Harness onSubmit={onSubmit} />);
    const box = screen.getByLabelText("Ask a question") as HTMLTextAreaElement;
    await userEvent.type(box, "line one{Shift>}{Enter}{/Shift}line two");
    expect(onSubmit).not.toHaveBeenCalled();
    expect(box.value).toBe("line one\nline two");
  });

  it("does not send an empty or whitespace-only question", async () => {
    const onSubmit = vi.fn();
    render(<Harness onSubmit={onSubmit} />);
    await userEvent.type(screen.getByLabelText("Ask a question"), "   {Enter}");
    expect(onSubmit).not.toHaveBeenCalled();
    expect(screen.getByRole("button", { name: "Send" })).toBeDisabled();
  });

  it("does not send while an IME composition is in progress", () => {
    expect(shouldSubmitOnKey({ key: "Enter", shiftKey: false, nativeEvent: { isComposing: true } })).toBe(false);
    expect(shouldSubmitOnKey({ key: "Enter", shiftKey: false, nativeEvent: { isComposing: false } })).toBe(true);
    expect(shouldSubmitOnKey({ key: "Enter", shiftKey: true })).toBe(false);
    expect(shouldSubmitOnKey({ key: "a", shiftKey: false })).toBe(false);
  });

  it("clicking Send submits", async () => {
    const onSubmit = vi.fn();
    render(<Harness onSubmit={onSubmit} initial="hello" />);
    await userEvent.click(screen.getByRole("button", { name: "Send" }));
    expect(onSubmit).toHaveBeenCalledTimes(1);
  });
});

describe("streaming", () => {
  it("shows Stop instead of Send, calls onStop, and does not submit on Enter", async () => {
    const onSubmit = vi.fn();
    const onStop = vi.fn();
    render(<Harness streaming onSubmit={onSubmit} onStop={onStop} initial="next question" />);
    expect(screen.queryByRole("button", { name: "Send" })).toBeNull();
    await userEvent.type(screen.getByLabelText("Ask a question"), "{Enter}");
    expect(onSubmit).not.toHaveBeenCalled();
    await userEvent.click(screen.getByRole("button", { name: "Stop generating" }));
    expect(onStop).toHaveBeenCalledTimes(1);
  });
});

describe("mic and domains", () => {
  it("the mic starts voice mode, but not while an answer is being written", async () => {
    const onStartVoice = vi.fn();
    const { rerender } = render(<Harness onStartVoice={onStartVoice} />);
    await userEvent.click(screen.getByRole("button", { name: "Start voice mode" }));
    expect(onStartVoice).toHaveBeenCalledTimes(1);
    rerender(<Harness streaming onStartVoice={onStartVoice} />);
    expect(screen.getByRole("button", { name: "Start voice mode" })).toBeDisabled();
  });

  it("labels the domain selector", () => {
    expect(domainsLabel([], DOMAINS)).toBe("All domains");
    expect(domainsLabel(["dsa", "databases", "caching"], DOMAINS)).toBe("All domains");
    expect(domainsLabel(["databases"], DOMAINS)).toBe("Databases");
    expect(domainsLabel(["dsa", "caching"], DOMAINS)).toBe("2 domains");
  });

  it("selecting domains updates the label", async () => {
    render(<Harness />);
    await userEvent.click(screen.getByRole("button", { name: /choose domains/ }));
    await userEvent.click(await screen.findByRole("menuitemcheckbox", { name: "Databases" }));
    expect(screen.getByRole("button", { name: /choose domains/ })).toHaveTextContent("Databases");
  });
});
