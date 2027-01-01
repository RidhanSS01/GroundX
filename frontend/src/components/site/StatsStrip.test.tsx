// @vitest-environment jsdom
import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import StatsStrip from "./StatsStrip";
import HeroTrace from "./HeroTrace";

const EVAL = {
  label: "7a1-reingest", date: "2026-10-21", question_count: 136, hit_at_5: 0.9759, mrr: 0.87,
  hard_negative_false_positives: { count: 0, total: 24 }, ood_refusal: { refused: 10, total: 10 },
  fast_path: { count: 43, of: 126 },
};

describe("StatsStrip", () => {
  it("renders the API values, the real question count and the run date", () => {
    render(<StatsStrip stats={EVAL} />);
    const region = screen.getByRole("region", { name: "Measured results" });
    expect(region).toHaveTextContent("0.976");
    expect(region).toHaveTextContent("0 / 24");
    expect(region).toHaveTextContent("100%");
    expect(region).toHaveTextContent("136-question evaluation set");
    expect(region).toHaveTextContent("2026-10-21");
  });

  it("follows the data when the eval changes", () => {
    render(<StatsStrip stats={{ ...EVAL, hit_at_5: 0.9, question_count: 200, hard_negative_false_positives: { count: 2, total: 30 } }} />);
    const region = screen.getByRole("region", { name: "Measured results" });
    expect(region).toHaveTextContent("0.900");
    expect(region).toHaveTextContent("2 / 30");
    expect(region).toHaveTextContent("200-question");
  });
});

describe("HeroTrace", () => {
  it("is labelled as an example", () => {
    render(<HeroTrace />);
    expect(screen.getByLabelText("Example retrieval trace")).toHaveTextContent("Example");
  });
});
