import { describe, expect, it } from "vitest";
import { describeRateLimit, formatWait } from "./rateLimit";

describe("formatWait", () => {
  it("picks sensible units", () => {
    expect(formatWait(1)).toBe("1 second");
    expect(formatWait(30.2)).toBe("31 seconds");
    expect(formatWait(600)).toBe("10 minutes");
    expect(formatWait(3 * 3600)).toBe("3 hours");
  });
});

describe("describeRateLimit", () => {
  it("shows the retry time for a burst limit and nudges guests to sign up", () => {
    const guest = describeRateLimit({ scope: "burst", retry_after_s: 12 }, true);
    expect(guest).toContain("12 seconds");
    expect(guest).toContain("Sign up for higher limits");
    expect(describeRateLimit({ scope: "burst", retry_after_s: 12 }, false)).not.toContain("Sign up");
  });
  it("explains the daily and concurrency limits", () => {
    expect(describeRateLimit({ scope: "daily", retry_after_s: 7200 }, false)).toContain("2 hours");
    expect(describeRateLimit({ scope: "concurrency" }, true)).toContain("still being written");
    expect(describeRateLimit({ scope: "edge", retry_after_s: 900 }, false)).toContain("15 minutes");
  });
  it("copes with a missing body", () => {
    expect(describeRateLimit(null, false)).toContain("30 seconds");
  });
});
