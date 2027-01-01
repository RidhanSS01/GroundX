import { describe, expect, it } from "vitest";
import { groupConversations, groupLabel, parseServerDate } from "./groupConversations";
import type { ConversationSummary } from "./types";

// "Now" is Thursday 23 Oct 2026, 15:00 local time.
const NOW = new Date(2026, 9, 23, 15, 0, 0);
const local = (y: number, m: number, d: number, h = 12) => new Date(y, m - 1, d, h).toISOString();

const conv = (id: string, updated: string): ConversationSummary => ({
  id, title: id, domains: null, created_at: updated, updated_at: updated, archived: false, message_count: 2,
});

describe("groupLabel", () => {
  it("uses calendar days in local time, not 24-hour windows", () => {
    expect(groupLabel(new Date(2026, 9, 23, 0, 5), NOW)).toBe("Today");
    expect(groupLabel(new Date(2026, 9, 22, 23, 59), NOW)).toBe("Yesterday"); // 15 hours ago, previous day
    expect(groupLabel(new Date(2026, 9, 22, 0, 1), NOW)).toBe("Yesterday");
    expect(groupLabel(new Date(2026, 9, 21, 23, 0), NOW)).toBe("Previous 7 days");
    expect(groupLabel(new Date(2026, 9, 16, 9, 0), NOW)).toBe("Previous 7 days"); // 7 calendar days back
    expect(groupLabel(new Date(2026, 9, 15, 23, 59), NOW)).toBe("Older");
    expect(groupLabel(new Date(2025, 0, 1), NOW)).toBe("Older");
  });

  it("treats a future timestamp (clock skew) as today", () => {
    expect(groupLabel(new Date(2026, 9, 24, 1, 0), NOW)).toBe("Today");
  });
});

describe("parseServerDate", () => {
  it("reads offset-less ISO strings as UTC (that is what the API sends)", () => {
    expect(parseServerDate("2026-10-23T10:00:00.123000").toISOString()).toBe("2026-10-23T10:00:00.123Z");
    expect(parseServerDate("2026-10-23T10:00:00").toISOString()).toBe("2026-10-23T10:00:00.000Z");
  });
  it("leaves strings that already carry an offset alone", () => {
    expect(parseServerDate("2026-10-23T10:00:00+00:00").toISOString()).toBe("2026-10-23T10:00:00.000Z");
    expect(parseServerDate("2026-10-23T10:00:00Z").toISOString()).toBe("2026-10-23T10:00:00.000Z");
    expect(parseServerDate("2026-10-23T15:30:00+05:30").toISOString()).toBe("2026-10-23T10:00:00.000Z");
  });
});

describe("groupConversations", () => {
  it("groups in the fixed order, keeps newest-first order inside each group and omits empty groups", () => {
    const list = [
      conv("a", local(2026, 10, 23, 14)), conv("b", local(2026, 10, 23, 9)),
      conv("c", local(2026, 10, 22, 20)),
      conv("d", local(2026, 10, 19, 11)),
      conv("e", local(2026, 9, 1, 11)),
    ];
    const groups = groupConversations(list, NOW);
    expect(groups.map((g) => g.label)).toEqual(["Today", "Yesterday", "Previous 7 days", "Older"]);
    expect(groups.map((g) => g.items.map((c) => c.id))).toEqual([["a", "b"], ["c"], ["d"], ["e"]]);

    const onlyOlder = groupConversations([conv("x", local(2026, 1, 1))], NOW);
    expect(onlyOlder.map((g) => g.label)).toEqual(["Older"]);
    expect(groupConversations([], NOW)).toEqual([]);
  });

  it("a conversation the server just created lands in Today for any viewer timezone", () => {
    const justNow = new Date().toISOString().replace("Z", "").replace(/\.\d+$/, ""); // naive UTC, like the API used to send
    expect(groupConversations([conv("n", justNow)], new Date())[0].label).toBe("Today");
  });
});
