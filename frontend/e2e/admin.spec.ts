import { expect, test } from "@playwright/test";
import { admin, apiAs, ask, answered, loginViaApi, stack, student } from "./helpers";

test.describe("admin", () => {
  test("non-admins get the 404 page at /admin (guests and signed-in users)", async ({ browser }) => {
    const guest = await browser.newContext();
    const guestPage = await guest.newPage();
    await guestPage.goto(`${stack().web}/admin`);
    await expect(guestPage.getByRole("heading", { name: "This page does not exist." })).toBeVisible();
    await guest.close();

    const s = student(7);
    const user = await browser.newContext();
    await loginViaApi(user, s.email, s.password);
    const userPage = await user.newPage();
    await userPage.goto(`${stack().web}/admin`);
    await expect(userPage.getByRole("heading", { name: "This page does not exist." })).toBeVisible();
    await expect(userPage.getByRole("heading", { name: "Provider health" })).toHaveCount(0);
    expect((await apiAs(user, "get", "/api/admin/overview")).status()).toBe(403);
    await user.close();
  });

  test("the overview, providers and rate-limit panels load with real data", async ({ browser }) => {
    const context = await browser.newContext({ viewport: { width: 1440, height: 1000 } });
    await loginViaApi(context, admin().email, admin().password);
    const page = await context.newPage();
    await page.goto(`${stack().web}/admin`);
    await expect(page.getByRole("heading", { name: "Overview" })).toBeVisible();
    await expect(page.getByText(/Questions today/)).toBeVisible();
    await expect(page.getByText("Answered without an LLM")).toBeVisible();
    const providers = page.getByRole("table", { name: "Provider health" });
    await expect(providers).toBeVisible();
    await expect(providers.getByRole("rowheader", { name: /groq/ })).toBeVisible();
    await expect(providers.getByText("CLOSED").first()).toBeVisible();
    await expect(page.getByRole("table", { name: "Denied requests by scope" })).toBeVisible();
    await expect(page.getByText(/kb [0-9a-f]{8}/)).toBeVisible();
    await expect(page.getByText("Chaos mode")).toBeVisible();
    await context.close();
  });

  test("triage a thumbs-down item: it leaves the untriaged list and is stored as triaged with the note", async ({ browser }) => {
    const s = student(8);
    const userContext = await browser.newContext({ viewport: { width: 1280, height: 900 } });
    await loginViaApi(userContext, s.email, s.password);
    const userPage = await userContext.newPage();
    await userPage.goto(`${stack().web}/chat`);
    const question = `How does garbage collection work in Java? ${Date.now().toString(36)}`;
    await ask(userPage, question);
    await answered(userPage);
    await userPage.getByRole("button", { name: "Not helpful" }).click();
    await userPage.getByLabel("Should have refused").check();
    await userPage.getByRole("button", { name: "Submit" }).click();
    await expect(userPage.getByText("Thanks, your feedback was recorded.")).toBeVisible({ timeout: 15_000 });
    await userContext.close();

    const context = await browser.newContext({ viewport: { width: 1440, height: 1000 } });
    await loginViaApi(context, admin().email, admin().password);
    const page = await context.newPage();
    await page.goto(`${stack().web}/admin`);
    const item = page.getByRole("listitem").filter({ hasText: question }).last();   // innermost list item
    await expect(item).toBeVisible();
    await item.getByText(question).first().click();
    await item.getByLabel("Admin note").fill("Add to the content list");
    await item.getByRole("button", { name: "Mark triaged" }).click();
    await expect(page.getByText(question)).toHaveCount(0);

    const stored = await (await apiAs(context, "get", "/api/admin/feedback?status=triaged&limit=50")).json();
    const row = stored.items.find((f: { question: string }) => f.question === question);
    expect(row.status).toBe("triaged");
    expect(row.admin_note).toBe("Add to the content list");
    await context.close();
  });

  test("disabling a user signs them out immediately", async ({ browser }) => {
    const victim = student(9);
    const victimContext = await browser.newContext({ viewport: { width: 1280, height: 900 } });
    await loginViaApi(victimContext, victim.email, victim.password);
    const victimPage = await victimContext.newPage();
    await victimPage.goto(`${stack().web}/chat`);
    await expect(victimPage.getByText("Student 9").first()).toBeVisible();
    expect((await apiAs(victimContext, "get", "/api/auth/me")).status()).toBe(200);

    const context = await browser.newContext({ viewport: { width: 1440, height: 1000 } });
    await loginViaApi(context, admin().email, admin().password);
    const page = await context.newPage();
    await page.goto(`${stack().web}/admin`);
    await page.getByRole("searchbox", { name: /Search users/ }).fill(victim.email);
    await expect(page.getByRole("button", { name: `Disable ${victim.email}` })).toBeVisible();
    await page.getByRole("button", { name: `Disable ${victim.email}` }).click();
    await page.getByRole("dialog").getByRole("button", { name: "Disable account" }).click();
    await expect(page.getByRole("button", { name: `Enable ${victim.email}` })).toBeVisible();

    expect((await apiAs(victimContext, "get", "/api/auth/me")).status()).toBe(401);
    expect((await apiAs(victimContext, "post", "/api/auth/refresh")).status()).toBe(401);
    await victimPage.reload();
    await expect(victimPage.getByRole("link", { name: "Sign in" }).first()).toBeVisible();
    // and they cannot sign in again until enabled
    const csrf = (await (await victimContext.request.get(`${stack().api}/api/auth/csrf`)).json()).csrf_token;
    const relogin = await victimContext.request.post(`${stack().api}/api/auth/login`, { headers: { "X-CSRF-Token": csrf }, data: { email: victim.email, password: victim.password } });
    expect(relogin.ok()).toBe(false);
    await victimContext.close();
    await context.close();
  });

  test("an admin cannot disable themselves from the users table", async ({ browser }) => {
    const context = await browser.newContext({ viewport: { width: 1440, height: 1000 } });
    await loginViaApi(context, admin().email, admin().password);
    const page = await context.newPage();
    await page.goto(`${stack().web}/admin`);
    await page.getByRole("searchbox", { name: /Search users/ }).fill(admin().email);
    await expect(page.getByRole("button", { name: `Disable ${admin().email}` })).toBeDisabled();
    await context.close();
  });
});
