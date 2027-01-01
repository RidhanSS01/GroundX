import { describe, expect, it } from "vitest";
import { circuitTone, compactLimits, formatMs, percent, routeText, usageText } from "./admin";

describe("admin formatting", () => {
  it("percent shows a dash when there is no data, never 0%", () => {
    expect(percent(null)).toBe("—");
    expect(percent(undefined)).toBe("—");
    expect(percent(0.3333)).toBe("33%");
    expect(percent(0.0421, 1)).toBe("4.2%");
    expect(percent(0)).toBe("0%");
  });
  it("formatMs", () => {
    expect(formatMs(null)).toBe("—");
    expect(formatMs(412.4)).toBe("412 ms");
    expect(formatMs(1900)).toBe("1.9 s");
  });
  it("circuit state tones", () => {
    expect(circuitTone("closed")).toBe("ok");
    expect(circuitTone("half_open")).toBe("warn");
    expect(circuitTone("open")).toBe("danger");
  });
  it("usage and limit text", () => {
    expect(usageText(12, 30)).toBe("12 / 30");
    expect(usageText(12, undefined)).toBe("12");
    expect(usageText(undefined, 30)).toBe("—");
    expect(compactLimits({ rpm: 30, rpd: 1000, tpm: 8000 })).toBe("30 rpm · 8K tpm · 1K/day");
    expect(compactLimits({})).toBe("no limits set");
  });
  it("routeText names the layer and score", () => {
    expect(routeText({ layer: "full_search", refused: false, top_rerank_score: 0.652 })).toBe("L3 · top 0.65");
    expect(routeText({ layer: "anchor", refused: false, top_rerank_score: null })).toBe("L2");
    expect(routeText({ layer: "full_search", refused: true, top_rerank_score: 0.01 })).toBe("refused · L3 · top 0.01");
  });
});
