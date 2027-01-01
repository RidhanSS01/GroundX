import { describe, expect, it } from "vitest";
import { formatStats, loadStatsSafely, statsNote, type PublicStats } from "./publicStats";

const EVAL: PublicStats["eval"] = {
  label: "7a1-reingest", date: "2026-10-21", question_count: 136, hit_at_5: 0.9759, mrr: 0.87,
  hard_negative_false_positives: { count: 0, total: 24 }, ood_refusal: { refused: 10, total: 10 },
  fast_path: { count: 43, of: 126 },
};

describe("formatStats", () => {
  it("shows the API's numbers and nothing else", () => {
    const stats = formatStats(EVAL);
    expect(stats.map((s) => s.value)).toEqual(["0.976", "0 / 24", "100%", "34%"]);
    expect(stats[3].label).toContain("43 of 126");
  });

  it("does not round a partial refusal rate up to 100%", () => {
    expect(formatStats({ ...EVAL, ood_refusal: { refused: 9, total: 10 } })[2].value).toBe("90%");
  });

  it("drops the fast-path stat when the run has no layer data", () => {
    expect(formatStats({ ...EVAL, fast_path: null })).toHaveLength(3);
  });

  it("handles an eval with no out-of-scope questions", () => {
    expect(formatStats({ ...EVAL, ood_refusal: { refused: 0, total: 0 } })[2].value).toBe("n/a");
  });
});

describe("statsNote", () => {
  it("uses the real question count, run label and date", () => {
    expect(statsNote(EVAL)).toBe(
      `Retrieval measured on the project's own 136-question evaluation set (run "7a1-reingest", 2026-10-21). Answer-quality grading is in progress.`,
    );
    expect(statsNote({ ...EVAL, question_count: 200 })).toContain("200-question");
  });
});

describe("loadStatsSafely", () => {
  const full = { eval: EVAL, domains: [], document_count: 0 } as PublicStats;
  it("passes real stats through", async () => {
    expect(await loadStatsSafely(async () => full)).toBe(full);
  });
  it("returns null, so the strip is hidden, when the endpoint fails or has no eval", async () => {
    expect(await loadStatsSafely(async () => { throw new Error("503"); })).toBeNull();
    expect(await loadStatsSafely(async () => ({ ...full, eval: null as never }))).toBeNull();
  });
});
