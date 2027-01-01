import { describe, expect, it } from "vitest";
import { formatDay, timeAgo } from "./time";

const NOW = Date.parse("2026-10-24T12:00:00Z");
const ago = (s: number) => new Date(NOW - s * 1000).toISOString();

describe("timeAgo", () => {
  it("is human for recent times", () => {
    expect(timeAgo(ago(10), NOW)).toBe("just now");
    expect(timeAgo(ago(5 * 60), NOW)).toBe("5 minutes ago");
    expect(timeAgo(ago(3 * 3600), NOW)).toBe("3 hours ago");
    expect(timeAgo(ago(26 * 3600), NOW)).toBe("yesterday");
    expect(timeAgo(ago(3 * 86400), NOW)).toBe("3 days ago");
  });
  it("shows a date after a week and copes with missing or bad input", () => {
    expect(timeAgo(ago(30 * 86400), NOW)).toMatch(/Sep/);
    expect(timeAgo(null, NOW)).toBe("never");
    expect(timeAgo("not a date", NOW)).toBe("unknown");
  });
});

describe("formatDay", () => {
  it("names the weekday in UTC", () => {
    expect(formatDay("2026-10-24")).toBe("Sat");
    expect(formatDay("garbage")).toBe("garbage");
  });
});
