import { describe, expect, it } from "vitest";
import { GITHUB_ERRORS, safeNext } from "./next";

describe("safeNext", () => {
  it("keeps same-site relative paths", () => {
    expect(safeNext("/history")).toBe("/history");
    expect(safeNext("/a?b=c")).toBe("/a?b=c");
  });
  it("refuses anything that could leave the site", () => {
    for (const bad of [null, undefined, "", "https://evil.example", "//evil.example", "/\\evil.example", "evil.example", "/x\r\ny", "/go://evil.example"]) {
      expect(safeNext(bad)).toBe("/");
    }
  });
});

describe("GITHUB_ERRORS", () => {
  it("covers every error code the callback can redirect with", () => {
    for (const code of ["github_denied", "github_failed", "github_no_verified_email", "link_requires_password_login", "account_disabled"]) {
      expect(GITHUB_ERRORS[code]).toBeTruthy();
    }
  });
});
