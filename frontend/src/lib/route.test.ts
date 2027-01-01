import { describe, expect, it } from "vitest";
import { formatMs, routePath } from "./route";

describe("routePath", () => {
  it("shows both misses with the best anchor similarity for an L3 answer", () => {
    expect(routePath({ layer: "full_search", anchor_best_similarity: 0.8742 })).toBe(
      "L1 miss → L2 miss (best 0.87) → L3",
    );
  });
  it("marks refusals", () => {
    expect(routePath({ layer: "full_search", refused: true, anchor_best_similarity: 0.4 })).toBe(
      "L1 miss → L2 miss (best 0.40) → L3 → refused",
    );
  });
  it("handles intent, anchor and cache", () => {
    expect(routePath({ layer: "intent" })).toBe("L1 hit");
    expect(routePath({ layer: "anchor", similarity: 0.951 })).toBe("L1 miss → L2 hit (0.95)");
    expect(routePath({ layer: "cache", cache_hit: true })).toContain("cache hit");
  });
  it("omits the similarity when unknown", () => {
    expect(routePath({ layer: "full_search" })).toBe("L1 miss → L2 miss → L3");
  });
});

describe("formatMs", () => {
  it("formats milliseconds and seconds", () => {
    expect(formatMs(null)).toBe("—");
    expect(formatMs(480.4)).toBe("480 ms");
    expect(formatMs(1684)).toBe("1.7 s");
  });
});
