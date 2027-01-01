import fs from "node:fs";
import path from "node:path";
import { test } from "@playwright/test";
import { admin, ask, answered, loginViaApi, setTheme, stack, student } from "./helpers";

// Opt-in: E2E_SCREENSHOTS=1 npm run e2e -- screens.spec.ts   (writes PNGs to e2e-screens/ for a human to look at)
test.skip(!process.env.E2E_SCREENSHOTS, "set E2E_SCREENSHOTS=1 to capture screenshots");

const OUT = path.resolve(__dirname, "../e2e-screens");

for (const theme of ["light", "dark"] as const) {
  test(`screenshots, ${theme}`, async ({ browser }) => {
    fs.mkdirSync(OUT, { recursive: true });
    for (const [label, viewport] of [["d", { width: 1280, height: 900 }], ["m", { width: 390, height: 844 }]] as const) {
      const guest = await browser.newContext({ viewport, colorScheme: theme });
      await setTheme(guest, theme);
      const g = await guest.newPage();
      for (const [name, p, full] of [["landing", "/", true], ["library", "/library", false], ["doc", "/library/databases/indexing", false], ["404", "/nope", false]] as const) {
        await g.goto(stack().web + p);
        await g.waitForTimeout(300);
        await g.screenshot({ path: path.join(OUT, `${theme}-${label}-${name}.png`), fullPage: full });
      }
      await guest.close();

      const s = student(theme === "light" ? 2 : 3);
      const user = await browser.newContext({ viewport, colorScheme: theme });
      await setTheme(user, theme);
      await loginViaApi(user, s.email, s.password);
      const u = await user.newPage();
      await u.goto(`${stack().web}/chat`);
      await ask(u, "How does Bellman-Ford handle negative edge weights?");
      await answered(u);
      await u.screenshot({ path: path.join(OUT, `${theme}-${label}-chat.png`) });
      await u.goto(`${stack().web}/account`);
      await u.getByText("Used today").waitFor();
      await u.screenshot({ path: path.join(OUT, `${theme}-${label}-account.png`), fullPage: true });
      await user.close();

      const adm = await browser.newContext({ viewport: label === "d" ? { width: 1440, height: 1000 } : viewport, colorScheme: theme });
      await setTheme(adm, theme);
      await loginViaApi(adm, admin().email, admin().password);
      const a = await adm.newPage();
      await a.goto(`${stack().web}/admin`);
      await a.getByRole("table", { name: "Users" }).waitFor();
      await a.waitForTimeout(500);
      await a.screenshot({ path: path.join(OUT, `${theme}-${label}-admin.png`), fullPage: true });
      await adm.close();
    }
  });
}
