import { expect, test } from "@playwright/test";
import { apiAs, loginViaApi, stack, student } from "./helpers";

test.describe("account", () => {
  test("revoking another session signs that browser out on its very next request", async ({ browser }) => {
    const s = student(3);
    const first = await browser.newContext({ viewport: { width: 1280, height: 900 } });
    const second = await browser.newContext({ viewport: { width: 1280, height: 900 } });
    await loginViaApi(first, s.email, s.password);
    await loginViaApi(second, s.email, s.password);
    expect((await apiAs(second, "get", "/api/auth/me")).status()).toBe(200);

    const page = await first.newPage();
    await page.goto(`${stack().web}/account`);
    await expect(page.getByRole("heading", { name: "Sessions" })).toBeVisible();
    await expect(page.getByText("this device")).toBeVisible();
    const revokeButtons = page.getByRole("button", { name: /^(Revoke|Sign out of this device)/ });
    await expect(revokeButtons).toHaveCount(2);
    await page.getByRole("button", { name: /^Revoke / }).click();
    await expect(revokeButtons).toHaveCount(1);

    // The second browser's access token has not expired, yet its next request is refused.
    expect((await apiAs(second, "get", "/api/auth/me")).status()).toBe(401);
    expect((await apiAs(second, "post", "/api/auth/refresh")).status()).toBe(401);
    const secondPage = await second.newPage();
    await secondPage.goto(`${stack().web}/account`);
    await secondPage.waitForURL("**/login**");
    // the first browser is unaffected
    expect((await apiAs(first, "get", "/api/auth/me")).status()).toBe(200);
    await first.close();
    await second.close();
  });

  test("change the display name, see usage and the theme choice", async ({ browser }) => {
    const s = student(4);
    const context = await browser.newContext({ viewport: { width: 1280, height: 900 } });
    await loginViaApi(context, s.email, s.password);
    const page = await context.newPage();
    await page.goto(`${stack().web}/account`);
    await page.getByLabel("Display name").fill("Renamed Student");
    await page.getByRole("button", { name: "Save", exact: true }).click();
    await expect(page.getByText("Saved.")).toBeVisible();
    await expect(page.getByRole("heading", { name: "Usage" })).toBeVisible();
    await expect(page.getByText("Used today")).toBeVisible();
    await expect(page.getByRole("list", { name: /last 7 days/ }).getByRole("listitem")).toHaveCount(7);

    await page.locator("label").filter({ hasText: "Light" }).click();     // the radio is visually hidden; people click its label
    await expect(page.locator("html")).toHaveAttribute("data-theme", "light");
    await page.reload();
    await expect(page.locator("html")).toHaveAttribute("data-theme", "light");
    await context.close();
  });

  test("export my data downloads JSON with my conversations and no secrets", async ({ browser }) => {
    const s = student(5);
    const context = await browser.newContext({ viewport: { width: 1280, height: 900 } });
    await loginViaApi(context, s.email, s.password);
    const page = await context.newPage();
    await page.goto(`${stack().web}/chat`);
    const box = page.getByRole("textbox", { name: "Ask a question" });
    await box.fill("What is a heap?");
    await box.press("Enter");
    await expect(page.getByText("GroundX · grounded in").last()).toBeVisible({ timeout: 30_000 });

    await page.goto(`${stack().web}/account`);
    const download = page.waitForEvent("download");
    await page.getByRole("button", { name: "Export my data" }).click();
    const file = await download;
    expect(file.suggestedFilename()).toMatch(/^groundx-export-\d{4}-\d{2}-\d{2}\.json$/);
    const text = await (await import("node:fs")).promises.readFile((await file.path())!, "utf8");
    const data = JSON.parse(text);
    expect(data.profile.email).toBe(s.email);
    expect(data.conversations.length).toBeGreaterThanOrEqual(1);
    expect(JSON.stringify(data.conversations)).toContain("What is a heap?");
    expect(text).not.toMatch(/password_hash|argon2|token_hash/);
    await context.close();
  });

  test("delete account needs the typed email and the password, then signs out", async ({ browser }) => {
    const s = student(6);
    const context = await browser.newContext({ viewport: { width: 1280, height: 900 } });
    await loginViaApi(context, s.email, s.password);
    const page = await context.newPage();
    await page.goto(`${stack().web}/account`);
    await page.getByRole("button", { name: /Delete my account/ }).click();
    const dialog = page.getByRole("dialog");
    const del = dialog.getByRole("button", { name: "Delete account forever" });
    await expect(del).toBeDisabled();
    await dialog.getByLabel("Your email").fill(s.email);
    await dialog.getByLabel("Password").fill("not the password");
    await del.click();
    await expect(dialog.getByRole("alert")).toContainText("not right");
    await dialog.getByLabel("Password").fill(s.password);
    await del.click();
    await page.waitForURL(stack().web + "/");
    const login = await context.request.post(`${stack().api}/api/auth/login`, {
      headers: { "X-CSRF-Token": (await (await context.request.get(`${stack().api}/api/auth/csrf`)).json()).csrf_token },
      data: { email: s.email, password: s.password },
    });
    expect(login.status()).toBe(401);
    await context.close();
  });

  test("an unauthenticated visitor to /account is sent to sign in", async ({ browser }) => {
    const context = await browser.newContext();
    const page = await context.newPage();
    await page.goto(`${stack().web}/account`);
    await page.waitForURL(/\/login\?next=(%2F|\/)account/);
    await context.close();
  });
});
