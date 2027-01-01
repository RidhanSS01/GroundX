// @vitest-environment jsdom
import { act, render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import type { ChatMessage } from "@/lib/types";
import MessageView from "./MessageView";

const base: ChatMessage = {
  id: "m1", role: "assistant", content: "", rewrittenQuery: null, queryId: null, sources: [], retrieval: null,
  gateway: null, partial: false, refused: false, status: "done", question: "q",
};

function renderMessage(patch: Partial<ChatMessage>, props: { isGuest?: boolean } = {}) {
  const handlers = { onSelectSource: vi.fn(), onOpenSources: vi.fn(), onRetry: vi.fn() };
  render(<MessageView message={{ ...base, ...patch }} isGuest={props.isGuest ?? false} {...handlers} />);
  return handlers;
}

const limited = (scope: string, retryAfterS = 12): Partial<ChatMessage> => ({
  status: "error",
  error: { kind: "rate_limited", message: "You are asking questions faster than your plan allows.", retryAfterS, scope },
});

describe("429 countdown", () => {
  it("counts down from retry_after_s and unlocks Retry at zero", async () => {
    vi.useFakeTimers();
    const { onRetry } = renderMessage(limited("burst", 3));
    expect(screen.getByText("You can retry in 3s")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /Retry/ })).toBeDisabled();

    await act(async () => { await vi.advanceTimersByTimeAsync(1100); });
    expect(screen.getByText("You can retry in 2s")).toBeInTheDocument();
    await act(async () => { await vi.advanceTimersByTimeAsync(2100); });
    expect(screen.getByText("You can retry now")).toBeInTheDocument();

    const retry = screen.getByRole("button", { name: /Retry/ });
    expect(retry).toBeEnabled();
    await act(async () => { retry.click(); });
    expect(onRetry).toHaveBeenCalledWith("m1");
  });

  it("is announced as an alert, and guests get a sign-up link", () => {
    renderMessage(limited("burst"), { isGuest: true });
    expect(screen.getByRole("alert")).toHaveTextContent("faster than your plan allows");
    expect(screen.getByRole("link", { name: /Create a free account/ })).toHaveAttribute("href", "/signup");
  });

  it("signed-in users get no sign-up nudge", () => {
    renderMessage(limited("burst"));
    expect(screen.queryByRole("link", { name: /Create a free account/ })).toBeNull();
  });

  it("a daily limit shows no second-by-second countdown and keeps Retry available", () => {
    renderMessage(limited("daily", 7200));
    expect(screen.queryByText(/You can retry in/)).toBeNull();
    expect(screen.getByRole("button", { name: /Retry/ })).toBeEnabled();
  });
});

describe("answer states", () => {
  it("marks a streaming answer aria-busy and clears it when done", () => {
    const { rerender } = render(
      <MessageView message={{ ...base, status: "streaming", content: "partial text" }} isGuest={false} onSelectSource={vi.fn()} onOpenSources={vi.fn()} onRetry={vi.fn()} />,
    );
    expect(screen.getByRole("article")).toHaveAttribute("aria-busy", "true");
    rerender(
      <MessageView message={{ ...base, status: "done", content: "full text" }} isGuest={false} onSelectSource={vi.fn()} onOpenSources={vi.fn()} onRetry={vi.fn()} />,
    );
    expect(screen.getByRole("article")).toHaveAttribute("aria-busy", "false");
  });

  it("shows a refusal calmly, not as an error alert", () => {
    renderMessage({ refused: true, content: "I don't have enough information to answer this question.", retrieval: { layer: "full_search", refused: true } });
    expect(screen.queryByRole("alert")).toBeNull();
    expect(screen.getByRole("status")).toHaveTextContent("isn't covered by the knowledge base");
  });

  it("shows 'Answer interrupted' with a Retry button for a partial answer", async () => {
    const { onRetry } = renderMessage({ content: "half an ans", partial: true });
    expect(screen.getByText(/Answer interrupted/)).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: /Retry/ }));
    expect(onRetry).toHaveBeenCalledWith("m1");
  });

  it("shows a network error with Retry as an alert", async () => {
    const { onRetry } = renderMessage({ status: "error", error: { kind: "network", message: "Could not reach the server." } });
    expect(screen.getByRole("alert")).toHaveTextContent("Could not reach the server.");
    await userEvent.click(screen.getByRole("button", { name: /Retry/ }));
    expect(onRetry).toHaveBeenCalled();
  });

  it("shows the rewritten chip with the standalone question", () => {
    renderMessage({ content: "ok", rewrittenQuery: "What is the space complexity of Bellman-Ford?" });
    expect(screen.getByText("rewritten")).toBeInTheDocument();
    expect(screen.getByText(/What is the space complexity of Bellman-Ford\?/)).toBeInTheDocument();
  });

  it("shows the layer badges", () => {
    renderMessage({ content: "ok", retrieval: { layer: "anchor" }, gateway: { query_type: "anchor", final_model: null, total_ms: 9 } });
    expect(screen.getByText(/Layer 2 · curated · no LLM call/)).toBeInTheDocument();
  });

  it("the trace toggle shows only fields the API sent", async () => {
    renderMessage({
      content: "ok", retrieval: { layer: "full_search", anchor_best_similarity: 0.87, rerank_top_score: 0.94, chunks_used: 5 },
      gateway: { query_type: "default", final_model: "groq-large", ttft_ms: 412, was_fallback: false },
    });
    await userEvent.click(screen.getByRole("button", { name: /How this was answered/ }));
    const trace = screen.getByRole("list", { name: "Retrieval path" });
    expect(trace).toHaveTextContent("L1 intent · miss");
    expect(trace).toHaveTextContent("L2 anchor · miss · best 0.87");
    expect(trace).toHaveTextContent("L3 hybrid");
    expect(trace).not.toHaveTextContent("candidates"); // the API did not send a candidate count
    expect(trace).toHaveTextContent("rerank · top 0.94");
    expect(trace).toHaveTextContent("MMR · 5 chunks");
    expect(screen.getByText("groq-large")).toBeInTheDocument();
    expect(screen.getByText("412 ms")).toBeInTheDocument();
    expect(screen.getByText("none")).toBeInTheDocument();
  });
});
