// @vitest-environment jsdom
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import ErrorView from "./ErrorView";
import NotFoundView from "./NotFoundView";

vi.mock("@/components/AuthProvider", () => ({ useAuth: () => ({ user: null, loading: false }) }));

describe("NotFoundView", () => {
  it("is one page with a way back", () => {
    render(<NotFoundView />);
    expect(screen.getByRole("heading", { name: "This page does not exist." })).toBeInTheDocument();
    const nav = screen.getByRole("navigation", { name: "Where to go next" });
    expect(nav.querySelectorAll("a")).toHaveLength(3);
    expect(screen.getByRole("main")).toBeInTheDocument();
  });
});

describe("ErrorView", () => {
  it("offers a retry that calls reset, shows the reference, and keeps the escape links", async () => {
    const reset = vi.fn();
    render(<ErrorView reset={reset} digest="abc123" />);
    expect(screen.getByText(/Reference: abc123/)).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Try again" }));
    expect(reset).toHaveBeenCalledTimes(1);
    expect(screen.getByRole("link", { name: "Home" })).toHaveAttribute("href", "/");
    expect(screen.getByRole("link", { name: "Open the chat" })).toHaveAttribute("href", "/chat");
  });

  it("works without a digest", () => {
    render(<ErrorView reset={() => {}} />);
    expect(screen.queryByText(/Reference:/)).toBeNull();
  });
});
